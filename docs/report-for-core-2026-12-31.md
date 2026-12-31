# For the Core: what the workshop still needs

31 December 2026, tested on 2026.12.31.3 (core `cc2faf5`, ui `b94b48b`) and again on 2026.12.31.5 (core `389248e`, ui `3f6be78`): points 1, 2, 3 and 5 are still open, and nothing changed in the browser for 4. Written for whoever builds it. Every request with its answer is in
[workshop-requirements.md](workshop-requirements.md); this is the order in which we would do it, and why.

**In one sentence:** machines report their setup and run time since 2026.12.31.3, and it works; what is left is one small error, and the standstill by the minute.

| | What | Who | Priority |
|---|---|---|---|
| 1 | [A beginning that arrives late opens a finished report again](#1-a-beginning-that-arrives-late) | Core | **P1, small** |
| 2 | [Standstills by the minute, for one machine, with a reason](#2-standstills-by-the-minute) | Core, then UI | **P1** |
| 3 | [Queue, rework, trial with a broken machine](#3-smaller-points) | Core | P2 |
| 4 | [Machine reports in the browser](#4-in-the-browser): a chart of the day, corrections | UI | P2 |
| 5 | Utilization, availability and OEE per group | Core | P3, after 2 |

Solved since the last report: machine reports (#1137, ui #957), own time mistakes in "Bitte prüfen" (2026.12.31.2), the order board for the role *Werkstatt*
(2026.12.31.1). Machine reports are missing in the release notes of 2026.12.31.3. The plan of the day after midnight can only be tested between 0 and 1 o'clock.

## What we found in 2026.12.31.3

| Asked for | Result |
|---|---|
| One access, 900 minutes each for three machines on one day | **Yes**, three times 200, no working time of people |
| Sent again | **Yes**, no sum changes |
| Setup 20, run 130 in two parts | **Yes**, 20 and 130; the first report begins the step, and it is not done |
| Overlap on one machine | **Yes**, 409 `machine_busy`, nothing stored. Of eight at the same moment one is taken |
| Standstill of 73 minutes | **Not yet**: `kind: standstill` gets 422, the standstill of a group takes days |
| 40 good, 2 scrap | **Yes**, at the step; the stock does not move |
| A company without named machines | **Yes**, groups without names look as before |
| The workshop with one access instead of 36 | **Yes**, three weeks, 256 orders, `shop.check` finds no difference |

Also right: a correction keeps what was said before, and the sums follow; from = to counts nothing; an unknown machine and an unknown step get 404, each with a
code of its own; the future is refused; the role *Werkstatt* may report; a report can be ended after its order was cancelled. In the browser: "5 von 5 in Betrieb" at
the group, each machine with its order and since when, and at the step "Maschine: 0:08 h gerüstet, 2:44 h gelaufen · 109 gut · 1 Ausschuss". The names of
machines stay when a person edits their group.

## 1. A beginning that arrives late

- **Done:** report "runs since 3:00" without `to`; end it with `to` 4:00; send the first one again, as a program does whose answer got lost.
- **Expected:** the report stays finished.
- **Happened:** 200, `to` is gone, the machine "runs" since 3:00, its minutes grow with every hour, and its next report gets 409 `machine_busy`. The history keeps
  the end, but nobody looks there. It happens only while nothing later is reported for this machine; after that, 409 protects it.
- **Proposal:** a report without `to` does not change one that has a `to` if machine, kind, `from` and step are the same: 200 with the finished report. Whoever
  really wants to open it again reports a new one.
- **Done when** the three requests above leave the report finished and the next one of the machine is taken.

Our shop sends the reports of one machine one after the other, so it does not run into this.

## 2. Standstills by the minute

**Today** `PUT …/machine-groups/{group}/standstills/{id}` takes days and a number of machines. A repair of one hour takes a whole day from the group, and which
machine stands is only in the text of the reason. The shop reports it that way until there is something better.

**Proposal:** the same report as for work, without a step:

```
PUT /v1/manufacturing/machine-reports/{id}
{ "machine_id": "…", "kind": "standstill",
  "from": "2026-12-30T10:12:00Z", "to": "2026-12-30T11:25:00Z",    without to while it goes on
  "reason": "Werkzeugbruch" }                                      required
```

- One machine stands or works, never both: the same 409 as today. A run ends when the standstill begins.
- While it goes on, the workload counts with one machine less, as with a standstill of the group today; for a day that is known in advance the form for the group stays.
- **Done when** a standstill from 10:12 to 11:25 takes 73 minutes from the group, not a day, and the machine shows its reason in the browser.

## 3. Smaller points

| | Today | Done when |
|---|---|---|
| Queue in front of a group | The connector rebuilds the rule from its description | `GET …/machine-groups/{group}/queue` gives the steps in the order NABS plans them |
| Rework | Only the office can add steps for missing pieces, by writing all steps anew | The role *Werkstatt* asks for a batch with pieces and reason; the office sees it marked as rework |
| Trial with a broken machine | `workload:try` takes hours, not a standstill | It takes the same `standstills` as the real thing |

## 4. In the browser

- **A chart of the day:** one line per machine with setup, run and gaps shows at one look where time was lost. The chart of the workload shows what is planned per
  week, nothing of what happened. The data is there: `GET /v1/manufacturing/machine-reports?machine_id=`.
- **Corrections** can neither be seen nor made in the browser; the history is only in the API.
- **"Bitte prüfen"** stands below the long table of groups; whoever opens the page does not see their own mistake. A line at the top that leads there is enough.

## What we do not ask for

No second plan, no change to working time of people, no MQTT or OPC UA in NABS, no planning on single machines, and nothing for this simulation alone: a company
with real machines needs the same.
