"""Machines over real protocols, without NABS: python3 -m unittest shop.test_links. Needs mosquitto and shop/requirements.txt."""
import datetime
import json
import random
import socket
import subprocess
import tempfile
import time
import unittest
import zlib

from shop import connector, links, simulation
from shop.simulation import MINUTE, moment
from shop.test_simulation import BEGAN, office

KINDS = {"worked": "phase", "stopped": None}


def free_port():
    with socket.socket() as one:
        one.bind(("127.0.0.1", 0))
        return one.getsockname()[1]


def minutes(events, machine, what):
    """What a machine did in each minute, as it really was or as it was reported: {minute: (phase, step)}."""
    found = {}
    for one in events:
        kind = one.get("what") if what == "real" else one["kind"]
        if one.get("machine") == machine and kind in KINDS:
            for n in range(one["minutes"]):
                found[moment(one["since"]) + n * MINUTE] = (one.get("phase", "down"), one.get("step"))
    return found


class Links(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder, port = tempfile.mkdtemp(), free_port()
        with open(cls.folder + "/broker.conf", "w") as file:
            file.write(f"listener {port} 127.0.0.1\nallow_anonymous true\nmax_queued_messages 0\n")
        cls.broker = subprocess.Popen(["mosquitto", "-c", cls.folder + "/broker.conf"], stderr=subprocess.DEVNULL)
        cls.addClassCleanup(cls.broker.wait)
        cls.addClassCleanup(cls.broker.terminate)
        cls.mqtt = f"127.0.0.1:{port}"
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port)).close()
                break
            except OSError:
                time.sleep(0.05)

    def file(self, machines):
        path = tempfile.mktemp(".toml", dir=self.folder)
        with open(path, "w") as file:
            file.write(f'mqtt = "{self.mqtt}"\nopcua = "127.0.0.1:{free_port()}"\nrest = "127.0.0.1:{free_port()}"\n[machines]\n{machines}')
        return path

    def run_shop(self, paths, days=4, restarts=None, often=0.15):
        """The shop at work; a path for each part of the time. Everything that would be in the journal."""
        shop = simulation.Shop(simulation.new(BEGAN, 1.75, most=1000, keep=100, name=f"{zlib.crc32(self.id().encode()):08x}"))
        seen, wired, slices = [], None, days * 24 // len(paths)
        for path in paths:
            for _ in range(slices):
                if not wired or wired.path != path or restarts and restarts.random() < often:
                    if wired:
                        wired.stop()
                    shop = simulation.Shop(json.loads(json.dumps(shop.state)))
                    wired = links.Links(shop, path)
                    wired.path = path
                    seen += wired.changes
                happened = shop.advance(shop.now + 60 * MINUTE)
                events = wired.gather(happened) if happened else []  # what the machines said since then stays in the state
                seen += json.loads(json.dumps(events))
                office(shop, [one for one in events if one["kind"] in ("ordered", "again")])
        seen += wired.gather([])
        wired.stop()
        return shop, seen

    def rows(self, shop, seen):
        return links.compare(seen, shop.state["machines"])

    def check(self, shop, seen, slack=None):
        """Nothing is reported that was not so, and what is missing was called unclear. `slack`: minutes a look may be late."""
        for machine in shop.state["machines"]:
            if machine["id"] not in shop.state["links"]:
                continue
            real, told = (minutes(seen, machine["id"], what) for what in ("real", "told"))
            open_since = min([moment(one["since"]) for one in (shop.state["links"][machine["id"]]["reader"]["open"], machine["work"], machine["down"])
                              if one and one.get("since")] + [moment(machine["work"]["from"]) if machine["work"] and "from" in machine["work"] else shop.now])
            doubt = {moment(one["since"]) + n * MINUTE for one in seen if one["kind"] == "unclear" and one["machine"] == machine["id"]
                     for n in range(int((moment(one["until"]) - moment(one["since"])) / MINUTE))}
            reach = (slack or {}).get(machine["name"], 0)
            near = lambda at, other, what: any(other.get(at + n * MINUTE) == what for n in range(-reach, reach + 1))
            for at, what in real.items():
                if at < open_since and at not in doubt:
                    self.assertTrue(near(at, told, what), f"{machine['name']} {at} {what} is missing: {told.get(at)}")
            for at, what in told.items():
                if at < open_since:
                    self.assertTrue(near(at, real, what), f"{machine['name']} {at} {what} was not so: {real.get(at)}")
            self.assertGreater(len(told), 300, machine["name"])
            row = self.rows(shop, seen)[machine["name"]]
            work = shop.state["links"][machine["id"]]["reader"]
            for n, what in enumerate(("good", "scrap")):  # every piece is reported, called unclear, or of the work that goes on
                known, going, started = row.get(what, (0, 0, 0)), work["count"][n] - work["told"][n], machine["work"]
                made = known[0] + (started[what] - started["told"][n] if started else 0)
                if any(one["why"] == "Der Zähler hat neu begonnen" for one in seen if one["kind"] == "unclear" and one["machine"] == machine["id"]):
                    self.assertGreaterEqual(made, known[1] + known[2] + going, (machine["name"], what))
                else:
                    self.assertEqual(made, known[1] + known[2] + going, (machine["name"], what))

    def test_each_protocol_and_way_is_exact(self):
        shop, seen = self.run_shop([self.file("".join(
            f'"Fräsen 5-Achs {n + 1}" = {{ protocol = "{protocol}" }}\n"{other}" = {{ protocol = "{protocol}", mode = "poll" }}\n'
            for n, (protocol, other) in enumerate((("opcua", "Sägen 1"), ("mqtt", "Sägen 2"), ("rest", "Drehen Stangenlader 1")))))], 2, random.Random(1), 0.4)
        self.check(shop, seen)
        self.assertFalse([one for one in seen if one["kind"] == "unclear"])

    def test_mistakes_are_sorted_out_or_called_unclear(self):
        """Also over restarts of the shop."""
        shop, seen = self.run_shop([self.file("""
            "CNC-Drehen 1" = { protocol = "opcua", clock = 7, offline = 120, reset = true, names = { status = "Execution" }, words = { run = "ACTIVE" } }
            "CNC-Drehen 2" = { protocol = "mqtt", twice = 0.2, late = 0.2, clock = -3 }
            "CNC-Drehen 3" = { protocol = "mqtt", offline = 200, buffers = true, late = 0.1 }
            "CNC-Drehen 4" = { protocol = "rest", offline = 200, no_order = 0.5 }
            "Fräsen 5-Achs 1" = { protocol = "rest", late = 0.3, twice = 0.3, reset = true }
            "Drehen Stangenlader 1" = { protocol = "rest", mode = "poll", every = 15, offline = 90, clock = 12 }
            "Drehen Stangenlader 2" = { protocol = "opcua", mode = "poll", every = 10, lacks = ["since", "reason"] }
            """)], 6, random.Random(3))
        self.check(shop, seen, {"Drehen Stangenlader 1": 15, "Drehen Stangenlader 2": 10})
        unclear = {one["why"] for one in seen if one["kind"] == "unclear"}
        self.assertLessEqual({"Die Verbindung war weg", "Die Maschine nannte keinen Auftrag"}, unclear)
        names = {one["id"]: one["name"] for one in shop.state["machines"]}
        doubtful = {names[one["machine"]] for one in seen if one["kind"] == "unclear"}
        self.assertFalse(doubtful & {"CNC-Drehen 2", "CNC-Drehen 3", "Fräsen 5-Achs 1"})  # all of that can be put right

    def test_what_was_not_sent_yet_survives_a_restart(self):
        """The shop is killed each night before the messages of the last hours are sent. They come first, then how it stands."""
        path = self.file("".join(f'"Fräsen 5-Achs {n + 1}" = {{ protocol = "{protocol}" }}\n' for n, protocol in enumerate(("opcua", "mqtt", "rest"))))
        shop, seen = simulation.Shop(simulation.new(BEGAN, 1.75, most=1000, keep=100, name="night")), []
        wired = links.Links(shop, path)
        while shop.now < BEGAN + 4 * 1440 * MINUTE:
            happened = shop.advance(shop.now + 60 * MINUTE)
            if happened or 2 < shop.now.hour < 22:
                events = json.loads(json.dumps(wired.gather(happened)))
                seen += events
                office(shop, [one for one in events if one["kind"] in ("ordered", "again")])
            else:
                wired.stop()
                shop = simulation.Shop(json.loads(json.dumps(shop.state)))
                wired = links.Links(shop, path)
        seen += wired.gather([])
        wired.stop()
        self.check(shop, seen)
        self.assertFalse([one for one in seen if one["kind"] == "unclear"])

    def test_a_machine_gets_another_protocol_or_none(self):
        """With work going on. Afterwards the shop reports for it as it always did."""
        shop, seen = self.run_shop([self.file(one) for one in (
            '"CNC-Drehen 1" = { protocol = "opcua" }', '"CNC-Drehen" = { protocol = "mqtt", mode = "poll" }', '"CNC-Drehen 2" = { protocol = "rest" }')], 3)
        by_machine = {}
        for one in seen:
            if one["kind"] in KINDS:
                by_machine.setdefault(one["machine"], []).append((moment(one["since"]), moment(one["since"]) + one["minutes"] * MINUTE))
        for spans in by_machine.values():
            for before, after in zip(sorted(spans), sorted(spans)[1:]):
                self.assertLessEqual(before[1], after[0])
        begun = [one["machine"] for one in seen if one["kind"] in ("works", "stops")]
        ended = [one["machine"] for one in seen if one["kind"] in KINDS]
        for machine in set(begun):
            self.assertIn(begun.count(machine) - ended.count(machine), (0, 1))

    def test_unclear_entries_wait_for_a_person(self):
        """They never go to NABS, nor does what the machines really did."""
        journal = connector.Journal(":memory:")
        event = {"machine": "m", "since": "2026-12-07T06:00", "at": "2026-12-07T07:00"}
        journal.save({}, [event | {"kind": "unclear", "why": "x"}, event | {"kind": "real", "what": "works"}])
        self.assertEqual((journal.waiting(), journal.count()["unclear"], len(journal.refused())), ([], 1, 1))
        self.assertEqual((journal.settle(), journal.refused()), (1, []))

    def test_the_file_is_checked(self):
        state = simulation.new(BEGAN)
        for wrong in ('"Presse 1" = { protocol = "mqtt" }', '"Sägen 1" = { protocol = "modbus" }', '"Sägen 1" = { protocol = "opcua", twice = 0.1 }',
                      '"Sägen 1" = { protocol = "rest", every = 0 }', '"Sägen 1" = { protocol = "rest", speed = 1 }'):
            with self.assertRaises(SystemExit):
                links.load(self.file(wrong), state["machines"])
        self.assertEqual(len(links.load("shop/machines.toml", state["machines"])[1]), 31)


if __name__ == "__main__":
    unittest.main()
