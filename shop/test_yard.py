"""Goods in without NABS: python3 -m unittest shop.test_yard"""
import collections
import datetime
import json
import random
import tempfile
import unittest
import zoneinfo
from types import SimpleNamespace

from shop import connector, server, simulation, yard
from tests.workshop import DAY, PARTS

BEGAN = datetime.datetime(2026, 12, 7, 6)
LINES = [{"line": f"line {sku}", "sku": connector.blank(sku), "name": facts[0], "ordered": facts[3] * 3} for sku, facts in PARTS.items()]


def run(days, restarts=None, most=0):
    """Every working day something is bought. `restarts` decides when the shop is saved, forgotten and loaded again."""
    shop, seen = simulation.Shop(simulation.new(BEGAN, most=most)), []
    yard.switch(shop, True)
    for n in range(days * 48):
        if n % 48 == 4:
            yard.on_order(shop, f"purchase {n}", f"PO-{n}", LINES[n // 48 % 7:][:5])
        seen += shop.advance(BEGAN + (n + 1) * datetime.timedelta(minutes=30))
        if restarts and restarts.random() < .3:
            shop = simulation.Shop(json.loads(json.dumps(shop.state)))
    return shop, seen


class Yard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shop, cls.events = run(84)
        cls.kinds = collections.defaultdict(list)
        for one in cls.events:
            cls.kinds[one["kind"]].append(one)

    def test_the_same_after_restarts(self):
        shop, events = run(84, random.Random(3))
        self.assertEqual((events, shop.state), (self.events, self.shop.state))

    def test_all_that_was_ordered_comes_in_the_end(self):
        """However often a truck brings too little, damaged or wrong goods: never more than ordered, and nothing is forgotten."""
        ordered, came = collections.Counter(), collections.Counter()
        for n in range(4, 84 * 48, 48):
            ordered.update({(f"purchase {n}", line["line"]): line["ordered"] for line in LINES[n // 48 % 7:][:5]})
        for one in self.kinds["received"]:
            came.update({(one["purchase"], line["line"]): line["quantity"] for line in one["lines"]})
        for truck in self.shop.state["yard"]["trucks"]:
            if truck["status"] not in ("counted", "stored"):
                came.update({(truck["purchase"], load["line"]): load["ordered"] for load in truck["loads"]})
        self.assertEqual(came, ordered)

    def test_every_mistake_happens_and_is_told(self):
        found = collections.Counter(what for one in self.kinds["complained"] for line in one["lines"] for what in yard.TELLS if what in line)
        self.assertTrue(all(found[what] for what in yard.TELLS), found)
        self.assertGreater(len(self.kinds["announced"]), 10)

    def test_what_was_received_is_put_away_once(self):
        received = collections.Counter({(one["truck"], line["line"]): line["quantity"] for one in self.kinds["received"] for line in one["lines"]})
        stored = [(one["truck"], one["line"]) for one in self.kinds["shelved"]]
        waiting = [(truck["id"], load["line"]) for truck in self.shop.state["yard"]["trucks"] if truck["status"] == "counted"
                   for load in truck["loads"] if not load["stored"]]
        self.assertEqual(len(stored), len(set(stored)))
        self.assertEqual(sorted(stored + waiting), sorted(received))
        self.assertTrue(all(received[one["truck"], one["line"]] == one["quantity"] for one in self.kinds["shelved"]))

    def test_people_work_only_in_their_hours(self):
        for one in self.kinds["received"] + self.kinds["shelved"]:
            at = simulation.moment(one["at"])
            self.assertTrue(7 * 60 <= at.hour * 60 + at.minute < 15 * 60 + 30 and at.weekday() < 5, one["at"])

    def test_one_dock_and_one_person_for_each_task(self):
        shop = simulation.Shop(simulation.new(BEGAN, most=0))
        yard.switch(shop, True)
        for n in range(6):
            yard.on_order(shop, f"purchase {n}", f"PO-{n}", LINES)
        for truck in shop.state["yard"]["trucks"]:
            truck["due"] = simulation.text(BEGAN + DAY)
        both = 0
        for n in range(6 * 1440):
            shop.advance(shop.now + simulation.MINUTE)
            tasks = [(one["task"], one["truck"], one["load"]) for one in shop.state["yard"]["people"] if one["task"]]
            self.assertEqual(len(tasks), len(set(tasks)))
            self.assertLessEqual(sum(task == "unload" for task, *_ in tasks), 1)
            both += len(tasks) == 2
            server.snapshot(shop, "")
        self.assertGreater(both, 100)
        self.assertGreater(shop.state["yard"]["totals"]["waited"], 60)

    def test_switched_off_and_on_again(self):
        """Nothing that is on its way gets lost, and a journal without goods in goes on with it."""
        shop = simulation.Shop(simulation.new(BEGAN, most=0))
        shop.state["deliveries"]["old"] = {"due": simulation.text(BEGAN + DAY), "here": False, "late": 0}
        yard.switch(shop, True)
        for n in range(4):
            yard.on_order(shop, f"purchase {n}", f"PO-{n}", LINES)
        seen = []
        while not any(one["kind"] == "received" for one in seen):
            seen += shop.advance(shop.now + simulation.MINUTE)
        seen += yard.switch(shop, False)
        self.assertNotIn("yard", shop.state)
        seen += shop.advance(shop.now + 20 * DAY)
        first = next(one for one in seen if one["kind"] == "received")
        self.assertEqual(sorted(one["line"] for one in seen if one["kind"] == "shelved"), sorted(line["line"] for line in first["lines"]))
        everything = {one["purchase"] for one in seen if one["kind"] == "delivered"}
        complete = not any(one["kind"] == "announced" for one in seen)
        self.assertEqual(everything | ({first["purchase"]} if complete else set()), {"old", *(f"purchase {n}" for n in range(4))})


class Reports(unittest.TestCase):
    """What the connector makes of it. The answers are those of NABS."""

    def setUp(self):
        self.asked, self.answers = [], {}

        def ask(method, path, body=None):
            self.asked.append((method, path, body))
            return self.answers[method, path.split("?")[0]]
        self.office = connector.Connector.__new__(connector.Connector)
        self.office.nabs = connector.Nabs.__new__(connector.Nabs)
        self.office.nabs.ask = ask
        self.office.zone, self.office.warehouse = zoneinfo.ZoneInfo("Europe/Berlin"), "w"
        self.office.shelves = {None: "gate", "WS-RAW-SHAFT": "R1", "": "R0"}

    def test_nabs_decides_how_much_it_takes(self):
        path = "/inventory/purchase-orders/p/receipts"
        event = {"kind": "received", "purchase": "p", "truck": "t", "at": "2026-12-07T09:00", "lines": [{"line": "l", "sku": "WS-RAW-SHAFT", "quantity": 7}]}
        self.answers["GET", path] = 200, {"receipts": [], "lines": [{"line_id": "l", "open": {"value": "5"}}]}
        with self.assertRaises(connector.Refused):  # a person has booked some of it already: nobody books over that
            self.office.send("received", event)
        self.assertEqual([method for method, *_ in self.asked], ["GET"])
        self.answers["GET", path] = 200, {"receipts": [], "lines": [{"line_id": "l", "open": {"value": "9"}}]}
        self.answers["POST", path] = 201, {}
        self.office.send("received", event)
        self.assertEqual(self.asked[-1][2]["lines"], [{"line_id": "l", "quantity": connector.ea(7), "location_id": "gate"}])
        self.answers["GET", path] = 200, {"receipts": [{"receipt_id": simulation.name_id("t", "receipt")}], "lines": []}
        del self.answers["POST", path]
        self.office.send("received", event)  # only the answer got lost

    def test_goods_go_where_nabs_has_the_article(self):
        event = {"kind": "shelved", "purchase": "p", "truck": "t", "line": "l", "sku": "WS-RAW-SHAFT", "quantity": 7}
        place = lambda name, pieces: {"location_id": name, "quantity": {"value": str(pieces)}}
        stock = lambda *places: (200, {"warehouses": [{"warehouse_id": "w", "shelves": list(places)}]})
        self.answers["POST", "/inventory/shelf-moves"] = 201, {}
        for places, shelf in (((place("gate", 7),), "R1"), ((place("R9", 1), place("gate", 7)), "R9")):
            self.answers["GET", "/inventory/article-stock"] = stock(*places)
            self.office.send("shelved", event)
            self.assertEqual(self.asked[-1][2]["to_location_id"], shelf)
        self.answers["POST", "/inventory/shelf-moves"] = 409, {"type": "https://notbs.org/problems/inventory-shelf-short"}
        self.answers["GET", "/inventory/article-stock"] = stock()
        self.assertEqual(self.office.send("shelved", event)[0], "kept")
        self.answers["POST", "/inventory/shelf-moves"] = 422, {"title": "No such shelf"}
        with self.assertRaises(connector.Refused):
            self.office.send("shelved", event)


if __name__ == "__main__":
    unittest.main()
