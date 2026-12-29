# Test report, 29 December 2026: workload, bottleneck and breakdown

NABS 2026.12.28.14, demo company, synthetic data only. Case `bottleneck` in [`tests`](../tests/README.md).
Nothing in NABS was changed. **What NABS lacks is in [For the Core](#for-the-core).**

## The plant

```
line1 Vormontage, 4x ──VF-GUARD──┬─> line2 Endmontage Nord, 2x, 8 h a day
                                 └─> line3 Endmontage Süd,  1x, 3 h a day
```

Three customer orders for 4, 6 and 3 machines. Each machine needs a guard that line1 builds beforehand, so there
are six assembly orders. Each has a work step on a machine group in NABS.

**Who does what:** NABS shows how full each group is and stores where a step is done. It proposes and moves
nothing. The proposals come from a small foreman program in the test (`tests/shop.py`), which uses only the
published API. A person agrees to each one; here the test plays that person. The line that makes an order
follows from the group stored in NABS.

## What happened

| | Workload in NABS | Proposal, agreed |
|---|---|---|
| Three orders planned on Nord | Nord 50 of 40 h, **125 %** | Move the 10 h order to Süd |
| | Nord 100 %, Süd 67 % | |
| **Nord breaks down** after 2 of 6 pieces | Nord 0 h until the delivery date; the order moves to the week after and is late | Move the order to Süd with the 16 h that are left |
| | Süd 26 of 15 h | Work 6 instead of 3 h a day in that week |
| | Süd 26 of 30 h, **87 %** | |

The final assembly started while guards were still being made, first for the 3 machines that had one.

| Order | Made on | NABS |
|---|---|---|
| Guards, 4 + 6 + 3 | line1: 13 | 13, completed |
| 4 machines | line2: 4 | 4, completed |
| 6 machines | **line2: 2, line3: 4** | 6, completed |
| 3 machines | line3: 3 | 3, completed |

Stock: 13 machines more, 104 screws less, no guard left over. Lines, orders and stock agree.

The hours in the plan and the speed of the simulated lines are not related. Shifts were not tested; NABS leaves
shift models out on purpose.

## For the Core

Everything found in the tests so far that is still open in 2026.12.28.14, most important first.
What has changed since: [report on 2026.12.29.1 and .2](test-report-2026-12-29-faults.md).

### 1. Bug: the first count of a part does not reach the orders waiting for it

**Fixed in 2026.12.29.2**, [tested](test-report-2026-12-29-faults.md#first-count-of-a-part-nabs-202612292-first_count).

An assembly order waits for a part that has never been in stock. The part is counted for the first time:

1. Release a bill of materials with a new part, order 2 machines. The part is `outstanding` 2.
2. `POST /v1/inventory/stock-corrections` with `counted` 2 and no `version_id`: 201.
3. **Stock 2, `available` 2, `reserved` 0, `outstanding` 2.** Finishing a piece is 409 `inventory_refused`, "Not enough
   components reserved", with the parts on the shelf.

- With the part's `version_id`, the first count is 409 without a reason.
- **A later order overtakes:** a second order for 1 machine reserved one of the two pieces, the first order still none.
- After that, a count with `version_id` gives all orders their parts. Counting before ordering works, too.

Likely cause: with no balance yet, `stock_correction.rs` books the count without an article version, and the
waiting lines only take v1.0. `Pool::adopt` gives such stock v1.0 only at the next movement with a version.

**Done when** a first count, with or without `version_id`, reserves for the waiting orders by delivery date, as
`previewStockCorrection` describes it.

### 2. A work step does not know its assembly order

**Solved in 2026.12.29.9:** 20 h for 100 pieces are 10 h after 50 and none after 100, and taking a piece back opens them again
(the last from the contract, not tested). A step can name its assembly order.

Steps belong to the customer order. Observed with 8 h planned for 4 pieces: after 2 pieces still 8 h, after all 4,
with the assembly order `completed`, still 8 h and not done. So the workload stays too high until somebody
reports "Done" as well. The test had to write the assembly order's number into the title of the step.

**Done when** a step can name an assembly order, its open hours follow the finished pieces, and completing the order
marks it done (and taking a piece back opens it again).

### 3. NABS does not know which group can stand in for another

That Süd can do the work of Nord is only in the test. Without it neither NABS nor the assistant can say where a step could go.

**Done when** a machine group can list the groups that can do its work, and the workload returns them.

### 4. No answer to "what if?"

To see what moving a step, or longer hours, would do to all orders, it has to be saved first, for everybody to see.

**Done when** the workload can be read for changed steps and hours without saving them, showing which orders would
then be late. This is also what "Can we do this?" on a quotation needs (goal 7).

### 5. NABS shows the bottleneck but proposes nothing

With 2 to 4 in place, the page and the assistant could offer what the foreman program did: move this step, work
longer in this week, or name the order that will be late. A person confirms. The simple rule that was enough
here: the first week over 100 %, the smallest step that solves it and is not begun, else longer hours, else the date.

### 6. A breakdown can only be entered as other hours for whole days

The test entered 0 h from today to the delivery date with a reason, by replacing all machine groups with
`PUT /v1/manufacturing/machine-groups`. That needs the right for the settings, which somebody on the shop floor should
not have, and it closes the whole group even if only one of its machines stands.

**Done when** a person with the right for the workload can report "stands until", for a number of machines, and end it early.

### 7. From the tests of taking a piece back

- A wrong serial number, or one already taken back, gets the reason `serial_numbers_needed`. Fixed in core with
  `serial_number_unknown`, not released yet.
- A numbered piece that was taken back keeps its product file, so an order that is no longer wanted cannot be lowered
  below it (409 `pieces_finished`) or closed. See the [report](test-report-2026-12-29.md#what-we-found).
