"""Tests with real lines against a real installation; see README.md.

    python3 tests/run.py CASE
"""

import re
import sys
import time
from pathlib import Path

from factory import Books, Bridge, Lines, Office, ea, log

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


CASES = {case.__name__: case for case in (parallel, speed, shared, lowered)}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(__doc__ + "\n" + "\n".join(f"    {name:10}{case.__doc__}" for name, case in CASES.items()))
    try:
        agree = CASES[sys.argv[1]]()
    finally:
        Office.leave()
    sys.exit(0 if agree else 1)
