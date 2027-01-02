"""The workshop without NABS: python3 -m unittest shop.test_simulation"""
import datetime
import json
import random
import tempfile
import unittest
import zoneinfo
from types import SimpleNamespace

from shop import connector, preview, server, simulation
from tests.workshop import DAY, PARTS

BEGAN = datetime.datetime(2026, 12, 7, 6)


def steps(job, batch=0, pieces=None):
    return [{"id": simulation.name_id(job, batch, n), "title": f"{n * 10 + 10} {own[0]}", "begun": False, "done": False,
             "pieces": pieces} | ({"days": own[1]} if len(own) == 2 else {"group": own[0], "setup": own[1], "piece": own[2]})
            for n, own in enumerate(PARTS[job.split()[0]][5])]


def office(shop, events):
    """Turns orders into work at once; every raw part is there."""
    for one in events:
        if one["kind"] == "ordered":
            job = f"{one['sku']} {one['key']}"
            shop.job({"id": job, "number": one["key"], "order": one["key"], "article": one["sku"], "sku": one["sku"], "quantity": one["quantity"], "due": one["due"],
                      "steps": steps(job)})
            shop.material(shop.state["jobs"][job])
        elif one["kind"] == "again":
            shop.again(shop.state["jobs"][one["job"]], one["batch"], one["quantity"], steps(one["job"], one["batch"], one["quantity"]))


def run(days, restarts=None, busy=1.75):
    """Work in slices of 30 minutes. `restarts` decides when the shop is saved, forgotten and loaded again."""
    shop, seen = simulation.Shop(simulation.new(BEGAN, busy, most=1000, keep=100)), []
    for n in range(1, days * 48 + 1):
        events = shop.advance(BEGAN + n * datetime.timedelta(minutes=30))
        office(shop, events)
        seen += events
        if restarts and restarts.random() < 0.3:
            shop = simulation.Shop(json.loads(json.dumps(shop.state)))
    return shop, seen


class Workshop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shop, cls.events = run(28)

    def test_the_same_after_restarts(self):
        shop, events = run(28, random.Random(1))
        self.assertEqual(events, self.events)
        self.assertEqual(shop.state, self.shop.state)

    def test_enough_happens(self):
        kinds = {one["kind"] for one in self.events}
        self.assertGreaterEqual(self.shop.state["totals"]["orders"], 330)
        self.assertLessEqual({"stops", "stopped", "again", "scrap", "interrupted", "resumed", "shipped", "pieces"}, kinds)
        self.assertGreater(self.shop.state["totals"]["shipped"], 150)

    def test_steps_in_order_and_pieces_exact(self):
        made, scrap = {}, {}
        for one in self.events:
            if one["kind"] in ("pieces", "scrap"):
                count = made if one["kind"] == "pieces" else scrap
                count[one["job"]] = count.get(one["job"], 0) + one["quantity"]
        for job in self.shop.state["jobs"].values():
            done = [own["done"] for own in job["steps"]]
            self.assertEqual(done, sorted(done, reverse=True), job["number"])
            self.assertEqual(made.get(job["id"], 0), job["finished"])
            self.assertEqual(scrap.get(job["id"], 0), job["scrap"])
            self.assertLessEqual(job["finished"], job["quantity"])
            if job["status"] == "shipped":
                self.assertEqual(job["finished"], job["quantity"])

    def test_one_machine_one_job(self):
        working = [one["work"]["job"] for one in self.shop.state["machines"] if one["work"]]
        self.assertEqual(len(working), len(set(working)))
        self.assertEqual(sorted(working), sorted(job["id"] for job in self.shop.state["jobs"].values() if job["status"] == "working"))

    def test_times_are_the_minutes_of_the_machines(self):
        reported = sum(one["minutes"] for one in self.events if one["kind"] == "worked")
        open_phase = sum(one["work"]["phase"] for one in self.shop.state["machines"] if one["work"])
        self.assertEqual(reported + open_phase, sum(one["minutes"][kind] for one in self.shop.state["machines"] for kind in ("setup", "run")))
        self.assertTrue(all(one["minutes"] <= 1440 for one in self.events if one["kind"] == "worked"))

    def test_reports_of_a_machine_do_not_overlap(self):
        ends, begun, pieces = {}, [], {}
        for one in self.events:
            if one["kind"] in ("works", "stops"):
                begun.append((one["machine"], one["since"]))
            elif one["kind"] in ("worked", "stopped"):
                self.assertGreaterEqual(one["since"], ends.get(one["machine"], ""))
                ends[one["machine"]] = simulation.text(simulation.moment(one["since"]) + one["minutes"] * simulation.MINUTE)
                self.assertIn((one["machine"], one["since"]), begun)
                if one["kind"] == "stopped":  # ends with the shift
                    self.assertLessEqual(one["minutes"], 1440)
                    continue
                pieces.setdefault(one["step"], [0, 0])
                pieces[one["step"]] = [pieces[one["step"]][0] + one["good"], pieces[one["step"]][1] + one["scrapped"]]
        for job in self.shop.state["jobs"].values():
            for own in job["steps"]:
                if own["done"] and "group" in own:
                    self.assertEqual(pieces[own["id"]], [own["good"], own["scrap"]])

    def test_a_broken_machine_is_missed_only_during_the_shift(self):
        reported, stood = {}, {one["id"]: one["minutes"]["down"] for one in self.shop.state["machines"]}
        for one in self.events:
            if one["kind"] == "stopped":
                reported[one["machine"]] = reported.get(one["machine"], 0) + one["minutes"]
        for machine in self.shop.state["machines"]:
            ends = sum(one["kind"] == "stops" and one["machine"] == machine["id"] for one in self.events)
            self.assertLessEqual(abs(stood[machine["id"]] - reported.get(machine["id"], 0)), ends)  # it works again in the last minute
        nights = [one for one in self.events if one["kind"] == "stops" and one["since"].endswith("T06:00")]
        self.assertGreater(len(nights), 0)

    def test_a_second_shift_works_longer(self):
        shop = simulation.Shop(simulation.new(BEGAN))
        shop.state["hours"]["Rundschleifen"]["exceptions"] = [
            {"from": "2026-12-07", "through": "2026-12-11", "hours": 16, "only_closed": False}]
        self.assertEqual(shop.hours("Rundschleifen", BEGAN.date()), 16)
        self.assertEqual(shop.hours("Rundschleifen", BEGAN.date() + 7 * DAY), 8)
        self.assertEqual(shop.hours("Rundschleifen", BEGAN.date() + 5 * DAY), 0)

    def test_shifts_of_the_company_are_worked(self):
        shop = simulation.Shop(simulation.new(BEGAN, 1.75))
        early, night = {"from": "05:30", "to": "13:30", "break_minutes": 30}, {"from": "22:00", "to": "05:30"}
        shop.state["hours"]["Fräsen 3-Achs"] |= {"shifts": [connector.spans([early, night])] * 5 + [[], []]}
        shop.state["hours"]["CNC-Drehen"] |= {"exceptions": [{"from": "2026-12-08", "through": "2026-12-08", "hours": 8, "only_closed": False,
                                                              "shifts": connector.spans([night])}]}
        self.assertEqual((shop.hours("Fräsen 3-Achs", BEGAN.date()), shop.hours("CNC-Drehen", BEGAN.date() + DAY)), (15, 7.5))
        open_at = {}
        for minute in range(0, 7 * 1440, 30):
            shop.now, shop.planned = BEGAN.replace(hour=0) + minute * simulation.MINUTE, (None, {})
            open_at[shop.now.strftime("%a %H:%M")] = shop.works("Fräsen 3-Achs"), shop.works("CNC-Drehen")
        mill = lambda *at: [open_at[one][0] for one in at]
        self.assertEqual(mill("Mon 05:00", "Mon 05:30", "Mon 12:30", "Mon 13:00", "Mon 21:30", "Mon 22:00", "Tue 05:00", "Tue 05:30"), [False, True, True, False, False, True, True, True])
        self.assertEqual(mill("Sat 05:00", "Sat 05:30", "Sat 22:00", "Sun 23:00"), [True, False, False, False])
        self.assertEqual([open_at[one][1] for one in ("Tue 12:00", "Tue 23:00", "Wed 05:00", "Wed 12:00")], [False, True, True, True])

    def in_shifts(self, *times, week=None, pause=30):
        """A shop in which every group works in these shifts, without customers and breakdowns."""
        day = connector.spans([{"from": one[:5], "to": one[6:], "break_minutes": pause} for one in times])
        shop = simulation.Shop(simulation.new(BEGAN.replace(hour=0), busy=0, most=0))
        for plan in shop.state["hours"].values():
            plan["shifts"] = week(day) if week else [day] * 5 + [[], []]
        return shop

    def test_shifts_that_overlap_have_the_minutes_of_nabs(self):
        """What NABS 2027.01.01.1 answers: shared time counts once, and every break is taken off."""
        for pause, minutes, *times in (
                (30, 900, "06:00-14:00", "14:00-22:00"), (30, 900, "06:00-14:00", "13:30-22:00"), (30, 900, "06:00-14:00", "13:45-22:00"),
                (30, 870, "22:00-06:00", "05:30-13:30"), (0, 600, "06:00-14:00", "08:00-16:00"), (0, 1440, "06:00-14:15", "14:00-22:15", "22:00-06:15"),
                (30, 420, "06:00-14:00", "08:00-12:00"), (30, 420, "06:00-14:00", "12:00-14:00"), (30, 450, "06:00-14:00"), (30, 0)):
            with self.subTest(times=times, pause=pause):
                shop = self.in_shifts(*times, pause=pause)
                shop.advance(shop.now)
                self.assertEqual(round(shop.hours("Sägen", BEGAN.date()) * 60), minutes)
                week = 0
                for minute in range(7 * 1440):
                    shop.now = BEGAN.replace(hour=0) + minute * simulation.MINUTE
                    week += shop.works("Sägen")
                self.assertEqual(week, 5 * minutes)
                exception = self.in_shifts()
                exception.state["hours"]["Sägen"] = {"week": [8] * 5 + [0, 0], "exceptions": [
                    {"from": "2026-12-07", "through": "2026-12-07", "hours": 1, "only_closed": False, "shifts": shop.state["hours"]["Sägen"]["shifts"][0]}]}
                self.assertEqual([exception.hours("Sägen", BEGAN.date() + n * DAY) * 60 for n in (0, 1)], [minutes, 480])

    def test_a_journal_of_the_version_before_counts_shared_time_once(self):
        shop = self.in_shifts()
        shop.state["hours"]["Sägen"]["shifts"] = [[[360, 840], [480, 960]]] * 5 + [[], []]
        self.assertEqual(shop.hours("Sägen", BEGAN.date()), 10)

    def finished(self, shop, minutes, **step):
        """When an order with this much work at one machine is done, and when it began."""
        shop.job({"id": "a", "number": "a", "order": "a", "article": "WS-SHAFT", "sku": "WS-SHAFT", "quantity": minutes - 1, "due": "2027-01-29",
                  "steps": [{"id": "s", "title": "10 Sägen", "begun": False, "done": False, "group": "Sägen", "setup": 1, "piece": 1, "pieces": None, **step}]})
        shop.material(shop.state["jobs"]["a"])
        shop.chance = lambda *what: SimpleNamespace(lognormvariate=lambda *_: 1, gauss=lambda *_: 1, expovariate=lambda _: 1e9, random=lambda: 0.9)
        shop.customers, events, guess = lambda *_: None, [], []
        while shop.state["jobs"]["a"]["status"] != "ready" and shop.now < BEGAN + 7 * DAY:
            events += shop.advance(shop.now + simulation.MINUTE)
            if not guess:
                guess += [shop.ends(machine) for machine in shop.state["machines"] if machine["work"]]
        begun = next(one["at"] for one in events if one["kind"] == "works")
        return begun, simulation.text(shop.now), guess[0]

    def test_a_day_holds_no_more_work_than_nabs_plans(self):
        for times in (("06:00-14:00", "13:30-22:00"), ("06:00-14:00", "13:45-22:00"), ("06:00-14:00", "14:00-22:00")):
            with self.subTest(times=times):
                self.assertEqual(self.finished(self.in_shifts(*times), 900)[1][:10], "2026-12-07")
                began, done, guess = self.finished(self.in_shifts(*times), 901)
                self.assertEqual((began, done[:13], simulation.text(guess)[:13]), ("2026-12-07T06:00", "2026-12-08T06", "2026-12-08T06"))

    def test_an_early_shift_begins_orders_of_its_day(self):
        for start in ({}, {"start": "2026-12-07"}):
            self.assertEqual(self.finished(self.in_shifts("05:30-13:30"), 10, **start)[0], "2026-12-07T05:30")
        self.assertEqual(self.finished(self.in_shifts("05:30-13:30"), 10, start="2026-12-08")[0], "2026-12-08T05:30")
        # After midnight the night shift still belongs to the evening, until the early shift of the new day takes over.
        self.assertEqual(self.finished(self.in_shifts("22:00-06:00"), 10, start="2026-12-08")[0], "2026-12-08T22:00")
        self.assertEqual(self.finished(self.in_shifts("22:00-06:00", "05:30-13:30"), 10, start="2026-12-08")[0], "2026-12-08T05:30")

    def test_work_outside_counts_from_the_day_of_the_shift(self):
        shop = self.in_shifts("05:30-13:30")
        shop.job({"id": "a", "number": "a", "order": "a", "article": "WS-SHAFT", "sku": "WS-SHAFT", "quantity": 1, "due": "2027-01-29", "steps": [
            {"id": "s", "title": "10 Sägen", "begun": False, "done": False, "group": "Sägen", "setup": 1, "piece": 1, "pieces": None},
            {"id": "o", "title": "20 Härten", "begun": False, "done": False, "days": 2, "pieces": None}]})
        shop.material(shop.state["jobs"]["a"])
        shop.advance(BEGAN)
        self.assertEqual(shop.state["jobs"]["a"]["status"], "outside")
        self.assertGreaterEqual(shop.state["jobs"]["a"]["back"], "2026-12-09")

    def test_the_company_is_closed_on_its_holidays(self):
        """As NABS 2027.01.01.2: nobody works, unless a group has other hours for that day alone; the night before goes on."""
        shop = self.in_shifts("05:30-13:30", "22:00-05:30")
        shop.state["closed"] = ["2026-12-08"]
        plan = shop.state["hours"]["Sägen"] = {"week": [8] * 5 + [0, 0], "exceptions": [
            {"from": "2026-12-07", "through": "2026-12-11", "hours": 10, "only_closed": False}]}
        self.assertEqual([shop.hours("Sägen", BEGAN.date() + n * DAY) for n in range(6)], [10, 0, 10, 10, 10, 0])
        plan["exceptions"].append({"from": "2026-12-08", "through": "2026-12-08", "hours": 4, "only_closed": True})
        self.assertEqual(shop.hours("Sägen", BEGAN.date() + DAY), 4)
        self.assertEqual([connector.all_closed(plan["exceptions"][n], [8] * 5 + [0, 0], ["2026-12-08"]) for n in (0, 1)], [False, True])
        found = {}
        while shop.now < BEGAN + 3 * DAY:
            shop.advance(shop.now + 30 * simulation.MINUTE)
            found[shop.now.strftime("%a %H:%M")] = shop.works("CNC-Drehen")
        self.assertEqual([found[at] for at in ("Tue 01:00", "Tue 05:30", "Tue 12:00", "Tue 23:00", "Wed 02:00", "Wed 06:00")],
                         [True, False, False, False, False, True])
        self.assertEqual([str(shop.after(BEGAN.date(), n)) for n in (1, 2, 4)], ["2026-12-09", "2026-12-10", "2026-12-14"])
        shop.now = BEGAN.replace(hour=12)
        self.assertEqual(preview.next_shift(shop)[0].day, 8)  # Sägen has its four hours
        del shop.state["hours"]["Sägen"]["exceptions"][1]
        self.assertEqual(preview.next_shift(shop)[0], BEGAN.replace(day=9, hour=5, minute=30))

    def test_a_week_with_a_holiday_has_the_hours_of_nabs(self):
        """DE-BW, 6:00 to 14:00 with a break of 30 minutes: 30 hours in the week of 4 January 2027, not 37.5; company holidays alike."""
        week = [datetime.date(2027, 1, 4) + n * DAY for n in range(7)]
        for closed, hours in (([], 37.5), (["2027-01-06"], 30), (["2027-01-05", "2027-01-06", "2027-01-07"], 15)):
            shop = self.in_shifts("06:00-14:00")
            shop.state["closed"], shop.now = closed, datetime.datetime(2027, 1, 4)
            self.assertEqual(sum(shop.hours("Sägen", day) for day in week), hours)
            worked = 0
            shop.advance(shop.now)
            for _ in range(7 * 1440):
                worked += shop.works("Sägen")
                shop.now += simulation.MINUTE
            self.assertEqual(worked / 60, hours)
        machine = shop.state["machines"][0]  # eight hours of work on Monday at 12:00 end after the company holidays
        machine["work"], shop.now = {"setup_left": 0, "piece": 1, "pieces": 480, "good": 0, "scrap": 0, "ready": 0, "phase": 0}, datetime.datetime(2027, 1, 4, 12)
        self.assertEqual(shop.ends(machine), datetime.datetime(2027, 1, 8, 12, 30))
        shop.now = datetime.datetime(2027, 1, 4, 15)
        self.assertEqual(preview.next_shift(shop)[0], datetime.datetime(2027, 1, 8, 6))

    def test_the_page_shows_a_shop_that_has_not_moved_yet(self):
        """After a start the page is there before the first minute, and it shows the same as before the stop."""
        shop = self.in_shifts("06:00-14:00")
        self.assertEqual(len(server.snapshot(shop, "")["machines"]), 36)
        for name, start in (("a", "2026-12-07"), ("b", "2026-12-09")):
            shop.job({"id": name, "number": name, "order": name, "article": "WS-SHAFT", "sku": "WS-SHAFT", "quantity": 1, "due": "2027-01-29", "steps": [
                {"id": name, "title": "10 Sägen", "begun": False, "done": False, "group": "Sägen", "setup": 1, "piece": 1, "pieces": None, "start": start}]})
            shop.material(shop.state["jobs"][name])
        for now in (BEGAN.replace(hour=12), BEGAN.replace(hour=23), BEGAN + 5 * DAY):  # at work, in the evening, on Saturday
            shop.state["now"] = simulation.text(now)
            fresh = simulation.Shop(json.loads(json.dumps(shop.state)))
            first = server.snapshot(fresh, "")
            self.assertEqual(first["queues"]["Sägen"]["count"], 1 + (now.day == 12))
            fresh.advance(fresh.now)
            self.assertEqual(server.snapshot(fresh, ""), first)

    def test_the_web_page_starts_with_a_new_journal_and_an_old_one(self):
        office = SimpleNamespace(zone=zoneinfo.ZoneInfo("Europe/Berlin"), nabs=None, reader=None, retell=lambda *_: None)
        with tempfile.TemporaryDirectory() as folder:
            for _ in range(2):
                factory = connector.Factory(folder + "/shop.db", office)
                self.assertIn(b'"machines"', server.Page(factory).event)
                factory.journal.db.close()

    def test_public_holidays_are_those_of_the_region_and_stay_when_they_are_over(self):
        answer = {"countries": [{"code": "DE", "days": [{"day": "2027-01-06", "name": "A", "regions": ["BW", "BY"]}, {"day": "2027-03-26", "name": "B"}]}]}
        calls, state, at = [], {}, [datetime.datetime(2027, 1, 5)]
        factory = SimpleNamespace(shop=SimpleNamespace(state=state), clock=lambda: at[0],
                                  connector=SimpleNamespace(nabs=SimpleNamespace(call=lambda *what: calls.append(what) or answer)))
        ask = lambda calendar: connector.Factory.public_holidays(factory, calendar)
        self.assertIsNone(ask(None))
        self.assertEqual((ask("DE")["days"], ask("DE-BW")["days"], ask("DE-HE")["days"]),
                         (["2027-03-26"], ["2027-01-06", "2027-03-26"], ["2027-03-26"]))
        state["public"], calls[:] = ask("DE-BW"), []
        self.assertEqual((ask("DE-BW"), calls), (state["public"], []))
        at[0], answer["countries"][0]["days"] = datetime.datetime(2027, 1, 7), answer["countries"][0]["days"][1:]
        self.assertEqual(ask("DE-BW")["days"], ["2027-01-06", "2027-03-26"])

    def test_the_time_lapse_never_shows_a_shift_that_has_begun(self):
        shop = self.in_shifts("05:30-13:30")
        for now, day in (("07T05:00", 7), ("07T05:30", 8), ("07T05:50", 8), ("07T12:00", 8), ("11T05:50", 14), ("12T03:00", 14)):
            shop.now = simulation.moment("2026-12-" + now)
            self.assertEqual(preview.next_shift(shop)[0], BEGAN.replace(day=day, hour=5, minute=30), now)
        night = self.in_shifts("22:00-06:00")
        night.now = BEGAN.replace(hour=21)
        self.assertEqual(preview.next_shift(night)[0], BEGAN.replace(hour=22))

    def test_a_standstill_goes_on_over_the_night_where_nabs_knows_the_shifts(self):
        state = simulation.new(BEGAN, 1.75)
        for plan in state["hours"].values():
            plan["shifts"] = [[[360, 840], [840, 1260]]] * 5 + [[], []]
        shop = simulation.Shop(state)
        machine = shop.state["machines"][0]
        machine["down"] = {"since": simulation.text(BEGAN), "reason": "Spindel", "left": 1000}
        said = [one for one in shop.advance(BEGAN + 2 * DAY) if one["kind"] in ("stops", "stopped") and one["machine"] == machine["id"]]
        self.assertEqual([(one["kind"], one.get("minutes")) for one in said[:2]], [("stops", None), ("stopped", 1440 + 99)])

    def test_the_time_lapse_shows_the_next_working_day(self):
        friday = simulation.Shop(json.loads(json.dumps(self.shop.state)))
        friday.advance(datetime.datetime(2027, 1, 8, 23))
        for now in (friday.now, friday.now + DAY, friday.now + 2 * DAY + datetime.timedelta(hours=4)):  # Friday and Saturday evening, Monday at 3
            friday.advance(now)
            before = json.dumps(friday.state)
            seen = preview.pictures(json.loads(before), lambda shop: server.snapshot(shop, ""))
            self.assertEqual((seen[0]["now"], {one["preview"] for one in seen}), ("2027-01-11T06:05", {"2027-01-11"}))
            self.assertGreater(max(sum(one["status"] == "run" for one in picture["machines"]) for picture in seen), 10)
            self.assertNotIn("nabs", seen[0])
            self.assertEqual(json.dumps(friday.state), before)

    def test_no_time_lapse_when_all_is_closed(self):
        state = simulation.new(BEGAN)
        for plan in state["hours"].values():
            plan["week"] = [0] * 7
        self.assertEqual(preview.pictures(state, dict), [])


class Journal(unittest.TestCase):
    def test_a_journal_from_before_goes_on(self):
        """As the version before wrote it: no begin of a phase, and time of people in the journal."""
        shop, _ = run(3)
        shop.advance(shop.now + datetime.timedelta(hours=8))
        phases = {}
        for job in shop.state["jobs"].values():
            job["sales"] = job["id"]
        for one in shop.state["machines"]:
            if one["work"]:
                phases[one["id"]] = one["work"].pop("from", None)
                del one["work"]["told"]
        broken = next(one for one in shop.state["machines"] if one["id"] not in phases)
        broken["down"] = {"id": "group standstill", "since": simulation.text(shop.now), "reason": "Spindel", "left": 30}
        path = tempfile.mkdtemp() + "/shop.db"
        old = {"kind": "time", "job": "a", "at": "x", "minutes": 5}
        connector.Journal(path).save(shop.state, [old])
        office = SimpleNamespace(zone=zoneinfo.ZoneInfo("Europe/Berlin"))
        with self.assertRaises(SystemExit):
            connector.Factory(path, office)
        connector.Journal(path).db.execute("UPDATE reports SET status = 'sent'")
        for _ in range(2):  # the second start changes nothing
            factory = connector.Factory(path, office)
            begun = {one["machine"]: one["since"] for one in map(json.loads, (row[0] for row in factory.journal.db.execute(
                "SELECT event FROM reports WHERE kind = 'works'")))}
            self.assertEqual(begun, {machine: since for machine, since in phases.items() if since})
            self.assertGreater(len(begun), 5)
            for kind in ("time", "runs"):
                self.assertEqual(factory.journal.db.execute("SELECT count(*) FROM reports WHERE kind = ?", [kind]).fetchone()[0], 1)
        self.assertEqual(factory.shop.state["machines_report_since"], simulation.text(shop.now))
        factory.shop.advance(shop.now + DAY)


class Material(unittest.TestCase):
    def test_finished_pieces_wait_for_the_next_delivery(self):
        """Raw parts are missing after scrap: no refusal, however often it is asked, also after a restart. Other refusals still end."""
        office = connector.Connector.__new__(connector.Connector)
        office.zone, answers = zoneinfo.ZoneInfo("Europe/Berlin"), {
            "a": (409, {"code": "inventory_refused", "detail": "missing 1 WS-RAW", "missing": [{"sku": "WS-RAW"}]}), "b": (409, {"code": "over_completion"})}
        office.nabs = SimpleNamespace(ask=lambda method, path, body: answers[path.split("/")[3]])
        path, pieces = tempfile.mkdtemp() + "/shop.db", {"kind": "pieces", "at": "x", "quantity": 1, "total": 1}

        def work(factory, rounds):
            for _ in range(rounds):
                factory.later.clear()
                while factory.pump():
                    pass
            return factory.journal.count()
        factory = connector.Factory(path, office)
        factory.journal.save(factory.shop.state, [pieces | {"job": "a"}, {"kind": "done", "at": "x", "job": "a"}, pieces | {"job": "b"}])
        said = work(factory, connector.PATIENCE + 3)
        self.assertEqual((said["open"], said["short"], said["stuck"], said["refused"]), (2, 1, 0, 1))
        self.assertTrue(factory.is_done())
        factory, answers["a"] = connector.Factory(path, office), (201, {})
        office.done = lambda event: None
        said = work(factory, 2)
        self.assertEqual((said["sent"], said["short"], said["refused"]), (2, 0, 1))


class Page(unittest.TestCase):
    def setUp(self):
        self.journal = connector.Journal(tempfile.mkdtemp() + "/shop.db")
        self.factory = SimpleNamespace(away=None, checked=0, journal=self.journal, connector=SimpleNamespace(zone=zoneinfo.ZoneInfo("Europe/Berlin")),
                                       shop=SimpleNamespace(state={"differences": []}))

    def test_a_refused_report_is_told_until_a_person_settles_it(self):
        self.assertIsNone(server.connection(self.factory)["checked"])
        self.factory.checked = 1798797900
        self.journal.save({}, [{"kind": "pieces", "job": "a", "at": "x"}, {"kind": "pieces", "job": "b", "at": "x"}])
        self.journal.save({}, settled=[(1, "refused", "422 More than a day")])
        for _ in range(3):
            self.journal.tried(2, "422")
        said = server.connection(self.factory)
        self.assertEqual(said["stuck"], 1)
        self.assertEqual((said["refused"], said["waiting"], said["checked"]), (1, 1, "2027-01-01T11:05"))
        self.assertEqual(self.journal.settle(), 1)
        self.assertEqual(server.connection(self.factory)["refused"], 0)

    def test_no_link_without_a_public_address(self):
        shop, events = run(2)
        links = lambda address: {one["work"]["link"] for one in server.snapshot(shop, address)["machines"] if "work" in one}
        self.assertEqual(links(""), {""})
        self.assertTrue(all(link.startswith("https://erp.example.com/manufacturing/") for link in links("https://erp.example.com")))


if __name__ == "__main__":
    unittest.main()
