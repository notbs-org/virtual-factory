"""Tests with real lines against a real installation; see README.md.

    python3 tests/run.py CASE
"""

import json
import os
import sys
import time
import uuid

from factory import Books, Bridge, Lines, Office, ea, log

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
    _, lines, orders, books = start([6])
    lines.control("/restart?line=2")
    bridges = [Bridge(line, number(orders[0])) for line in ("line1", "line2")]
    for bridge in bridges:
        log(bridge.line, "bridge ended with", bridge.wait())
    time.sleep(6)
    return books.compare({number(orders[0]): ["line1", "line2"]})


def lowered():
    """The office lowers the assembly order from 10 to 5 while the line runs. Then the next order comes."""
    office, lines, orders, books = start([10])
    bridge = Bridge("line1", number(orders[0]))
    bridge.until("3 von")
    office.call("PUT", f"/manufacturing/assembly-orders/{orders[0]['id']}/quantity", {"quantity": ea(5)})
    log("office lowers the assembly order to 5")
    assert bridge.wait() == 0
    time.sleep(8)
    agree = books.compare(own(orders))
    log("line1:", lines.last("line1")[1:])
    following = office.order(ARTICLE, 2)
    log("next order on the same line, not cleared:", number(following))
    return agree and Bridge("line1", number(following)).wait() == 0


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


def rebuilt():
    """A piece the line made is taken back while it runs. The line has to make it again."""
    office, lines, orders, books = start([5])
    test = TakeBack(office, orders[0])
    bridge = Bridge("line1", number(orders[0]))
    bridge.until("3 von")
    log("taken back:", test.take(office.assembly(orders[0])["completions"][-1]["command_id"]))
    code = bridge.wait()
    for _ in range(2):  # as its messages ask for: clear the line and start again
        if code == 0:
            break
        lines.control("/restart?line=1")
        bridge = Bridge("line1", number(orders[0]))
        code = bridge.wait()
    time.sleep(6)
    made, booked = lines.good("line1", number(orders[0])), test.state()["completed"]
    log(f"line {made}, NABS {booked} of 5, one piece taken back")
    return code == 0 and booked == 5 and made == 6


CASES = {case.__name__: case for case in (parallel, speed, shared, lowered, taken_back, rebuilt)}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(__doc__ + "\n" + "\n".join(f"    {name:10}{case.__doc__}" for name, case in CASES.items()))
    try:
        agree = CASES[sys.argv[1]]()
    finally:
        Office.leave()
    sys.exit(0 if agree else 1)
