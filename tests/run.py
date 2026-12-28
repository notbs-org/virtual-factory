"""Tests with real lines against a real installation; see README.md.

    python3 tests/run.py CASE
"""

import sys
import time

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


CASES = {case.__name__: case for case in (parallel, speed, shared, lowered)}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(__doc__ + "\n" + "\n".join(f"    {name:10}{case.__doc__}" for name, case in CASES.items()))
    try:
        agree = CASES[sys.argv[1]]()
    finally:
        Office.leave()
    sys.exit(0 if agree else 1)
