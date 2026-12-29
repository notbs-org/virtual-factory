"""Tests with real lines against a real installation; see README.md.

    python3 tests/run.py CASE
"""

import datetime
import json
import os
import re
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path

from factory import Books, Bridge, Lines, Office, ea, log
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


class TakeBack:
    """One assembly order whose pieces are reported by hand and taken back."""

    def __init__(self, office, order):
        self.office, self.order, self.agree = office, order, True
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
            return status, problem.get("reason") or problem.get("code")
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

    def expect(self, what, seen, wanted):
        same = seen == wanted
        self.agree &= same
        log("ok  " if same else "NOT ", what + ":", seen, "" if same else f"expected {wanted}")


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
        "expected_revision": before["revision"], "gap_days": before["gap_days"], "groups": others + [parts, north, south]})
    today = datetime.date.today()
    friday = today + datetime.timedelta(days=18 - today.weekday())  # of the week after next, a whole week to plan
    skus = ("VF-STATION", "VF-GUARD", "VF-SCREW")
    orders = []
    # Before the orders: a first count does not reach orders that wait already.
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
        "expected_revision": now["revision"], "gap_days": now["gap_days"], "groups": others})
    log("AGREE" if agree else "DIFFERENT")
    return agree


CASES = {case.__name__: case for case in (
    parallel, speed, shared, lowered, taken_back, interrupted, measured, partly_shipped, built_in, gone,
    bottleneck)}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(__doc__ + "\n" + "\n".join(f"    {name:10}{case.__doc__}" for name, case in CASES.items()))
    try:
        agree = CASES[sys.argv[1]]()
    finally:
        Office.leave()
    sys.exit(0 if agree else 1)
