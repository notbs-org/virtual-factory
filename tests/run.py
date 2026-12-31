"""Tests with real lines against a real installation; see README.md.

    python3 tests/run.py CASE
"""

import datetime
import json
import os
import re
import sys
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from factory import Books, Bridge, Gate, Lines, Office, ea, log
from shop import Foreman, Shop, group, step

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge import booked_since

ARTICLE = "BG-4004"  # of the demo company; without serial numbers


def number(order):
    return order["assembly_order_number"]


def start(quantities, parts_for=None):
    """One order for each line, all of the same article, so that they share the stock of its parts."""
    office, lines = Office(), Lines()
    time.sleep(1)
    for index in range(len(quantities)):
        lines.control(f"/restart?line={index + 1}")
    parts_for, orders = parts_for or {}, [None] * len(quantities)
    # An order short of parts comes last: NABS gives newly counted parts to the orders that wait for them.
    for index in sorted(range(len(quantities)), key=lambda index: index + 1 in parts_for):
        orders[index] = office.order(ARTICLE, quantities[index], parts_for.get(index + 1))
    books = Books(office, lines, orders)
    for index, order in enumerate(orders):
        log(f"line{index + 1}: {number(order)}, {quantities[index]} pieces")
    return office, lines, orders, books


def own(orders):
    return {number(order): [f"line{index + 1}"] for index, order in enumerate(orders)}


def parallel():
    """Three lines at once. Line 2 runs out of parts, the bridge of line 3 is killed; line 1 must not notice."""
    office, lines, orders, books = start([4, 6, 10], parts_for={2: 3})
    bridges = [Bridge(f"line{index + 1}", number(order)) for index, order in enumerate(orders)]
    bridges[2].until("4 von")
    bridges[2].process.kill()
    log("line3: bridge killed")
    assert bridges[1].wait() == 1, "line 2 should stop for parts"
    time.sleep(8)
    log("line3 stands:", lines.last("line3")[1:])
    assert lines.last("line3")[3] == "held"
    bridges[2] = Bridge("line3", number(orders[2]))
    assert bridges[0].wait() == bridges[2].wait() == 0
    assert lines.pauses("line1", number(orders[0])) == 0, "line 1 paused"
    return books.compare(own(orders))


def speed():
    """One line at each speed it can be set to: does it still get its release in time?"""
    agree = True
    for factor in (8, 4, 2, 1, 0.5):
        _, lines, orders, books = start([5])
        first, began = lines.control(f"/speed?line=1&x={factor}")[0]["time"], time.time()
        code = Bridge("line1", number(orders[0])).wait()
        seconds = time.time() - began
        reached = (lines.control("/state")[0]["time"] - first) / seconds
        log(f"speed {factor}: bridge {code}, {seconds:.0f} s, simulator reached {reached:.1f}, "
            f"{lines.pauses('line1', number(orders[0]))} pauses")
        agree &= books.compare(own(orders)) and code == 0
    return agree


def shared():
    """Two people start the same order on two lines."""
    office, lines, orders, books = start([6])
    lines.control("/restart?line=2")
    name = number(orders[0])
    bridges = [Bridge(line, name) for line in ("line1", "line2")]
    missing = {}
    for bridge in bridges:
        code = bridge.wait()
        log(bridge.line, "bridge ended with", code)
        said = "\n".join(bridge.said)
        assert code == 0 or (code == 1 and "von einer anderen Linie" in said), said
        match = re.search(r"Von der Linie noch nicht in NABS gebucht: (\d+)\.", said)
        missing[bridge.line] = int(match[1]) if match else 0
    time.sleep(6)
    # Check each line separately: a surplus on one cannot cover a loss on the other.
    order = office.assembly(orders[0])
    assert int(order["completed"]["value"]) > 0
    for bridge in bridges:
        line = bridge.line
        booked, other = booked_since(order, 0, line)
        made = lines.good(line, name)
        log(f"{line}: counted {made}, booked {booked}, reported unbooked {missing[line]}")
        assert made == booked + missing[line], f"{line}: unexplained difference"
        assert lines.last(line)[3] in ("held", "done")
        if other:
            assert any("von einer anderen Linie" in text for text in bridge.said)
    return books.compare({name: list(missing)}, missing)


def lowered():
    """The office lowers the assembly order from 10 to 5 while the line runs. Then the next order comes."""
    office, lines, orders, books = start([10])
    bridge = Bridge("line1", number(orders[0]))
    bridge.until("3 von")
    office.call("PUT", f"/manufacturing/assembly-orders/{orders[0]['id']}/quantity", {"quantity": ea(5)})
    log("office lowers the assembly order to 5")
    assert bridge.wait() == 0
    assert any("Linie leeren" in text for text in bridge.said)
    assert lines.last("line1")[2:] == (5, "held")
    agree = books.compare(own(orders))
    log("line1:", lines.last("line1")[1:])
    lines.control("/restart?line=1")
    following = office.order(ARTICLE, 2)
    log("next order after clearing the line:", number(following))
    next_books = Books(office, lines, [following])
    assert Bridge("line1", number(following)).wait() == 0
    return next_books.compare(own([following])) and agree


class Check:
    """Compares step by step and remembers whether all was as expected."""

    agree = True

    def expect(self, what, seen, wanted):
        same = seen == wanted
        self.agree &= same
        log("ok  " if same else "NOT ", what + ":", seen, "" if same else f"expected {wanted}")


class TakeBack(Check):
    """One assembly order whose pieces are reported by hand and taken back."""

    def __init__(self, office, order):
        self.office, self.order = office, order
        self.path = f"/manufacturing/assembly-orders/{order['id']}"
        self.parts = [part["sku"] for part in order["components"]]

    def report(self, client=None, **more):
        body = {"command_id": str(uuid.uuid4()), "quantity": ea(1)} | more
        return body["command_id"], self.refusal((client or self.office).ask("POST", self.path + "/completions", body))

    def take(self, completion, client=None, **more):
        body = {"command_id": str(uuid.uuid4()), "completion_id": completion, "quantity": ea(1),
                "reason": "Counted twice"} | more
        return self.refusal((client or self.office).ask("POST", self.path + "/take-backs", body))

    @staticmethod
    def refusal(answer):
        """(status, why): NABS answers a refusal as problem+json, which `ask` leaves as text."""
        status, body = answer
        if isinstance(body, str):
            problem = json.loads(body) if body.startswith("{") else {}
            _, _, kind = problem.get("type", "").partition("/problems/")
            return status, problem.get("reason") or problem.get("code") or kind or None
        return status, None

    def state(self):
        """Everything that must move together: order, finished article, parts and their reservation."""
        now = self.office.assembly(self.order)
        held = self.office.call("GET", f"/inventory/assembly-orders/{self.order['id']}")["components"]
        return {"completed": int(now["completed"]["value"]), "state": now["state"],
                "article": self.office.stock(self.order["sku"]), "parts": [self.office.stock(sku) for sku in self.parts],
                "free": [self.office.stock(sku, "available") for sku in self.parts],
                "reserved": [part["reserved"]["value"] for part in held],
                "consumed": [part["consumed"]["value"] for part in held]}


def taken_back():
    """A piece too many is reported by hand and taken back, then finished for real. Then what must be refused."""
    office = Office()
    order = office.order(ARTICLE, 3)
    test = TakeBack(office, order)
    test.report()
    before = test.state()
    log("one piece finished:", before)
    wrong, answer = test.report()
    test.expect("a piece too many reported", (answer, test.state()["completed"]), ((201, None), 2))

    command = str(uuid.uuid4())
    test.expect("taken back", test.take(wrong, command_id=command), (201, None))
    test.expect("all as before", test.state(), before)
    test.expect("same command again", test.take(wrong, command_id=command), (200, None))
    test.expect("booked once", test.state(), before)
    test.expect("same command, other reason", test.take(wrong, command_id=command, reason="Other"), (409, "command_reused"))
    test.expect("taken back twice", test.take(wrong)[0], 409)
    test.expect("unknown completion", test.take(str(uuid.uuid4())), (409, "unknown_completion"))
    test.expect("no reason", test.take(wrong, reason="")[0], 422)
    test.expect("the line's access", test.take(wrong, Office(os.environ | {
        "OFFICE_CLIENT_ID": os.environ["NABS_CLIENT_ID"],
        "OFFICE_CLIENT_SECRET": os.environ["NABS_CLIENT_SECRET"]}))[0], 403)
    test.expect("nothing moved", test.state(), before)

    test.expect("old report sent again", test.report(command_id=wrong)[1], (200, None))
    test.expect("still open", test.state(), before)
    test.report()
    last, answer = test.report()
    test.expect("finished for real", (answer, test.state()["state"]), ((201, None), "completed"))
    test.expect("one too many", test.report()[1][0], 409)
    test.take(last)
    test.expect("a completed order is open again", test.state()["state"], "open")
    last, _ = test.report()

    path = f"/inventory/sales-orders/{order['sales_order_id']}/shipments"
    for _ in range(40):  # Inventory reserves finished pieces for the customer order by itself
        status, answer = office.ask("POST", path, {"command_id": str(uuid.uuid4()), "lines": [
            {"line_id": order["line_id"], "quantity": ea(3)}]})
        if status == 201:
            break
        time.sleep(0.5)
    test.expect("shipped", status, 201)
    before = test.state()
    test.expect("a shipped piece", test.take(last), (409, "already_shipped"))
    test.expect("nothing moved", test.state(), before)
    return test.agree


def interrupted():
    """A piece the line made is taken back while it runs. The bridge has to stop the line and say why."""
    office, lines, orders, books = start([5])
    name = number(orders[0])
    test = TakeBack(office, orders[0])
    bridge = Bridge("line1", name)
    bridge.until("3 von")
    test.expect("taken back", test.take(office.assembly(orders[0])["completions"][-1]["command_id"]), (201, None))
    test.expect("bridge", bridge.wait(), 1)
    test.expect("says why", any("zurückgenommen" in text for text in bridge.said), True)
    time.sleep(6)
    test.expect("line", lines.last("line1")[2:], (3, "held"))
    test.expect("NABS", test.state()["completed"], 2)

    lines.control("/restart?line=1")
    bridge = Bridge("line1", name)
    test.expect("started again", bridge.wait(), 1)
    test.expect("says why", any("zurückgenommen" in text for text in bridge.said), True)
    test.expect("nothing booked", test.state()["completed"], 2)
    for _ in range(3):
        test.report()
    test.expect("finished by hand", test.state()["state"], "completed")
    test.expect("next order", Bridge("line1", number(office.order(ARTICLE, 1))).wait(), 0)
    return test.agree


def article(office, sku, components):
    """An assembly made for these tests, unless it is there from an earlier run."""
    if office.ask("GET", f"/manufacturing/boms/{sku}/v1.0")[0] == 404:
        office.call("POST", "/manufacturing/boms:import", {"sku": sku, "name": f"Test {sku}", "components": components})
        office.call("POST", f"/manufacturing/boms/{sku}/draft/release", {"expected_version": 1})


def measured():
    """Pieces with parts in metres and kilograms are taken back, to the last decimal."""
    office, sku = Office(), "VF-CABINET"
    article(office, sku, [
        {"sku": "VF-CABLE", "name": "Cable", "quantity": "2.345", "unit": "M"},
        {"sku": "VF-GREASE", "name": "Grease", "quantity": "0.125", "unit": "KG"},
        {"sku": "VF-SENSOR", "name": "Sensor", "quantity": "2", "unit": "EA"}])
    order = office.order(sku, 7, price="250")
    test = TakeBack(office, order)
    states = [test.state()]
    log("nothing finished:", states[0])
    for _ in range(3):
        test.report()
        states.append(test.state())
    log("3 finished:", states[3])
    several, answer = test.report(quantity=ea(4))
    test.expect("4 more in one report", (answer, test.state()["state"]), ((201, None), "completed"))
    test.expect("all 4 taken back", test.take(several, quantity=ea(4)), (201, None))
    test.expect("as with 3", test.state(), states[3])
    for left, completion in ((2, 0), (1, 1), (0, 2)):  # the oldest first
        completion = office.assembly(order)["completions"][completion]["command_id"]
        test.expect("one taken back", test.take(completion), (201, None))
        test.expect(f"as with {left}", test.state(), states[left])
    test.report(quantity=ea(7))
    done = test.state()
    test.expect("all finished", (done["state"], done["consumed"]), ("completed", ["16.415", "0.875", "14"]))
    return test.agree


def partly_shipped():
    """1 of 3 pieces is shipped. The other 2 can be taken back, the shipped one cannot."""
    agree = True
    for sku, serial in ((ARTICLE, False), ("BG-4005", True)):  # without and with serial numbers
        office = Office()
        order = office.order(sku, 3, price="250")
        test = TakeBack(office, order)
        names = [f"VF-{uuid.uuid4().hex[:8]}" for _ in range(3)]
        each = [{"serial_numbers": [name]} if serial else {} for name in names]
        pieces = [test.report(**more)[0] for more in each]
        path = f"/inventory/sales-orders/{order['sales_order_id']}/shipments"

        def ship(which):
            line = {"line_id": order["line_id"], "quantity": ea(len(which))}
            if serial:
                line["serial_numbers"] = [names[piece] for piece in which]
            return office.ask("POST", path, {"command_id": str(uuid.uuid4()), "lines": [line]})[0]

        test.expect(f"{sku}: 1 of 3 shipped", ship([0]), 201)
        shipped = test.state()
        if serial:
            test.expect("the shipped piece", test.take(pieces[0], **each[0]), (409, "already_shipped"))
            test.expect("nothing moved", test.state(), shipped)
        for piece in (1, 2):
            test.expect("a piece in stock", test.take(pieces[piece], **each[piece]), (201, None))
        now = test.state()
        test.expect("1 finished, 2 fewer in stock", (now["completed"], shipped["article"] - now["article"]), (1, 2))
        test.expect("the shipped piece", test.take(pieces[0], **each[0]), (409, "already_shipped"))
        for piece in (1, 2):
            test.expect("finished again", test.report(**each[piece])[1], (201, None))
        test.expect("as before", test.state(), shipped)
        test.expect("the rest shipped", ship([1, 2]), 201)
        agree &= test.agree
    return agree


def built_in():
    """A piece built beforehand goes into a machine. It cannot be taken back until the machine is."""
    agree = True
    screws = [{"sku": "VF-SCREW", "name": "Screw", "quantity": "4", "unit": "EA"}]
    article(Office(), "VF-GUARD", screws)
    article(Office(), "VF-STATION", screws + [
        {"sku": "VF-GUARD", "name": "Test VF-GUARD", "quantity": "1", "unit": "EA", "components": screws}])
    for sku in ("VF-STATION", "BG-4002"):  # its parts without and with serial numbers
        office = Office()
        machine = TakeBack(office, office.order(sku, 1, parts_for=0, price="900"))
        coverage = office.call("GET", f"/inventory/sales-orders/{machine.order['sales_order_id']}/stock-coverage")
        parts = []
        for line in coverage["lines"]:
            if not line.get("assembly_order_id"):
                continue
            if not line.get("assembled"):
                office.add(line["sku"], Decimal(line["outstanding"]["value"]), line["outstanding"]["unit"])
                continue
            for part in office.call("GET", f"/manufacturing/boms/{line['sku']}/v1.0")["lines"]:
                per = part.get("quantity") or ea(part["pieces"])
                office.add(part["sku"], Decimal(per["value"]), per["unit"])
            parts.append(TakeBack(office, office.build(
                machine.order["sales_order_id"], line["line_id"], int(line["outstanding"]["value"]))))
        log(f"{sku}: built beforehand:", [part.order["sku"] for part in parts])
        assert parts, "the machine needs a part built beforehand"
        reports = []
        for part in parts:
            completion, answer = part.report()
            machine.expect("part finished", answer, (201, None))
            machine.expect("part taken back before it is used", part.take(completion), (201, None))
            reports.append(part.report()[0])
        whole, answer = machine.report()
        machine.expect("machine finished", answer, (201, None))
        before = [part.state() for part in parts]
        for part, completion in zip(parts, reports):
            machine.expect("part in the machine", part.take(completion), (409, "already_installed"))
        machine.expect("nothing moved", [part.state() for part in parts], before)
        machine.expect("machine taken back", machine.take(whole), (201, None))
        for part, completion in zip(parts, reports):
            machine.expect("now the part", part.take(completion), (201, None))
            machine.expect("part open again", part.state()["state"], "open")
        agree &= machine.agree
    return agree


def gone():
    """A finished piece is no longer in stock: somebody counted one less."""
    office = Office()
    test = TakeBack(office, office.order(ARTICLE, 2))
    completion, _ = test.report()
    office.add(ARTICLE, -1)
    before = test.state()
    log("counted one less:", before)
    test.expect("the missing piece", test.take(completion), (409, "not_in_stock"))
    test.expect("nothing moved", test.state(), before)
    return test.agree


def bottleneck():
    """One line makes parts for two others. One of these is overbooked, then breaks down in the middle of an order."""
    office, lines = Office(), Lines()
    screws = [{"sku": "VF-SCREW", "name": "Screw", "quantity": "4", "unit": "EA"}]
    article(office, "VF-GUARD", screws)
    article(office, "VF-STATION", screws + [
        {"sku": "VF-GUARD", "name": "Test VF-GUARD", "quantity": "1", "unit": "EA", "components": screws}])
    foreman = Foreman(office, {"Vormontage": [], "Endmontage Nord": ["Endmontage Süd"],
                               "Endmontage Süd": ["Endmontage Nord"]},
                      agree=lambda _: log("MENSCH: ja") or True)
    before = foreman.groups()
    parts, north, south = group("Vormontage", 8), group("Endmontage Nord", 8), group("Endmontage Süd", 3)
    others = [own for own in before["groups"] if own["name"] not in foreman.stand_ins]
    office.call("PUT", "/manufacturing/machine-groups", {
        "expected_revision": before["revision"], "gap_days": before["gap_days"], "groups": others + [parts, north, south],
        **{key: before[key] for key in ("shifts",) if key in before}})
    today = datetime.date.today()
    friday = today + datetime.timedelta(days=18 - today.weekday())  # of the week after next, a whole week to plan
    skus = ("VF-STATION", "VF-GUARD", "VF-SCREW")
    orders = []
    # Before the orders: up to NABS 2026.12.29.1 a first count does not reach orders that wait already.
    for sku, free in (("VF-GUARD", 0), ("VF-SCREW", 8 * 13)):
        office.add(sku, free - office.stock(sku, "available"))
    for pieces, needed in ((4, 16), (6, 24), (3, 10)):
        station = office.order("VF-STATION", pieces, price="900", delivery=friday, count=False)
        coverage = office.call("GET", f"/inventory/sales-orders/{station['sales_order_id']}/stock-coverage")
        [line] = [line for line in coverage["lines"] if line["sku"] == "VF-GUARD"]
        guard = office.build(station["sales_order_id"], line["line_id"], pieces)
        office.call("PUT", f"/manufacturing/workload/orders/{station['sales_order_id']}/steps", {
            "expected_revision": 0, "steps": [step(guard, parts, pieces), step(station, north, needed)]})
        orders += [guard, station]
    stock = {sku: office.stock(sku) for sku in skus}

    foreman.show()
    assert foreman.solve()
    foreman.show()
    planned = [kind for kind, _ in foreman.done]
    shop = Shop(office, foreman, lines, {"Vormontage": "line1", "Endmontage Nord": "line2", "Endmontage Süd": "line3"})
    broken, until = False, time.time() + 400
    while not shop.turn():
        assert time.time() < until, "the shop takes too long"
        if not broken and int(office.assembly(orders[3])["completed"]["value"]) >= 2:
            broken = True
            log("Endmontage Nord FÄLLT AUS, das Ersatzteil kommt erst nach dem Liefertermin")
            lines.control("/stop?line=2")
            time.sleep(4)  # the bridge books what was counted
            foreman.other_hours("Endmontage Nord", today, friday, 0, "Störung")
            foreman.show()
            assert foreman.solve()
            foreman.show()
        time.sleep(2)
    foreman.show()

    agree, expected = broken, dict.fromkeys(skus, 0)
    for order in orders:
        name, now = number(order), office.assembly(order)
        done = int(now["completed"]["value"])
        good = {line: lines.good(line, name) for line in sorted(shop.made_on[name])}
        agree &= sum(good.values()) == done == int(order["quantity"]["value"])
        log(f"{name} {order['sku']}: lines {good}, NABS {done} of {order['quantity']['value']} ({now['state']})")
        expected[order["sku"]] += done
        for part in order["components"]:
            expected[part["sku"]] -= done * int(part["per_unit"]["value"])
    for sku in skus:
        moved = office.stock(sku) - stock[sku]
        agree &= moved == expected[sku]
        log(f"{sku}: expected {expected[sku]:+}, stock {moved:+}")
    agree &= shop.made_on[number(orders[3])] == {"line2", "line3"}
    log("planned:", planned, "after the breakdown:", [kind for kind, _ in foreman.done[len(planned):]])
    now = foreman.groups()
    office.call("PUT", "/manufacturing/machine-groups", {
        "expected_revision": now["revision"], "gap_days": now["gap_days"], "groups": others,
        **{key: now[key] for key in ("shifts",) if key in now}})
    log("AGREE" if agree else "DIFFERENT")
    return agree


def serials():
    """Taking back a piece with a wrong serial number, one taken back already, and too few numbers."""
    office = Office()
    test = TakeBack(office, office.order("BG-4005", 4, price="250"))
    names = [f"VF-{uuid.uuid4().hex[:8]}" for _ in range(4)]
    three, answer = test.report(quantity=ea(3), serial_numbers=names[:3])
    test.expect("3 pieces in one report", answer, (201, None))
    single, answer = test.report(serial_numbers=names[3:])
    test.expect("a 4th in its own report", answer, (201, None))
    before = test.state()

    def refused(what, wanted, completion, quantity, numbers):
        test.expect(what, test.take(completion, quantity=ea(quantity), **({"serial_numbers": numbers} if numbers else {})), wanted)
        test.expect("  nothing moved", test.state(), before)

    unknown, needed = (422, "serial_number_unknown"), (422, "serial_numbers_needed")
    refused("a number that does not exist", unknown, three, 1, ["VF-NOPE"])
    refused("the number of another report", unknown, three, 1, names[3:])
    refused("one right, one wrong", unknown, three, 2, [names[0], "VF-NOPE"])
    refused("no number for 1 of 3", needed, three, 1, None)
    refused("1 number for 2 pieces", needed, three, 2, names[:1])
    refused("2 numbers for 1 piece", needed, three, 1, names[:2])
    refused("the same number twice", needed, three, 2, [names[0]] * 2)
    test.expect("the 2nd taken back", test.take(three, serial_numbers=[names[1]]), (201, None))
    before = test.state()
    refused("the 2nd again, 2 pieces left", unknown, three, 1, [names[1]])
    test.expect("the 4th taken back", test.take(single, serial_numbers=names[3:]), (201, None))
    before = test.state()
    refused("the 4th again, no piece left in its report", unknown, single, 1, names[3:])
    refused("the same, 3 pieces wanted", unknown, single, 3, names[3:])
    refused("a number that does not exist there", unknown, single, 1, ["VF-NOPE"])
    refused("no number there", (409, "inventory_refused"), single, 1, None)
    for name in (names[1], names[3]):
        test.expect("finished again", test.report(serial_numbers=[name])[1], (201, None))
    test.expect("completed", test.state()["state"], "completed")
    return test.agree


def away():
    """NABS is gone in the middle of an order: no answer, an error for a finished piece, an answer lost after booking."""
    office, lines, orders, books = start([10])
    order, name, gate, test = orders[0], number(orders[0]), Gate(), Check()
    bridge = Bridge("line1", name, env=gate.env)

    def outage(mode, after, seconds):
        bridge.until(f"{after} von")
        gate.mode = mode
        log(f"NABS {mode} for {seconds} s")
        time.sleep(seconds)
        test.expect("line", lines.last("line1")[3], "held")
        log(f"meanwhile: line {lines.good('line1', name)}, NABS {office.assembly(order)['completed']['value']}")
        gate.mode = "open"

    outage("away", 2, 12)
    outage("busy", 4, 9)
    outage("lost", 6, 9)
    test.expect("bridge", bridge.wait(), 0)
    test.expect("said so 3 times", sum("nicht erreichbar" in text for text in bridge.said), 3)
    once(test, office, order, 10)
    answers = {}
    for command, status in gate.reports:
        answers.setdefault(command, []).append(status)
    log("answers of NABS by piece:", list(answers.values()))
    test.expect("a piece booked before its answer was lost", any(own[:2] == [201, 200] for own in answers.values()), True)
    return books.compare(own(orders)) and test.agree


def once(test, office, order, pieces):
    """Every piece is in NABS exactly once."""
    booked = [entry["command_id"] for entry in office.assembly(order)["completions"]]
    test.expect("pieces booked", len(booked), pieces)
    test.expect("each once", len(set(booked)), pieces)


def restarted():
    """The bridge is killed and started again: at once, after the line has stopped, and with a piece not booked yet."""
    office, lines, orders, books = start([10])
    order, name, gate, test = orders[0], number(orders[0]), Gate(), Check()
    bridge = Bridge("line1", name, env=gate.env)
    for after, mode, pause in ((2, "open", 0), (4, "open", 12), (6, "busy", 8), (8, "lost", 4)):
        bridge.until(f"{after} von")
        gate.mode = mode
        if mode != "open":  # until the line has made a piece the bridge could not book, or got no answer for
            bridge.until("nicht erreichbar")
            test.expect("counted by the line, not known to be booked", lines.good("line1", name), after + 1)
        bridge.process.kill()
        time.sleep(pause)
        log(f"bridge killed, NABS {mode}: line {lines.last('line1')[2:]}, NABS {office.assembly(order)['completed']['value']}")
        gate.mode = "open"
        bridge = Bridge("line1", name, env=gate.env)
    test.expect("bridge", bridge.wait(), 0)
    once(test, office, order, 10)
    return books.compare(own(orders)) and test.agree


def scarce():
    """Two lines want the same part and there is only enough for 5 of 8 pieces."""
    office, lines, test = Office(), Lines(), Check()
    screws = [{"sku": "VF-BOLT", "name": "Bolt", "quantity": "2", "unit": "EA"}]
    for sku in ("VF-LEFT", "VF-RIGHT"):
        article(office, sku, screws)
    at_once = ThreadPoolExecutor(8)
    for line in (1, 2):
        lines.control(f"/restart?line={line}")
    for attempt in range(5):  # first only NABS: both assembly orders are created in the same moment
        orders = rivals(office, at_once)
        held = [part_of(office, order) for order in orders]
        log("reserved:", *(f"{number(order)} {part}" for order, part in zip(orders, held)))
        test.expect("bolts given away", sum(held), 10)
        if attempt == 4:
            break
        answers = Counter(at_once.map(lambda order: TakeBack(office, order).report()[1], orders * 4))
        log("8 pieces reported at the same moment:", dict(answers))
        done = [int(office.assembly(order)["completed"]["value"]) for order in orders]
        test.expect("finished, not more than there are bolts for", done, [part // 2 for part in held])
        test.expect("bolts left", office.stock("VF-BOLT"), Decimal(10 - 2 * sum(done)))
        Office.leave()

    lowest, stop = [], threading.Event()

    def watch():
        while not stop.is_set():
            stock = office.warehouse("VF-BOLT")
            lowest.append(min(Decimal(stock[field]["value"]) for field in ("in_stock", "available", "reserved")))
            time.sleep(0.2)

    watcher = threading.Thread(target=watch)
    watcher.start()
    names = [number(order) for order in orders]
    bridges = [Bridge(f"line{index + 1}", name) for index, name in enumerate(names)]
    codes = [bridge.wait() for bridge in bridges]
    done = [int(office.assembly(order)["completed"]["value"]) for order in orders]
    test.expect("made with 10 bolts", done, [part // 2 for part in held])
    test.expect("bridges", codes, [0 if count == 4 else 1 for count in done])
    office.add("VF-BOLT", 6)
    log("6 more bolts")
    for index, name in enumerate(names):
        if codes[index]:
            lines.control(f"/restart?line={index + 1}")
            test.expect("the rest", Bridge(f"line{index + 1}", name).wait(), 0)
    stop.set()
    watcher.join()
    for index, order in enumerate(orders):
        test.expect(f"{names[index]}: line, NABS", (lines.good(f"line{index + 1}", names[index]), int(
            office.assembly(order)["completed"]["value"])), (4, 4))
    test.expect(f"never below zero in {len(lowest)} looks", min(lowest) >= 0, True)
    test.expect("bolts left", office.stock("VF-BOLT"), Decimal(0))
    return test.agree


def rivals(office, at_once):
    """An order for 4 pieces each of two articles that need the same part, 10 of which are free."""
    office.add("VF-BOLT", 10 - office.stock("VF-BOLT", "available"))
    sold = [office.sell(sku, 4, price="50") for sku in ("VF-LEFT", "VF-RIGHT")]
    return list(at_once.map(lambda sale: office.build(sale["id"], sale["lines"][0]["id"], 4), sold))


def part_of(office, order, sku="VF-BOLT"):
    """How many of this part are reserved for the assembly order."""
    [part] = [part for part in office.call("GET", f"/inventory/assembly-orders/{order['id']}")["components"] if part["sku"] == sku]
    return int(part["reserved"]["value"])


def delivered():
    """The line waits for a bought part that arrives in two deliveries; then again, the second while it runs."""
    agree = True
    for running in (False, True):
        office, lines, test = Office(), Lines(), Check()
        time.sleep(1)
        lines.control("/restart?line=1")
        order = office.order(ARTICLE, 5, parts_for=0)
        books = Books(office, lines, [order])
        [late, *others] = order["components"]
        for part in others:
            office.add(part["sku"], 5 * Decimal(part["per_unit"]["value"]))
        each, name = int(late["per_unit"]["value"]), number(order)
        books.before = {sku: office.stock(sku) for sku in books.before}
        purchase, line = office.buy(order["sales_order_id"], late["sku"])
        log(f"{name}: {5 * each} {late['sku']} ordered")
        bridge = Bridge("line1", name)
        test.expect("without the part", (bridge.wait(), lines.good("line1", name)), (1, 0))
        test.expect("names it", any(late["sku"] in text for text in bridge.said), True)

        def receive(pieces, wanted=(201, None)):
            test.expect(f"goods receipt for {pieces}", TakeBack.refusal(office.receive(purchase, line, pieces * each)), wanted)

        receive(2)
        bridge = Bridge("line1", name)
        if running:
            bridge.until("1 von")
            receive(3)
            test.expect("goes on by itself", bridge.wait(), 0)
        else:
            test.expect("stops after 2", (bridge.wait(), lines.good("line1", name)), (1, 2))
            time.sleep(6)
            test.expect("still 2", (lines.good("line1", name), office.assembly(order)["completed"]["value"]), (2, "2"))
            receive(3)
            test.expect("the rest", Bridge("line1", name).wait(), 0)
        receive(1, (422, "inventory-over-receipt"))
        once(test, office, order, 5)
        books.before[late["sku"]] += 5 * each  # what was delivered
        agree &= books.compare(own([order])) and test.agree
    return agree


def changed():
    """The customer wants fewer, then more pieces, while the line runs."""
    agree = True
    for wanted, after in ((5, 2), (8, 2)):
        office, lines, orders, books = start([6])
        [order], test, name = orders, Check(), number(orders[0])
        path = f"/manufacturing/assembly-orders/{order['id']}/quantity"
        if wanted > 6:
            for part in order["components"]:
                office.add(part["sku"], (wanted - 6) * Decimal(part["per_unit"]["value"]))
            books.before = {sku: office.stock(sku) for sku in books.before}
        bridge = Bridge("line1", name)
        bridge.until(f"{after} von")
        test.expect(f"customer order changed from 6 to {wanted}", TakeBack.refusal(office.change(order, wanted)), (200, None))
        test.expect("bridge", bridge.wait(), 1)
        test.expect("says why", any(f"von 6 auf {wanted} Stück geändert" in text for text in bridge.said), True)
        time.sleep(3)
        log("stands:", lines.last("line1")[2:], "NABS:", office.assembly(order)["completed"]["value"])
        answer = TakeBack.refusal(office.ask("PUT", path, {"quantity": ea(wanted)}))
        if wanted < 6:
            test.expect(f"assembly order lowered to {wanted}", answer, (200, None))
        else:
            log(f"assembly order raised to {wanted}:", answer)
            test.expect("not raised", answer[0], 409)
            orders.append(office.build(order["sales_order_id"], order["line_id"], wanted - 6))
            log(f"second assembly order {number(orders[1])} for {wanted - 6}")
        for index, one in enumerate(orders):
            if index:
                lines.control("/restart?line=1")
            test.expect(f"{number(one)} finished", Bridge("line1", number(one)).wait(), 0)
            once(test, office, one, min(wanted, 6) if not index else wanted - 6)
        agree &= books.compare({number(one): ["line1"] for one in orders}) and test.agree
    return agree


def first_count():
    """A part that was never in stock is counted while two orders wait for it, then a third order comes."""
    agree = True
    for versioned in (False, True):
        office, lines, test, unique = Office(), Lines(), Check(), uuid.uuid4().hex[:6].upper()
        machine, part, other = (f"VF-{kind}{unique}" for kind in "MPQ")
        article(office, machine, [{"sku": sku, "name": "New part", "quantity": "1", "unit": "EA"} for sku in (part, other)])
        today = datetime.date.today()

        def count(pieces, version=None):
            return TakeBack.refusal(office.ask("POST", "/inventory/stock-corrections", {
                "command_id": str(uuid.uuid4()), "sku": part, "reason": "Virtual factory test", "counted": ea(pieces)}
                | ({"version_id": version} if version else {})))

        def waiting(days, pieces=2):
            return office.order(machine, pieces, price="50", delivery=today + datetime.timedelta(days=days), count=False)

        late, soon = waiting(40), waiting(20)
        log(f"{part}: count of 3 {'with' if versioned else 'without'} version_id, 2 orders for 2 wait")
        versions = {component["sku"]: component["accepts"]["version_id"] for component in late["components"]}
        for what, foreign in (("unknown version", str(uuid.uuid4())), ("version of another part", versions[other])):
            test.expect(what, count(3, foreign), (409, "inventory-unknown-version"))
        test.expect("nothing counted", (office.stock(part), part_of(office, soon, part), part_of(office, late, part)), (0, 0, 0))
        test.expect("count", count(3, versions[part] if versioned else None), (201, None))
        test.expect("earliest delivery first", (part_of(office, soon, part), part_of(office, late, part)), (2, 1))
        third = waiting(10, 1)
        test.expect("the third overtakes nobody", [part_of(office, order, part) for order in (soon, late, third)], [2, 1, 0])
        office.add(other, 5)
        lines.control("/restart?line=1")
        test.expect("the line makes the first order", Bridge("line1", number(soon)).wait(), 0)
        test.expect("a piece of the second", TakeBack(office, late).report()[1], (201, None))
        test.expect("one more without a part", TakeBack(office, late).report()[1], (409, "inventory_refused"))
        test.expect("line, stock", (lines.good("line1", number(soon)), office.stock(part)), (2, 0))
        agree &= test.agree
        Office.leave()
    return agree


CASES = {case.__name__: case for case in (
    parallel, speed, shared, lowered, taken_back, interrupted, measured, partly_shipped, built_in, gone,
    bottleneck, serials, away, restarted, scarce, delivered, changed, first_count)}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(__doc__ + "\n" + "\n".join(f"    {name:10}{case.__doc__}" for name, case in CASES.items()))
    try:
        agree = CASES[sys.argv[1]]()
    finally:
        Office.leave()
    sys.exit(0 if agree else 1)
