# For the Core: what the workshop still needs

31 December 2026 to 2 January 2027, tested on 2026.12.31.7 to 2027.01.02.1 (core `1409a53`, ui `ff084be`). Written for whoever builds it. Every request with its answer is in
[workshop-requirements.md](workshop-requirements.md); this is the order in which we would do it, and why.

**In one sentence:** machines report their setup and run time since 2026.12.31.3, their standstills since 2026.12.31.7, their standstills are counted within the shifts since 2026.12.31.10, and all of it works.

| | What | Who | Priority |
|---|---|---|---|
| – | [Shifts](#1-shifts-solved-in-2026123110) | **Solved** in 2026.12.31.10, the two small things left over in 2027.01.01.1 | |
| 1 | [Expected end of a standstill, queue, rework, trial with a broken machine](#2-smaller-points) | Core | P2 |
| 2 | [Machine reports in the browser](#3-in-the-browser): a chart of the day, corrections | UI | P2 |
| – | ["What would help"](#4-what-would-help-solved-in-202701011) finds the best way | **Solved** in 2027.01.01.1 | |
| 3 | [Holidays](#5-holidays-solved-in-202701012): days that are over cannot be read | Core | P3 |
| 4 | Utilization, availability and OEE per group | Core | P3 |

Solved since the last report: holidays for the whole company (2027.01.01.2, core #1162, ui #983), shifts that overlap, shifts that stay, the best suggestion (2027.01.01.1, core #1155 and #1154, ui #977), shifts (2026.12.31.10, core #1153, ui #976), standstills of single machines by the minute with a reason (2026.12.31.7, core #1148, ui #969), numbers in the free purchase draft (#1149), a beginning that arrives late no longer opens a finished report again (2026.12.31.6, core #1145), machine reports (#1137, ui #957), own time mistakes in "Bitte prüfen" (2026.12.31.2), the order board for the role *Werkstatt*
(2026.12.31.1). Machine reports are missing in the release notes of 2026.12.31.3. The plan of the day after midnight is right for the role *Werkstatt* too (tested at 0:05 on 2026.12.31.9).

## What we found in 2026.12.31.3

| Asked for | Result |
|---|---|
| One access, 900 minutes each for three machines on one day | **Yes**, three times 200, no working time of people |
| Sent again | **Yes**, no sum changes |
| Setup 20, run 130 in two parts | **Yes**, 20 and 130; the first report begins the step, and it is not done |
| Overlap on one machine | **Yes**, 409 `machine_busy`, nothing stored. Of eight at the same moment one is taken |
| Standstill of 73 minutes | **Yes since 2026.12.31.7**, 1.22 hours |
| 40 good, 2 scrap | **Yes**, at the step; the stock does not move |
| A company without named machines | **Yes**, groups without names look as before |
| The workshop with one access instead of 36 | **Yes**, three weeks, 256 orders, `shop.check` finds no difference |

Also right: a beginning that arrives after the end changes nothing, even eight times at once or after a correction (2026.12.31.6); a correction keeps what was said before, and the sums follow; from = to counts nothing; an unknown machine and an unknown step get 404, each with a
code of its own; the future is refused; the role *Werkstatt* may report; a report can be ended after its order was cancelled. In the browser: "5 von 5 in Betrieb" at
the group, each machine with its order and since when, and at the step "Maschine: 0:08 h gerüstet, 2:44 h gelaufen · 109 gut · 1 Ausschuss". The names of
machines stay when a person edits their group.

## 1. Shifts: solved in 2026.12.31.10

A company names its shifts once, a machine group says on which days it works in which. Thank you, this is what we proposed on the same day, and it is easy to use:

![Shifts of a machine group](images/shifts-of-a-group.png)

We tested it between midnight and 6 o'clock, so the night cases are real:

| | Expected | NABS |
|---|---|---|
| Early 6 to 14 with a break of 30 minutes, late 14 to 21 | 14.5 hours | 14.5 |
| A machine stands from midnight to 0:14, the group works early and late | nothing | 0 |
| It stands from yesterday 10:12 into the early shift of today, 13 minutes of it | 0.22 hours of today | 0.22 |
| It still stands, since yesterday 10:12 | the 14.5 hours of today | 14.5 |
| It stands from midnight to 0:14 in the night shift | nothing of today, it is the shift of yesterday | 0 |
| A step begins at 0:05 in a night shift | on 31 December | 31 December; in a group without shifts 1 January |
| Today only the early shift, as an exception | 7.5 hours | 7.5 |
| A group without shifts | as before | as before |
| Unknown shift, more than 24 hours, break longer than the shift, 24:00, same name, a shift in use taken away | refused | 422 with a clear reason |
| "Durchspielen" with a Saturday in the early shift | 7.5 hours more | 7.5 more |
| Our workshop gets early, late and night shifts while it runs, and goes on for ten days | no difference | 352 orders, no difference |

**Solved in 2027.01.01.1**

- Time that two shifts share counts once: 6:00 to 14:00 and 8:00 to 16:00 are 10 hours, 22:00 to 6:00 and 5:00 to 13:00 are 15. A standstill from 6:30 to 8:30 in two shifts that share 7 to 8 o'clock takes 2 hours.
- Shifts stay when a program saves machine groups without them, `[]` deletes them, and a shift in use cannot be deleted. A program that leaves out the shifts *of a group* still turns them into plain hours; the hours stay right.

## 2. Smaller points

| | Today | Done when |
|---|---|---|
| Queue in front of a group | The connector rebuilds the rule from its description | `GET …/machine-groups/{group}/queue` gives the steps in the order NABS plans them |
| Rework | Only the office can add steps for missing pieces, by writing all steps anew | The role *Werkstatt* asks for a batch with pieces and reason; the office sees it marked as rework |
| Expected end of a standstill | The group has `until`, a machine report has not: a repair until Friday is missing only in the hours of today | A machine report with `kind: standstill` takes `until`, a day; the plan counts the machine as missing until then |
| Trial with a broken machine | `workload:try` takes hours, not a standstill | It takes the same `standstills` as the real thing |

## 3. In the browser

- **A chart of the day:** one line per machine with setup, run and gaps shows at one look where time was lost. The chart of the workload shows what is planned per
  week, nothing of what happened. The data is there: `GET /v1/manufacturing/machine-reports?machine_id=`.
- **Machines that stand first.** Next to the group stands "1 von 5 in Betrieb · 2 im Stillstand"; which machine, since when and why opens with a click. In a group of five
  the reason of the last one is below the edge of the list. Put those that stand at the top.
- **A standstill of one machine** can only be reported and ended by a program. The button "Maschine steht" is still for the group and for whole days.
- **Corrections** can neither be seen nor made in the browser; the history is only in the API.
- **"Bitte prüfen"** stands below the long table of groups; whoever opens the page does not see their own mistake. A line at the top that leads there is enough.

## 4. "What would help": solved in 2027.01.01.1

The workload suggests Saturdays or a second shift where that makes fewer orders late. In 2026.12.31.9 it looked at the first three machine groups only and missed the best way. Now, with 349 orders
and 48 of them late, its three suggestions are the three best of all we tried at every machine group for twelve weeks:

| | Fewer late orders | Suggested |
|---|---|---|
| Second shift at Entgraten, 3 weeks | 11 | first |
| Second shift at Schweißen, 2 weeks | 6 | second |
| Saturdays at Schweißen, 2 weeks | 5 | third |
| Second shift at Rundschleifen or Bohrwerk | 4 | no, there are better ones |

Each brings exactly what it promises when tried out, and with one week less it brings fewer. The page takes 0.1 seconds, before it was 0.08.

A small thing, seen on 2027.01.02.1 (P3): **a suggestion can promise less than it brings.** With company holidays from 4 to 8 January, Saturdays at Sägen "save 7 orders" with one Saturday; tried out, they are 8. `find()` in `relief.rs` counts
for all Saturdays (7), then keeps the fewest weeks that do at least as much (one, with 8), and leaves the number as it was. Setting `fewer_late` anew for the weeks that are kept would do.

## 5. Holidays: solved in 2027.01.01.2

Country, region and company holidays are set once; machine groups, shifts, working days and delivery dates follow, other hours for that day alone open it, and a program that leaves them out changes nothing. The weekly hours of 16
machine groups in 2,304 weeks, with random holidays of six countries and random other hours, are what the shop works out. Two small things, one of them solved:

- **Solved in 2027.01.01.5 (core `3621454`): "What would help" suggests no day the company is closed.** With DE-BW, with a closed Saturday and with company holidays of a week no suggestion is for closed days alone, and each one
  helps in a trial as much as it says. A week with one holiday in it is still suggested as a whole, and its holiday stays closed.
- **Public holidays that are over cannot be read.** `holiday-calendars` begins with today. A program that compares the past or was off for a while does not learn that yesterday was one. Ten days back would do; our shop keeps what it read before.

## What we do not ask for

No second plan, no plan of people, no change to working time of people, no MQTT or OPC UA in NABS, no planning on single machines, and nothing for this simulation alone: a company
with real machines needs the same.
