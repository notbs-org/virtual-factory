# For the Core: what the workshop needs next

31 December 2026, tested on 2026.12.31.3. Written for whoever builds it. The full list with every
request and answer is in [workshop-requirements.md](workshop-requirements.md); this is the order in which we would do it, and why.

**In one sentence:** machines report their setup and run time since 2026.12.31.3, and it works; what is left is the standstill by the minute.

| | What | Who | Priority |
|---|---|---|---|
| 1 | [Machine reports](#1-machine-reports), beside personal working time | Core, then UI | **Solved in 2026.12.31.3**, except standstills |
| 1b | [What is left of it](#what-is-left): a late beginning, standstills by the minute | Core | **P1** |
| 2 | [Own time mistakes in "Bitte prüfen"](#2-own-time-mistakes-in-bitte-prüfen) | Core | **Solved in 2026.12.31.2** |
| 3 | [The order board for the role *Werkstatt*](#3-the-order-board-for-the-role-werkstatt) | UI | **Solved in 2026.12.31.1** |
| 4 | [Rework asked for on the shop floor](#4-smaller-points), queue, trial with one machine less | Core | P2 |

**Solved in 2026.12.31.1:** an entry that the foreman corrected keeps its history when its owner sets it to 0 (tested). The workshop gets Germany's day
after midnight (in the release, but it can only be tested between 0 and 1 o'clock).

## 1. Machine reports

### What we found in 2026.12.31.3

It is not in the release notes, but in the release: core #1137, ui #957.

| Done when | Result |
|---|---|
| 1. One access, 900 minutes each for three machines on one day | **Yes**, three times 200, no working time of people |
| 2. Sent again | **Yes**, no sum changes |
| 3. Setup 20, run 130 in two parts | **Yes**, 20 and 130; the first report begins the step, and it is not done |
| 4. Overlap on one machine | **Yes**, 409 `machine_busy`, nothing stored. Of eight at the same moment one is taken |
| 5. Standstill of 73 minutes | **Not yet**, as announced: `kind: standstill` gets 422, the standstill of a group still takes days |
| 6. 40 good, 2 scrap | **Yes**, at the step; the stock does not move |
| 7. A company without named machines | **Yes**, groups without names look as before |
| 8. The workshop with one access instead of 36 | **Yes**, three weeks, 256 orders, `shop.check` finds no difference |

Also right: a correction keeps what was said before, and the sums follow; from = to counts nothing; an unknown machine and an unknown step get 404 with a code
of their own; the future is refused; the role *Werkstatt* may report; a report can be ended after its order was cancelled. In the browser: "5 von 5 in Betrieb" at the
group, each machine with its order and since when, and at the step "Maschine: 0:08 h gerüstet, 2:44 h gelaufen · 109 gut · 1 Ausschuss".

### What is left

**A beginning that arrives late opens a finished report again. P1, small.**

- **Done:** report "runs since 3:00" without `to`; end it with `to` 4:00; send the first one again, as a program does whose answer got lost.
- **Expected:** the report stays finished.
- **Happened:** 200, `to` is gone, the machine "runs" since 3:00, its minutes grow with every hour, and its next report gets 409 `machine_busy`. The history keeps
  the end, but nobody looks there. It happens only while nothing later is reported for this machine; after that, 409 protects it.
- **Proposal:** a report without `to` does not change one that has a `to` if machine, kind, `from` and step are the same: 200 with the finished report. Whoever really wants
  to open it again reports a new one.
- **Done when** the three requests above leave the report finished and the next one of the machine is taken.

Our shop sends the reports of one machine one after the other, so it does not run into this.

**Standstills by the minute. P1.** As proposed below, point 5.

**P2:** corrections cannot be seen or made in the browser; the history is only in the API. And a machine shows only what it does now. A chart of the day, a line per machine with
setup, run and gaps, would show at one look where time was lost; the data is there with `GET /machine-reports?machine_id=`.

### The problem

A foreman wants to know: *Did this order take as long on the milling machine as we calculated? Which machine stood, and for how long?*

NABS can only be told with `POST /workspace/working-time`. That is the time of a person, and a person has 24 hours a day. So:

- **36 machines need 36 API accesses.** With one access the second machine that runs 900 minutes on the same day gets 422 "More than a day".
- **Working time becomes wrong.** In three simulated weeks the machines and benches were busy for 5,430 hours. If one person looks after three running
  machines, people worked about 2,550. The other 2,880 hours stand in NABS as working time of people who do not exist.
- **It costs reports.** Today we filled the day of one machine access up to 1,430 minutes: all later times of this machine were refused with 422, and
  19 other reports of the same orders had to wait behind them.
- Setup and run, good pieces and scrap per step, an interruption, and a standstill of 73 minutes have no place at all.

### The proposal

**First, machines get a name.** A machine group has `units: [{id, name}]`; `machines` stays as their number. A group without `units` works as today.

**Second, one report.** Owner: manufacturing. Right: `manufacturing.workload.report`, which the role *Werkstatt* has.

```
PUT /v1/manufacturing/machine-reports/{id}
{ "machine_id": "…",
  "kind": "setup" | "run" | "standstill",
  "from": "2026-12-30T10:12:00Z",
  "to":   "2026-12-30T11:25:00Z",              absent while it goes on
  "step": {"order_id": "…", "step_id": "…"},   required for setup and run
  "good": "40", "scrap": "2",                  run only, exact numbers in the unit of the order
  "reason": "Werkzeugbruch" }                  required for a standstill
```

| Rule | Why |
|---|---|
| The same `id` with the same content again: 200, nothing is counted twice | Answers get lost: in our last run on purpose 559, beside 16,463 that arrived |
| The same `id` with a `to` ends a running report | The end is not known when a machine starts |
| Two reports of one machine overlap: 409 | A machine does one thing at a time |
| **Nothing of it touches anybody's working time, and there is no limit per person** | That is the point of it |
| The first report of a step begins it; `done` stays a decision of its own | Nobody reports twice, and people decide |
| A report ends and the step is not done: the step is interrupted | Needs no request of its own |
| `good` and `scrap` belong to the step; finished pieces of the order stay a completion as today | The stock must not move twice |
| A step that was removed meanwhile: 404 with a code of its own | The connector can then keep the time instead of trying again |
| A wrong report is corrected with the same `id` and keeps its history, like working time | The same rule in both places |

**What NABS shows from it.** Per step in the workload and in the order file: planned, setup and run in minutes, good and scrap, beside the hours of people
and never added to them. Per machine: what it does now and since when. A standstill lowers the hours of its group by its real length.

### Done when

1. One API access reports 900 minutes each for three machines on the same day: three times 200, and `GET /workspace/working-time` stays empty.
2. The three reports sent again change no sum.
3. A step with 20 minutes setup and 130 minutes run in two parts shows 20 and 130, and it is not done until somebody says so.
4. A run that overlaps another one of the same machine gets 409, and nothing is stored.
5. A standstill from 10:12 to 11:25 takes 73 minutes from the group, not a day.
6. 40 good and 2 scrapped pieces show at the step, and the stock is unchanged until the completion.
7. A company without `units` sees no difference.
8. The workshop runs three weeks with **one** access instead of 36, and `python3 -m shop.check` finds no difference. We do that part.

### Not needed for it

Utilization and OEE, MQTT or OPC UA in NABS, a machine calendar, planning on single machines. The planning by group is right as it is.

### In steps

Units first, then setup and run, then standstills, then the numbers in the order file. Each step can be released alone; we test each.

## 2. Own time mistakes in "Bitte prüfen"

**Solved in 2026.12.31.2** (#1133): the person sees too much time and the same time twice of their own, a colleague with the same role sees neither. Before that:

- **Done:** as a person of the role *Werkstatt*, book 1,300 minutes on a step planned with far less, then open "Bitte prüfen".
- **Expected:** "Mehr Zeit als geplant" for one's own entry.
- **Happened:** nothing about time. The API answers `times: false`, the page does not say so. The office sees the mistake.
- **Where:** `checks` in `services/registry/src/workspace/order_checks.rs` reads times only with the right to see everybody's.
- **Proposal:** without that right, compare the person's own entries. Only what is certain from them: too much time on a step, and the same time twice. Not "too
  little", because colleagues may have booked the rest. Leave colleagues out completely.
- **Done when** the person who made the mistake sees it, and a colleague with the same role does not.

## 3. The order board for the role *Werkstatt*

**Solved in 2026.12.31.1:** "Ob Liefertermine halten, ist hier nicht geprüft: Dir fehlt das Recht, Bestellungen zu sehen." The counters are gone.

The office sees 32 orders at risk, the workshop "0 gefährdet, 0 blockiert, 300 ohne geprüften Termin". Zero looks like good news. **Done when** the board
says "Termine sind mit deinen Rechten nicht geprüft" or leaves the counters out. (UI)

## 4. Smaller points

| | Today | Done when |
|---|---|---|
| Rework | Only the office can add steps for missing pieces, by writing all steps anew | The role *Werkstatt* asks for a batch with pieces and reason; the office sees it marked as rework |
| Queue in front of a group | The connector rebuilds the rule from its description | `GET …/machine-groups/{group}/queue` gives the steps in the order NABS plans them |
| Trial with one machine less | `workload:try` takes hours, not a standstill | It takes the same `standstills` as the real thing |

## What we do not ask for

No second plan, no change to working time of people, and nothing for this simulation alone: a company with real machines needs the same.
