"""Machines that speak for themselves: each one over its own protocol, in its own way and with its own mistakes.

A `Control` is the machine's side. It knows what its machine does and tells it by OPC UA, MQTT or REST (wires.py). A `Reader` is
the other side: it knows only what came over the wire, and makes the reports for NABS of it. What it cannot know for certain, it
does not guess: that becomes an `unclear` entry of the journal, for a person. What the machine really did is kept in the
journal as `real`, only to compare: python3 -m shop.links JOURNAL

Which machine speaks how is in a file, see machines.toml.
"""
import collections
import json
import sqlite3
import sys
import tomllib

from shop.simulation import GROUPS, MINUTE, moment, text

BUSY = {"setup": "setup", "run": "run", "down": "down"}
SIGNALS = ("status", "order", "good", "scrap", "reason", "since", "clock")
PATIENCE = 10  # minutes to wait for a message that is missing between two others
OURS = ("works", "worked", "stops", "stopped")
DEFAULTS = {
    "mode": "event", "every": 1,  # event: the machine speaks up; poll: one look every so many minutes
    "names": {}, "words": {}, "lacks": [],  # what it calls its signals and states, and which of since and reason it does not tell
    "buffers": False,  # keeps its messages while it is offline
    "offline": 0, "clock": 0, "reset": False, "no_order": 0, "twice": 0, "late": 0}  # its mistakes


class Link:
    """How one machine speaks, from the file."""

    def __init__(self, name, facts):
        def wrong(why):
            raise SystemExit(f"machines: {name}: {why}")
        if unknown := set(facts) - set(DEFAULTS) - {"protocol"}:
            wrong(f"unknown setting {', '.join(sorted(unknown))}")
        self.name, self.protocol = name, facts.get("protocol")
        vars(self).update(DEFAULTS | facts)
        if self.protocol not in ("opcua", "mqtt", "rest"):
            wrong("protocol must be opcua, mqtt or rest")
        if self.mode not in ("event", "poll") or not isinstance(self.every, int) or self.every < 1:
            wrong('mode must be "event" or "poll", every a whole number of minutes')
        if set(self.lacks) - {"since", "reason"}:
            wrong("lacks can only name since and reason")
        if (self.buffers or self.twice or self.late) and (self.protocol == "opcua" or self.mode == "poll"):
            wrong("buffers, twice and late are for events by mqtt or rest")
        if set(self.names) - set(SIGNALS) or set(self.words) - {"free", "off", "setup", "run", "down"}:
            wrong("names or words that do not exist")
        self.names = {own: self.names.get(own, own) for own in SIGNALS if own not in self.lacks}
        self.words = {own: self.words.get(own, own) for own in ("free", "off", "setup", "run", "down")}
        if len(set(self.names.values())) < len(self.names) or len(set(self.words.values())) < len(self.words):
            wrong("two names or words are the same")
        self.meaning = {word: own for own, word in self.words.items()}

    def encode(self, view):
        """A view of the machine in its own words."""
        return {name: self.words[view[own]] if own == "status" else view[own] for own, name in self.names.items() if own in view} | {
            own: view[own] for own in ("n", "at") if own in view}

    def decode(self, native):
        """What a machine said, in ours. ValueError if it makes no sense."""
        try:
            found = {own: native[name] for own, name in self.names.items() if name in native} | {own: native[own] for own in ("n", "at") if own in native}
            if "status" in found:
                found["status"] = self.meaning[found["status"]]
            for own in ("since", "clock", "at"):
                if own in found:
                    moment(found[own])
            return found | {own: int(found[own]) for own in ("good", "scrap", "n") if own in found}
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError(f"{self.name}: {error!r}") from error


def load(path, machines):
    """Who speaks how, by machine ID. What is said for a group holds for its machines, unless one says otherwise."""
    with open(path, "rb") as file:
        facts = tomllib.load(file)
    said = facts.pop("machines", {})
    if unknown := set(said) - set(GROUPS) - {one["name"] for one in machines}:
        raise SystemExit(f"machines: there is no {', '.join(sorted(unknown))}")
    return facts, {one["id"]: Link(one["name"], said.get(one["group"], {}) | said.get(one["name"], {}))
                   for one in machines if one["group"] in said or one["name"] in said}


class Control:
    """The machine's side: what its display would show, and when it tells it. `own` is saved with the shop."""

    def __init__(self, link, own, shop, machine):
        self.link, self.own, self.shop, self.machine, self.on_way = link, own, shop, machine, set()
        if not own:
            own |= {"status": "free", "order": "", "reason": "", "since": text(shop.now), "good": 0, "scrap": 0, "zero": [0, 0],
                    "seen": [0, 0], "n": 0, "offline": False, "outbox": [], "new": True}

    def chance(self, *what):
        return self.shop.chance("link", self.machine["id"], *what)

    def count(self):
        """The counters of the machine now. They never begin anew with an order, only when it lost its memory."""
        work = self.machine["work"]
        making = (work["good"] - work["told"][0], work["scrap"] - work["told"][1]) if work else (0, 0)
        return [self.own["good"] + making[0], self.own["scrap"] + making[1]]

    def view(self, at, count):
        """What the machine says at this moment of its own clock."""
        off, own = self.link.clock * MINUTE, self.own
        return {"status": own["status"], "order": own["order"], "reason": own["reason"], "since": text(moment(own["since"]) + off),
                "good": count[0] - own["zero"][0], "scrap": count[1] - own["zero"][1], "clock": text(self.shop.now + off), "at": text(moment(at) + off)}

    def say(self, at, count):
        """A message, unless one only looks at this machine. What it says while it is offline is lost, or kept until later."""
        self.own["seen"] = count
        if self.link.mode == "poll":
            return
        self.own["n"] += 1
        if not self.own["offline"] or self.link.buffers:
            dice = self.chance("message", self.own["n"])
            late = dice.randint(1, 5) if dice.random() < self.link.late else 0
            self.own["outbox"].append([text(self.shop.now + late * MINUTE), dice.random() < self.link.twice,
                                       self.view(at, count) | {"n": self.own["n"]}])

    def turns(self, status, at, order="", reason=""):
        self.own |= {"status": status, "order": order, "reason": reason, "since": at}
        self.say(at, [self.own["good"], self.own["scrap"]])

    def happened(self, event):
        """What the machine did, as the simulation knows it."""
        at = event["since"] if event["kind"] in ("works", "stops") else text(moment(event["since"]) + event["minutes"] * MINUTE)
        if event["kind"] == "works":
            forgot = self.chance("order", event["step"]).random() < self.link.no_order
            self.turns(event["phase"], at, "" if forgot else event["step"])
        elif event["kind"] == "stops":
            self.turns("down", at, self.own["order"], event["reason"])
        else:
            if event["kind"] == "worked":
                self.own["good"] += event["good"]
                self.own["scrap"] += event["scrapped"]
            elif self.link.reset:  # switched off and on again to repair it
                self.own["zero"] = [self.own["good"], self.own["scrap"]]
            self.turns("off" if self.machine["status"] == "closed" else "free", at, self.own["order"] if self.machine["work"] else "")

    def minute(self):
        """After each minute: idle or switched off, and the counters."""
        idle = "off" if self.machine["status"] == "closed" else "free"
        if self.own["status"] not in BUSY and self.own["status"] != idle:
            self.turns(idle, text(self.shop.now - MINUTE), self.own["order"])
        elif self.count() != self.own["seen"]:
            self.say(text(self.shop.now), self.count())

    def is_offline(self):
        """Once a working day, for as many minutes as the file says."""
        if not self.link.offline:
            return False
        now = self.shop.now - MINUTE
        begins = self.chance("offline", now.date()).randrange(6 * 60, 20 * 60)
        return 0 <= now.hour * 60 + now.minute - begins < self.link.offline


class Reader:
    """Our side: makes reports of what came over the wire. `own` is saved with the shop."""

    def __init__(self, link, own, shop, machine):
        self.link, self.own, self.shop, self.machine = link, own, shop, machine
        if not own:
            own |= {"raw": {}, "n": 0, "online": False, "ahead": 0, "heard": None, "open": None, "told": [0, 0], "count": [0, 0],
                    "end": text(shop.now), "held": [], "held_since": None, "events": []}

    def take(self, said):
        """One message or one look; None is a broken connection. Messages come twice or in the wrong order, so they are numbered."""
        own = self.own
        if said is None:
            if own["online"] and self.link.mode == "event":
                own["heard"] = text(self.shop.now)  # until now, silence meant that nothing changed
            own["online"] = False
        elif "n" not in said or said["n"] == own["n"] + 1 or said["n"] > own["n"] and not own["online"] and not self.link.buffers:
            self.read(said)
            self.overdue()
        elif said["n"] > own["n"] and all(said["n"] != one["n"] for one in own["held"]):
            own["held"] = sorted(own["held"] + [said], key=lambda one: one["n"])
            own["held_since"] = own["held_since"] or text(self.shop.now)
            self.overdue()

    def overdue(self):
        """Go on with messages that waited for an earlier one. If that one does not come, it is lost."""
        own = self.own
        while own["held"]:
            first = own["held"][0]
            if first["n"] > own["n"] + 1:
                if moment(own["held_since"]) + PATIENCE * MINUTE > self.shop.now:
                    return
                own["online"] = False
            own["held"].pop(0)
            if first["n"] > own["n"]:
                self.read({key: value for key, value in first.items() if key != "clock"})  # it was under way for too long to set the clock by it
        own["held_since"] = None

    def time(self, said):
        """A time of the machine's clock, by ours. It can be no later than now."""
        return min(moment(said) - self.own["ahead"] * MINUTE, self.shop.now)

    def read(self, said):
        own, now, look = self.own, self.shop.now, self.link.mode == "poll"
        next_one = "n" in said and said["n"] == own["n"] + 1 and bool(own["raw"])
        lost = not own["online"] and not next_one  # something may have happened that nobody told
        before, raw = own["raw"], own["raw"] | said
        if "clock" in said and (look or lost):
            own["ahead"] = round((moment(said["clock"]) - now) / MINUTE)
        count = [raw["good"], raw["scrap"]]
        if count[0] < own["count"][0] or count[1] < own["count"][1]:  # the counters began anew
            if (look or lost) and (own["open"] or {}).get("kind") == "run":  # what it made since the last time is not known
                self.unclear(moment(own["heard"]), now, [0, 0], "Der Zähler hat neu begonnen")
            own["told"] = [told - old for told, old in zip(own["told"], own["count"])]
            own["count"] = [0, 0]
        at = now if look else self.time(said["at"])
        if any(before.get(key) != raw.get(key) for key in ("status", "order", "since") if key in raw):
            since = self.time(raw["since"]) if "since" in raw else at
            self.changed(before.get("order"), raw, count, max(since, moment(own["end"])), lost and bool(before))
        own |= {"raw": raw, "count": count, "online": True, "heard": max(text(at), own["heard"] or ""), "n": said.get("n", own["n"])}

    def changed(self, order, raw, count, since, lost):
        """Another state or another order from `since` on. Pieces belong to the order that ran, if that is certain."""
        own, old = self.own, self.own["open"]
        heard = max(moment(own["heard"]), moment(own["end"])) if lost else since
        same, runs = order == raw["order"], raw["status"] == "run"
        until = own["count"] if lost or runs and not same else count  # pieces up to here were made before the change
        if old and old["kind"] == "run":
            self.close(min(heard, since), [now - told for now, told in zip(until, own["told"])])
            own["told"] = until
        elif old:
            self.close(min(heard, since), [0, 0])
        rest = [now - told for now, told in zip(count, own["told"])]
        if same and runs:  # they are of the order that runs now
            rest = [0, 0]
        else:
            own["told"] = count
        if lost and heard < since:
            self.unclear(heard, since, rest, "Die Verbindung war weg")
        elif any(rest):
            self.unclear(moment(own["heard"]) if own["heard"] else since, since, rest, "Stücke ohne sicheren Auftrag")
        own["end"] = text(since)
        if raw["status"] in BUSY:
            self.open(raw, since)

    def open(self, raw, since):
        job = next((job for job in self.shop.state["jobs"].values() if any(step["id"] == raw["order"] for step in job["steps"])), None)
        self.own["open"] = {"kind": raw["status"], "since": text(since), "job": job and job["id"], "step": raw["order"],
                            "reason": raw.get("reason") or "Störung"}
        if raw["status"] == "down":
            self.tell("stops", since=text(since), reason=self.own["open"]["reason"])
        elif job:
            self.tell("works", job=job["id"], step=raw["order"], phase=raw["status"], since=text(since))

    def close(self, until, pieces):
        one, self.own["open"] = self.own["open"], None
        since = moment(one["since"])
        until = max(since, until)
        facts = {"since": one["since"], "minutes": int((until - since) / MINUTE)}
        if one["kind"] == "down":
            self.tell("stopped", reason=one["reason"], **facts)
        elif one["job"]:
            self.tell("worked", job=one["job"], step=one["step"], phase=one["kind"], good=pieces[0], scrapped=pieces[1], **facts)
        else:
            self.unclear(since, until, pieces, "Der Auftrag ist unbekannt" if one["step"] else "Die Maschine nannte keinen Auftrag")
        self.own["end"] = text(until)

    def unclear(self, since, until, pieces, why):
        self.tell("unclear", since=text(min(since, until)), until=text(until), good=pieces[0], scrapped=pieces[1], why=why)

    def tell(self, kind, **facts):
        self.own["events"].append({"kind": kind, "at": text(self.shop.now), "machine": self.machine["id"], **facts})


def begin_anew(shop, machine):
    """Who reports for a machine changes: what it does now ends and begins again with the next minute."""
    if machine["down"] and machine["down"].get("from"):
        shop.stopped(machine)
    elif machine["work"]:
        shop.phase_ends(machine, None)


class Links:
    """All machines that speak for themselves. The shop calls `minute`, the factory `gather` before it writes the journal."""

    def __init__(self, shop, path=None):
        self.shop, self.seen, self.wires, self.pairs, self.changes, self.ways = shop, 0, {}, {}, [], {}
        facts, links = load(path, shop.state["machines"]) if path else ({}, {})
        known, machines = shop.state.setdefault("links", {}), {one["id"]: one for one in shop.state["machines"]}
        for key in [key for key in known if key not in links]:  # from now on the shop reports for it again
            last, shop.events = Reader(None, known.pop(key)["reader"], shop, machines[key]), []
            if one := last.own["open"]:
                last.close(shop.now, [now - told for now, told in zip(last.own["count"], last.own["told"])] if one["kind"] == "run" else [0, 0])
            begin_anew(shop, machines[key])
            self.changes += last.own["events"]
        shop.events = []
        for key, link in links.items():
            if key not in known:
                begin_anew(shop, machines[key])
                known[key] = {"control": {}, "reader": {}}
            self.ways[key] = {"protocol": link.protocol, "every": link.every if link.mode == "poll" else None}  # for the page
            self.pairs[key] = Control(link, known[key]["control"], shop, machines[key]), Reader(link, known[key]["reader"], shop, machines[key])
        self.changes += shop.events
        shop.events, shop.watch = [], self.minute if links else None
        if links:
            from shop import wires  # asyncua and paho-mqtt are only needed here
            for protocol in {link.protocol for link in links.values()}:
                ours = {key: one for key, (one, _) in self.pairs.items() if one.link.protocol == protocol}
                self.wires[protocol] = wires.KINDS[protocol](facts, shop.state["name"], {key: one.link for key, one in ours.items()})
                for key, one in ours.items():  # as they were when the shop stopped
                    if protocol == "opcua" or one.link.mode == "poll":
                        first = one.own["outbox"][0][2] if one.own["outbox"] else one.view(one.own["since"], one.count())
                        self.wires[protocol].show(key, None if one.own["offline"] else first)
                self.listen(self.wires[protocol])
                for key in ours:  # what was said last and did not arrive, in its order
                    self.flush(key)

    def stop(self):
        for wire in self.wires.values():
            wire.stop()

    def minute(self):
        """One minute has passed in the shop."""
        self.happened(self.shop.events)
        for key, (control, reader) in self.pairs.items():
            control.minute()
            own, link, wire = control.own, control.link, self.wires[control.link.protocol]
            was, own["offline"] = own["offline"], control.is_offline()
            if link.mode == "poll":
                if (self.shop.now.hour * 60 + self.shop.now.minute) % link.every == 0:
                    wire.show(key, None if own["offline"] else control.view(text(self.shop.now), control.count()))
                    self.receive([(key, wire.ask(key))])
            elif own["offline"] and not was:
                self.flush(key, everything=True)
                wire.show(key, None)
                self.listen(wire)
            elif own.pop("new", False) or was and not own["offline"] and not link.buffers:
                control.say(text(self.shop.now), control.count())  # a greeting: this is how it stands
                self.flush(key)
                self.listen(wire)

    def happened(self, events):
        for event in events[self.seen:]:
            if event["kind"] in OURS and event["machine"] in self.pairs:
                self.pairs[event["machine"]][0].happened(event)
        self.seen = len(events)

    def flush(self, key, everything=False):
        """Send what is due, in the order in which it arrives."""
        control = self.pairs[key][0]
        if control.own["offline"] and not everything:
            return
        wire = self.wires[control.link.protocol]
        for due, twice, view in sorted(control.own["outbox"], key=lambda one: one[0]):
            if due <= text(self.shop.now) or everything:
                control.on_way.add(view["n"])
                for _ in range(1 + twice):
                    wire.show(key, view)

    def listen(self, wire):
        """Everything that was sent has arrived after this. If not, the machines keep it and send it again."""
        said = wire.listen()
        for control, _ in self.pairs.values():
            if self.wires.get(control.link.protocol) is wire:
                if said is not None:
                    control.own["outbox"] = [one for one in control.own["outbox"] if one[2]["n"] not in control.on_way]
                control.on_way.clear()
        self.receive(said or [])

    def receive(self, said):
        for key, one in said:
            self.pairs[key][1].take(one)

    def gather(self, events):
        """The events for the journal: of these machines, only what came over the wire counts."""
        if not self.pairs:
            return events
        self.happened(events)
        self.seen = 0
        for key in self.pairs:
            self.flush(key)
        for wire in self.wires.values():
            self.listen(wire)
        found = [{"kind": "real", "what": event["kind"]} | {key: value for key, value in event.items() if key != "kind"}
                 if event["kind"] in OURS and event["machine"] in self.pairs else event for event in events]
        for _, reader in self.pairs.values():
            reader.overdue()
            found += reader.own["events"]
            reader.own["events"] = []
        return found


def compare(events, machines):
    """What the machines really did and what came of it: {name: {what: [real, reported, unclear]}}."""
    names = {one["id"]: one["name"] for one in machines}
    found = {name: collections.defaultdict(lambda: [0, 0, 0]) for name in names.values()}
    linked = {event["machine"] for event in events if event["kind"] == "real"}
    begun = {}
    for event in events:
        if event.get("machine") not in linked:
            continue
        row, kind, place = found[names[event["machine"]]], event.get("what", event["kind"]), int(event["kind"] != "real")
        begun.setdefault(event["machine"], event["at"])
        if kind == "worked":
            row[event["phase"]][place] += event["minutes"]
            row["good"][place] += event["good"]
            row["scrap"][place] += event["scrapped"]
        elif kind == "stopped":
            row["down"][place] += event["minutes"]
        elif kind == "unclear":
            row["minutes"][2] += int((moment(event["until"]) - moment(event["since"])) / MINUTE)
            row["good"][2] += event["good"]
            row["scrap"][2] += event["scrapped"]
            row["cases"][2] += 1
    return {name: {key: tuple(value) for key, value in row.items()} for name, row in found.items() if row}


def main():
    journal = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    state = json.loads(journal.execute("SELECT state FROM shop").fetchone()[0])
    events = [json.loads(row[0]) for row in journal.execute("SELECT event FROM reports ORDER BY id")]
    print(f"{'really / reported':22}{'setup':>15}{'run':>15}{'down':>15}{'good':>17}{'scrap':>11}   unclear")
    for name, row in compare(events, state["machines"]).items():
        cell = lambda what: "{} / {}".format(*row.get(what, (0, 0))[:2])
        left = lambda what: row.get(what, (0, 0, 0))[2]
        print(f"{name:22}{cell('setup'):>15}{cell('run'):>15}{cell('down'):>15}{cell('good'):>17}{cell('scrap'):>11}   "
              + (f"{left('cases')} cases, {left('minutes')} min, {left('good')} pieces" if left("cases") else "-"))


if __name__ == "__main__":
    main()
