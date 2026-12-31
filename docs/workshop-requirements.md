# What the workshop needs from NABS

Asked of 2026.12.31.1 with `python3 -m shop.gaps`, which sends one request per point and prints the answer; run it again on
each release. Every point is a request the [simulated workshop](../shop/README.md) wanted to make and could not. The names of
fields and paths are proposals. Nothing here is built in the connector instead, except where "today" says so.

**What to build first, and when it is done: [report for the Core](report-for-core-2026-12-31.md).**

## Core

### P1

| | Request | Answer today | Expected | What the shop does today |
|---|---|---|---|---|
| 1 | Time on a work step: `POST /workspace/working-time` with `subject {kind: sales_order, id, step}` | **201 since 2026.12.30.12** ([#1125](https://github.com/notbs-org/core/pull/1125)) | Done | Uses it |
| 2 | The same with `kind: setup` or `run` | 422 | 201, both sums apart | In the note |
| 3 | One machine: `units: [{id, name}]` in a machine group | 422 | Units with a stable ID; `machines` is their number | IDs of its own in the journal |
| 4 | Machine time beside personal time: 900 minutes on a second machine, same person, same day | 422 "More than a day" | Both are fine: machines are not people | **36 API accesses, one per machine** |
| 5 | A step is interrupted and goes on: `PUT …/steps/{step}/interrupted` | 404 | 200; the workload knows that the machine is free | Journal only |
| 6 | Good pieces and scrap of a step: `PUT …/steps/{step}/done {done, good, scrap}` | 422 | 200; the next step counts with the good ones | Scrap as a stock correction of the raw part with a reason |
| 7 | A standstill from 10:12 to 11:25 | 422 "A day must be a date" | 200, 73 minutes missing | Whole days. A repair of one hour cannot give its end when it begins (422 "The day it runs again is after today") |
| 8 | Which machine began the step, which one stands: `machine_id` | 422 | 200 | Name of the machine in the reason of the standstill; nothing for the step |

**Points 2 to 8 are one thing.** We recommend one report from the shop floor instead of seven extensions:

```
PUT /v1/manufacturing/machine-reports/{id}        idempotent by id; needs manufacturing.workload.report
{ "machine_id": "…",                              one unit of a machine group
  "kind": "setup" | "run" | "standstill",
  "from": "2026-12-30T10:12:00Z",
  "to":   "2026-12-30T11:25:00Z",                 absent while it goes on
  "step": {"order_id": "…", "step_id": "…"},      absent for a standstill without work
  "good": 40, "scrap": 2,                         only with run
  "reason": "Werkzeugbruch" }                     standstill or interruption
```

Setup and run time per step, interruption (the report ends, the step is not done), quantities, standstills by the minute and
later utilization all follow from it. Two rules matter: a machine does one thing at a time (409 for an overlap), and nothing of it
touches anybody's working time. Personal working time stays what it is. A step begins with its first report, so nobody reports
twice. Without machines in `units`, nothing changes for a company.

**Machine time and personal time.** In three simulated weeks machines and benches were busy for 5,430 hours. If one person looks
after three running machines, and setup and benches need a person all the time, that is 2,550 hours of people. Booked as personal
working time, more than half of it never happened, and every evaluation of working time in that company is wrong. One access can
book 24 hours a day, so 36 machines need 36 accesses, and a company can have 50.

### P2

| | Request | Answer today | Expected |
|---|---|---|---|
| 9 | Target and actual per step and order | Planned and booked hours per step since 2026.12.30.12; no setup and run, no pieces | `planned_minutes`, `setup_minutes_real`, `run_minutes_real`, `good`, `scrap`; the rest follows from the machine report |
| 10 | The real queue: `GET /manufacturing/machine-groups/{group}/queue` | 404; the workload computes the order but shows only `waits_at` per job | Steps in the order NABS plans them, with expected begin and machine. The shop had to rebuild the rule from its description |
| 11 | Rework: `POST …/steps/{step}/rework {pieces, reason}` with the role *Werkstatt* | 404 | Steps for the missing pieces, marked as rework. Today the office rewrites all steps (`manufacturing.workload.write`) and adds some with `by_hand` |
| 12 | Doubt: the last step is done before all others; a day of work on ten minutes of measuring | **Solved in 2026.12.30.13**: `GET /workspace/order-checks`, the list "Bitte prüfen" ([tested](test-report-2026-12-30-troubles.md#checked-again-on-2026123013)) | Done |
| 13 | Time left before the delivery date | **Solved in 2026.12.30.13**: `spare_days`, shown as "noch 2 Tage Luft" | Done |
| 14 | A trial with one machine less: `workload:try {standstills: [...]}` | 422 | Same shape as a standstill. Today the hours of the group are lowered in proportion, which is not the same with one long job per machine |

### P3

| | Request | Answer today | Expected |
|---|---|---|---|
| 15 | Utilization, availability and OEE: `GET /manufacturing/machine-groups/{group}/performance?from&through` | 404 | From machine reports; quality from good and scrap. Not before 2 to 8, or the numbers are guesses |

### Steps to reproduce

`python3 -m shop.gaps` creates an order for 100 shafts, sends the requests of the table and cancels the order. For a single point,
take the request it prints. The order needs a released bill of materials `WS-SHAFT` and the machine groups; `python3 -m shop`
creates both on its first start.

## UI

These come from the round on [the role *Werkstatt*](test-report-2026-12-29-workshop.md) and from working beside the simulation.

1. "Maschine steht" for the role *Werkstatt*: **solved in 2026.12.30.13.**
2. **P1, with 3 and 5:** a page per machine for a tablet beside it: what is on it, what comes next, *Begin*, *Interrupt*, *Done* with
   good pieces and scrap, *Machine stands*. One hand, large buttons.
3. **P2, with 9:** the order shows planned and booked hours per step since 2026.12.30.12; still missing are setup and run apart, and pieces.
   Both are written as hours and minutes since 2026.12.30.14.
4. **P2:** the days to spare are shown; the list of orders cannot be sorted by them yet, so it shows what is due, not what is urgent.
5. **P2:** a link that opens an order on the plan with its steps in view; the hall links to the assembly order today.
6. **P2:** "Bitte prüfen" shows a person of the role *Werkstatt* nothing about time, not even about their own entries. **Built on `main` of core (#1133).**

## Already there and used

`manufacturing.workload.report` and the role *Werkstatt* (steps, standstills, pieces, own time), `workload:try` for all five questions
of the visitors, exceptions of machine groups for a second shift, piece and setup minutes of a step, `by_hand` steps, `start` of a
step, the reorder proposal with minimum stock and supplier, completions, receipts and shipments with client-chosen command IDs. All of
these behaved as described, including repeated requests after lost answers.
