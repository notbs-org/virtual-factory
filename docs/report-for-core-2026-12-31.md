# For the Core: what the workshop needs next

31 December 2026, tested on 2026.12.31.1, compared with `main` of core at c069b313. Written for whoever builds it. The full list with every
request and answer is in [workshop-requirements.md](workshop-requirements.md); this is the order in which we would do it, and why.

**In one sentence:** NABS knows how long people work, but not how long machines run. One new report from the shop floor closes eight gaps at once.

| | What | Who | Priority |
|---|---|---|---|
| 1 | [Machine reports](#1-machine-reports), beside personal working time | Core, then UI | **P1** |
| 2 | [Own time mistakes in "Bitte prüfen"](#2-own-time-mistakes-in-bitte-prüfen) | Core | **On `main`** (#1133), not in a release yet |
| 3 | [The order board for the role *Werkstatt*](#3-the-order-board-for-the-role-werkstatt) | UI | **Solved in 2026.12.31.1** |
| 4 | [Rework asked for on the shop floor](#4-smaller-points), queue, trial with one machine less | Core | P2 |

**Solved in 2026.12.31.1:** an entry that the foreman corrected keeps its history when its owner sets it to 0 (tested). The workshop gets Germany's day
after midnight (in the release, but it can only be tested between 0 and 1 o'clock).

## 1. Machine reports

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

**Built on `main` as proposed (#1133).** On 2026.12.31.1 it is still as described here; we test it on the next release.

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
