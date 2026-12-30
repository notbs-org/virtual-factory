# Test report, 29 December 2026: faults, scarce and late parts, changed orders

NABS **2026.12.29.1**, demo company, invented data only, two simulated lines. `bridge.py` unchanged since
`67fdb56`. The cases are in [`tests`](../tests/README.md). Nothing in NABS was changed.

## Result

| | |
|---|---|
| **Errors in NABS** | None new. The first count of a part that orders wait for is fixed in [2026.12.29.2](#first-count-of-a-part-nabs-202612292-first_count). One answer differs from what was expected, see [1](#1-serial-numbers-serials). |
| **Errors in the bridge** | None. |
| **Wishes** | [Three](#wishes), none urgent. |

In every case with a line, the line, the assembly order, the stock and its movements agree at the end, and every piece is in NABS exactly once.

## 1. Serial numbers: `serials`

4 pieces with serial numbers, 3 in one report and the 4th in its own. After each refusal the order, the finished
article, its parts and their reservation were compared: nothing moved.

| Done | Expected | Happened | |
|---|---|---|---|
| Number that does not exist | `serial_number_unknown` | 422 `serial_number_unknown` | ok |
| Number of another report | `serial_number_unknown` | 422 `serial_number_unknown` | ok |
| 2 pieces, one number right, one wrong | `serial_number_unknown` | 422 `serial_number_unknown` | ok |
| Number taken back already, 2 pieces left in the report | `serial_number_unknown` | 422 `serial_number_unknown` | ok |
| **Number taken back already, no piece left in the report** | `serial_number_unknown` | **409 `inventory_refused`**, "Only 0 pieces of this completion are left to take back", `pieces_left` 0 | differs |
| 1 of 3 pieces, no number | `serial_numbers_needed` | 422 `serial_numbers_needed` | ok |
| 2 pieces, 1 number | `serial_numbers_needed` | 422 `serial_numbers_needed` | ok |
| 1 piece, 2 numbers; the same number twice | `serial_numbers_needed` | 422 `serial_numbers_needed` | ok |

**The one that differs** is the usual case for a line, which reports each piece on its own. The answer is true and
nothing moves, but it has no `reason`, and a program sees another code than for the same mistake in a larger report.
`take_back.rs` checks the quantity before the numbers. To decide in NABS: check the numbers first, or leave it and say so in the contract.

## 2. NABS is gone in the middle of an order: `away`

10 pieces. A gate between bridge and NABS takes NABS away from this bridge.

| Done | Expected | Happened |
|---|---|---|
| No answer for 12 s | Line pauses, goes on by itself | Line held at 2, NABS 2, goes on |
| 503 to a finished piece for 9 s; NABS never got it | The piece is reported later | Line held at 5, NABS 4; booked afterwards, 201 |
| NABS books a piece, its answer is lost for 9 s | The same report again, booked once | Line held at 7, NABS 7; 201, then 200 |

At the end 10 pieces on the line, 10 in NABS, each once.

The same with the real services: `inventory`, `manufacturing` and the proxy stopped for 6 s each during an order
of 8. The line paused each time and went on by itself; 8 made, 8 booked, each once.

## 3. The bridge is killed in the middle of an order: `restarted`

10 pieces, killed 4 times (`SIGKILL`) and started again.

| Killed | Line / NABS then | Happened |
|---|---|---|
| after 2, started again at once | 2 / 2 | goes on with the 3rd |
| after 4, started again after 12 s | 4, held / 4 | goes on with the 5th |
| with a piece NABS did not get | 7, held / 6 | reports the 7th, goes on |
| with a piece NABS booked, answer lost | 9, held / 9 | does not count it again, goes on |

Expected and happened: 10 made, 10 booked, each once.

## 4. Two lines need the same scarce part: `scarce`

Two orders for 4 pieces, 2 bolts each. 10 bolts are there, enough for 5 of the 8 pieces.

| Done | Expected | Happened |
|---|---|---|
| Both assembly orders created at the same moment, 5 times | 10 bolts reserved, not more | always 8 + 2, either way round |
| All 8 pieces reported at the same moment, 4 times | 5 booked, 3 refused | 5 × 201, 3 × 409 `inventory_refused`; 0 bolts left |
| Both orders on two lines | 4 + 1 pieces | 4 + 1; one bridge ends with 0, the other names the 6 missing bolts and ends with 1 |
| 6 more bolts, second order started again | the other 3 | finished, 4 + 4, 0 bolts left |

Stock, free and reserved bolts were read more than 300 times meanwhile and never fell below 0.

## 5. A bought part comes later, in two deliveries: `delivered`

5 pieces; one of the parts is bought through a purchase order and is not there.

| Done | Expected | Happened |
|---|---|---|
| Line started without the part | makes nothing | 0 pieces; the bridge names the part and ends with 1 |
| Goods receipt for 2 pieces | 201, line makes 2 | 201; 2 made, then the bridge ends with 1 and names what is missing |
| Goods receipt for the other 3 | 201, line makes 3 | 201; after a new start 3 made |
| The same, second delivery while the line still works on the first 2 | goes on by itself | goes on to 5 without a new start |
| More than ordered | refused | 422 `inventory-over-receipt`, nothing moved |

## 6. The customer changes the quantity while the line runs: `changed`, `lowered`

| Done | Expected | Happened |
|---|---|---|
| Customer order 6 → 5 after 2 pieces | 200, line stops | 200; line held at 2, the bridge says "von 6 auf 5 Stück geändert" and ends with 1 |
| Assembly order lowered to 5, bridge started again | 5 pieces | 200; 5 made, 5 booked |
| Customer order 6 → 8 after 2 pieces | 200, line stops | 200; line held at 2, ends with 1 |
| Assembly order raised to 8 | refused, it can only be lowered | 409 `more_pieces` |
| Second assembly order for the 2 more | 6 + 2 pieces | 201; 6 + 2 made and booked |
| Only the assembly order lowered, 10 → 5 (`lowered`) | line stops at 5 | 200; 5 made, 5 booked, the next order runs |

## First count of a part, NABS 2026.12.29.2: `first_count`

A part that was never in stock is counted while two orders for 2 pieces each wait for it. The order with the
later delivery date was created first. 2026.12.29.2 fixes the error; on 2026.12.29.1 the same case fails.

| 3 pieces counted | Expected | 2026.12.29.1 | **2026.12.29.2** |
|---|---|---|---|
| without `version_id` | 201; earlier delivery 2, later 1 | 201; 0 and 0 | 201; **2 and 1** |
| with the `version_id` the orders wait for | the same | 409; 0 and 0 | 201; **2 and 1** |
| A third order afterwards, due first of all | gets none | without `version_id` it got 1 | gets none |
| Assembly | starts | not possible | The line makes the 2 pieces of the first order, 1 of the second is reported: 201. One more is 409 `inventory_refused`. Stock 0. |
| with an unknown `version_id`, or that of another part | 409 | not tested | 409, nothing counted |
| with the part's own `version_id` when no order waits | 409 | not tested | 409, nothing counted; without `version_id` 201, and the next order gets its parts |

## All cases on NABS 2026.12.29.5

All 18 cases of [`tests`](../tests/README.md) ran on 2026.12.29.5 with the same bridge: everything as expected, lines, NABS and
stock agree. Fixed since the results above:

| | Before | **2026.12.29.5** |
|---|---|---|
| Number taken back already, no piece left in the report | 409 `inventory_refused` | 422 `serial_number_unknown`, also if more pieces are asked for |
| Count with a `version_id` that is unknown or of another part | 409 without a code | 409 `inventory-unknown-version` |

What the workload page looks like with these lines: [report](test-report-2026-12-29-workload-page.md).

## All cases on NABS 2026.12.29.9

All 18 cases again, because Manufacturing, Inventory and Sales changed: everything as expected. 2026.12.29.10 has the same services.
Run once more on **2026.12.30.1** and **2026.12.30.2**: all 18 as expected.

## Wishes

- **Bridge:** without parts it ends, and somebody has to start it again after every delivery. It could wait and go on once parts are reserved.
- **Bridge:** when the customer wants more, it says that the office has to clarify the quantity, but not how: a second assembly order for the rest.
- **NABS:** the 409 of a count with a `version_id` no order waits for has neither a code nor a detail, also in 2026.12.29.2. **Fixed in 2026.12.29.5.**

The planning points from the [bottleneck report](test-report-2026-12-29-bottleneck.md#for-the-core) are not repeated here, and nothing of them was built into the bridge.
