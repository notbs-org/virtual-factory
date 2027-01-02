# Test report, 29 December 2026: a job shop with 29 machines

NABS 2026.12.29.8, throwaway installation, synthetic data only. Nothing in NABS was changed. The scenario is
[`tests/workshop.py`](../tests/workshop.py). **What NABS should do about it is in [For the Core](#for-the-core).**

## In short

- NABS takes the whole shop: 330 orders with 1,317 work steps and 1,568 time reports went in without an error, and
  the workload answers in 0.05 s.
- **In a full shop its dates are not reliable.** 43 orders will be late; NABS names 27 of them, and 22 others that will not be.
- Most false alarms have one cause: **NABS does not know that a step has begun.** With that fact, 22 become 6.
- Setup and run times can be reported only as a person's working time with a note. Nobody can compare them with the plan.

## The shop

![The shop as a 3D hall, with signal lights, operators and waiting pallets](images/hall.jpg)

The shop as a [3D hall](../tests/README.md#the-workshop-in-3d) ([video of one day](hall.mp4)). 29 machines and 7 benches in 16 groups. Hours are what one machine can be used for per day.

| Group | Machines | h/day | | Group | Machines | h/day |
|---|---|---|---|---|---|---|
| Sawing | 2 | 8 | | Surface grinding | 1 | 8 |
| CNC turning | 5 | 15 | | Wire EDM | 2 | 22 |
| Turning, bar feeder | 2 | 20 | | Sink EDM | 1 | 8 |
| Turn-mill | 2 | 15 | | Laser cutting | 1 | 15 |
| Milling, 3 axes | 5 | 15 | | Bending | 1 | 8 |
| Milling, 5 axes | 4 | 20 | | Welding (bench) | 2 | 8 |
| Boring mill | 1 | 8 | | Deburring (bench) | 3 | 8 |
| Cylindrical grinding | 2 | 8 | | Measuring (bench) | 2 | 8 |

13 parts, from a threaded bush (500 to 5,000 pieces, 1.2 min each) to a machine frame (1 to 4 pieces, 8 h of welding
each). Hardening, anodising and powder coating are done outside and take 5 to 7 working days. The shop has worked for
three weeks; one of the five milling machines is broken for a week.

An operation takes its **setup time once, plus the time per piece times the quantity**. The simulated times
scatter around the plan. A free machine takes the order that is due first.

### Where the times come from

| | Used here | Found |
|---|---|---|
| Setup | 5 to 150 min | [Modern Machine Shop](https://mmsonline.com/articles/see-how-you-stack-up): median of 68 to 90 min in its 2014 survey. [American Machinist](https://www.americanmachinist.com/beyond-cutting-zone/how-fast-fast-enough) (2007): the best cut it from 2.8 to 1.3 h |
| Order time | setup + quantity × time per piece | REFA; [example](https://www.symestic.com/de-de/tools/arbeitsplan-online) with 45 min setup and 6.5 min per flange, used for `WS-FLANGE` |
| Setup share | 10 % in total, up to 26 % per group | [20 to 40 %](https://the-streamline-group.pages.dev/services/setup-time-reduction-machining/) according to one consultant. Ours is lower because of the large batches |
| Outside work | 5 to 7 working days | [Protolabs](https://www.protolabs.com/de-de/services/zusatzdienstleistungen/eloxieren/): about 6 days for anodising, one supplier |

**The rest is our assumption:** times per piece, batch sizes, orders per week, and the setup of grinding, EDM and
the boring mill, for which we found no figures. Real routings from a shop would be better. Much of what we found is
old, from the USA or from vendors.

## What happened

| | Normal | Full (`run 1.75`) |
|---|---|---|
| Orders, operations | 186, 741 | 330, 1,317 |
| Finished and reported | 106 | 130 |
| Setup and run, reported | 357 h and 3,349 h | 489 h and 4,393 h |
| Open orders that will be late in the shop | 1 | **43** |
| … of these, NABS says late | 0 | **27** |
| In time in the shop, NABS says late | **9** | **22** |
| Weeks over 100 % | none | 10 in 9 groups |

![Workload of the full shop](images/workshop-workload.png)

(Taken after the open hours of begun steps had been corrected, see below.)

All 16 orders that NABS missed go through a group over 100 %. So do 149 orders that will be in time: the warning on
the group is right, but does not say whom it hits.

"Late in the shop" is what the simulation says, not a real shop. It works on public holidays, as NABS does.

### Why NABS is wrong

**Begun steps start again every day.** A die went to hardening on 21 December for 7 working days. On 29 December NABS plans
the 7 days from today, and the order is "late". A past `start` is accepted but changes nothing. We then
wrote the days and hours that were really left into the 69 begun steps: false alarms fell from **22 to 6**, and the
27 hits stayed.

**Each order is planned as if it were alone.** The late ones waited 9 days at the saws, 4 at the press brake.
The roadmap wants to plan only the bottleneck in sequence. We calculated outside NABS, with planned times and five
different sets of orders, how many of the 229 late orders each way would find:

| Planned one after the other | Found | False alarms |
|---|---|---|
| nothing | 25 (11 %) | 0 |
| the group with the most open hours | 78 (34 %) | 0 |
| the five with the most open hours | 136 (59 %) | 2 |
| the three where orders really waited longest (known only afterwards) | 139 (61 %) | 1 |
| **all groups** | **199 (87 %)** | 4 |

The bottleneck moves: sawing was the worst queue in all five sets, but never among the five fullest groups. This
calculation knows that the shop takes the earliest delivery first; a real shop is less orderly, so 87 % is a best case.

### Single questions

| Question | Result |
|---|---|
| Two people report steps of an order at once | both 200, both kept |
| The same time report twice | booked once |
| 97 of 100 pieces are good | "Rest nicht mehr bauen" closes the assembly order. **Its steps stay open and keep counting** |
| All 100 pieces finished, no step reported | **the order still has all its hours** |
| The customer changes 100 pieces to 200, or to 40 | **the hours stay as they were**, without a hint |
| The second step is done before the first | accepted without a hint |
| Hours `2.50`, price `48.00` | **refused**: 422 "Invalid request body", and 400 without any reason. `2.5` and `48` work |
| More than 24 hours a day for one access | 422 with a clear text. So each machine needs its own API access |
| Who may report a step as done | only who may also rewrite the steps of all orders (`manufacturing.workload.write`) |
| 1 January | **82 orders have work planned on it.** Holidays must be entered by hand, for each of the 16 groups |

## For the Core

Most important first. The first three solve most of it.

1. **"Begun" for a work step.** Next to "done", with the day; for outside work it is "sent away". NABS then counts the
   days from there, and for a machine only the hours that are left.
   *Done when* the die above is no longer late, and the case `run 1.75` has fewer than 10 false alarms.
2. **Pieces per step, and hours that follow.** A step has setup hours and hours per piece instead of one sum. A change of
   quantity changes the hours. A report "60 of 100 good, 2 scrap" leaves the hours for the rest. Finishing or closing the assembly
   order closes its steps (this needs [the link from step to assembly order](test-report-2026-12-29-bottleneck.md#2-a-work-step-does-not-know-its-assembly-order)).
   *Done when* 100 → 200 pieces doubles the run time but not the setup, and a finished order has no open hours.
3. **Dates that know the queue.** Plan all groups one after the other, earliest delivery first, only to say **when an
   order will be ready**. It need not be an optimiser or a plan to the minute. This argues against "only the
   bottleneck" in the roadmap, see the table above. *Done when* `run 1.75` names more than 35 of the 43.
4. **Time on a work step.** Working time names a step and whether it was setup or run. The order then shows planned
   and real hours for both. Today it shows only "2:43 h gearbeitet" in total; "Rüsten" is free text in a note.
   *Done when* the next quotation for the same part can show what it really took.
5. **The steps of a part come back with its next order.** Here the test wrote 1,317 steps, by hand it would be
   the same for every repeat order. The roadmap says "no routings to maintain", and that can stay: propose the steps of the last order for
   this article, scaled to the new quantity, and let a person confirm.
6. **A right only for reporting.** Somebody at a machine may report begun, pieces and done, but not change the plan.
7. **Holidays once per company**, not per group.
8. **Say what is wrong with a number.** Accept `2.50` and `48.00`, or name the field and the reason.

Not needed for a shop like this, as far as the test shows: shift models (hours per day were enough), an optimiser, or a plan per machine.

## Checked again on 2026.12.29.9

The full shop on a fresh installation, and the single questions. 2026.12.29.10 has the same services.

| | .8 | **.9** |
|---|---|---|
| Late orders that NABS names | 27 of 43 | 27 of 43 |
| False alarms | 22 | 22; still 6 once begun steps are corrected |
| Late orders with "too late" **or the new "Woche zu voll"** | – | **41 of 43**, but also on 108 of the 157 orders that will be in time |
| 50 of 100 pieces finished | all hours open | **half the hours open** |
| All pieces finished, no step reported | all hours open | **none open** |
| 97 of 100, rest not built | all hours open | the hours of 3 pieces, as long as the customer order says 100 |
| Quantity changed from 100 to 200, or to 40 | hours stay | hours stay |
| Hours `2.50` | refused | refused |
| 1 January | work planned | work planned (80 orders) |

So the last sentence of point 2 is done, and "Woche zu voll" now warns honestly that a date is only the earliest. **Points 1 and 3
are the ones that count now**: "begun" removes 16 of the 22 false alarms, and the queue would say which of the many marked orders are really hit.

## Checked again on 2026.12.30.1

Manufacturing did not change. The full shop gives the same numbers: 27 of 43 late orders named, 22 false alarms, 6 once begun steps are
corrected. The single questions have the same answers. New is what the board "Auftragsdurchlauf" makes of the shop:

- **"0 gefährdet", while the workload names 37 orders as "Wird zu spät".** The board only looks at the day the components are there
  plus the assembly time (`stage.rs`), not at the work steps. Two pages of the same company contradict each other.
  *Done when* an order that is late in the workload is "gefährdet" on the board.
- **210 orders stand under "Beschaffung" although nothing has to be bought**: they are being made. There is no stage for production.
  *Done when* an order whose parts are all there and whose assembly is open stands under "Fertigung".
- **"Teile bereit 1/2" on an order for 30 hoods with none finished.** The finished article and its raw part count as two parts. The new count
  in pieces shows only for orders without open components, such as "300/300". *Done when* it says "0/30".
- **Only the newest 300 orders are on the board.** It says so, but the oldest are the most urgent. *Better:* the open orders by delivery date.

## Checked again on 2026.12.30.2

Only the order board and some forms changed. The full shop again gives 27 of 43 late orders, 22 false alarms and 6 with begun steps corrected; the single
questions have the same answers.

| Order board | 2026.12.30.1 | 2026.12.30.2 |
|---|---|---|
| Which 300 orders | the newest | **solved:** the open ones, by delivery date, and it says so |
| 30 hoods, none finished | "1/2" | **solved:** "0/30" |
| At risk, while the workload names 37 as too late | 0 | **open:** 2 |
| Orders in production | under "Beschaffung" (210) | **open:** under "Beschaffung" (168 of the 300 shown) |

## Checked again on 2026.12.30.3

**Points 1 and 2 are mostly solved.** A step can be reported as begun or sent away, with one click and for an earlier day, too. It can have setup
minutes and minutes per piece. `workshop.py` now uses both: 1,317 steps with their times, and every begun step with its day.

| Full shop | 2026.12.30.2 | 2026.12.30.3 |
|---|---|---|
| False alarms | 22 | **6** (goal: fewer than 10) |
| Late orders that NABS names | 27 of 43 | 27 of 43 |
| "Too late" or "Woche zu voll" on orders that will be in time | 108 of 157 | 92 of 157 |

| Question | Result |
|---|---|
| The die sent away nine days ago, the step before it not reported | **solved:** its days count from then, the order is no longer late |
| 60 min setup and 12 min per piece, 100 pieces become 200, or 40 | **solved:** 21 h become 41 h, or 9 h |
| Begun taken back, reported twice, tomorrow, 30 February, plan changed afterwards | right: 200, 200, 422, 422, and "begun" stays |
| Hours `2.50` | **solved:** accepted |
| Hours left on 24 begun machine steps | 9 h too few of 99 h in total, single steps up to 8 h too few or 7 h too many |
| Begun for two days, 20 of 40 pieces finished, so 4 h left | **1 h left**: NABS believes the calendar, not the pieces |
| 97 of 100, rest not built | still the hours of 3 pieces |
| Who may report "begun" | only who may also rewrite the steps of all orders |
| 1 January | work planned, 73 orders |

### For the Core, in this order now

1. **Dates that know the queue** ([point 3](#for-the-core)). It is the biggest gap left: all 16 late orders that NABS misses go through a group over 100 %.
2. **"At risk" and "production" on the order board.** Unchanged: 2 at risk, while the workload names 33 orders as too late; 168 orders in production under "Beschaffung".
3. **The order board takes 4 to 5 seconds** with 330 orders. Until then the page looks empty, because the gray placeholders can hardly be seen. The tasks and
   the number of notifications wait just as long on this page. `stage.rs` asks Procurement once for each order, eight at a time. *Done when* it asks once for all
   and the page is there within a second. We did not measure this before, so it need not be new.
4. **Pieces before calendar.** If finished pieces are known, the hours left come from them; the calendar only counts without them.
5. **Time on a work step** and **a right only for reporting** (points 4 and 6). "Begun" makes the second more urgent: the person at the machine knows it first.
6. Small: the button "Fertig" of a finished step is called "zurücknehmen" for screen readers. Someone who says "Fertig" to voice control does not reach it
   (axe: `label-content-name-mismatch`). Otherwise axe finds nothing on the work steps, at 1440 and 390 px.

The 18 cases with the lines also ran. 17 were right at once. In `parallel` line 1 paused once, with all numbers right; run again at the same speed it
did not. The container was busy, so we take it for a matter of time and not a fault of NABS.

## Checked again on 2026.12.30.4

**Production and late work are on the order board now.** The full shop gives the same numbers as on .3 (27 of 43 late orders, 6 false alarms).

![The board of 2026.12.30.4, only the orders at risk: a column for production, each card with its reason](images/order-flow-board.png)

| Order board | 2026.12.30.3 | 2026.12.30.4 |
|---|---|---|
| Orders in production | under "Beschaffung" | **solved:** 164 under "Fertigung", 4 left under "Beschaffung" |
| Orders all built and not shipped | – | 132 under "Lieferung" |
| At risk, while the workload names 33 as too late | 2 | **solved:** 29. All 27 late ones on the board are at risk, 2 more wait for goods |
| Late orders that are not on the board | – | **6 of 33:** they are due after 20 January, the board ends with its 300th order |

The order file shows the same: "Fertigung · gefährdet", the two dates and what to do. The new heads of quotation, order, invoice and assembly order have
no axe findings at 1440 and 390 px.

### For the Core, what is left

1. **Dates that know the queue**: 16 of 43 late orders are still missed.
2. **Nothing late may fall off the board.** The 132 orders that only wait for shipping take the places of late ones. *Done when* orders at risk or blocked are always
   among the 300, or the board says "6 more at risk".
3. **Time on a work step**, and **a right only for reporting**.
4. Three points from .3 are on `main` of core and ui, but not in this release, so they are not tested: finished pieces before the calendar, fewer questions to Procurement, and the name of
   the button "Fertig". On .4 the page still takes about 5 seconds, although the board
   alone answers in 1.8: tasks and the number of notifications are asked for at the same moment and take as long. The number gives up after 5 seconds, and the footer
   says "Benachrichtigungen nicht verfügbar".
5. Small: in a wide window the assistant button says "oder fragen" but is called "Assistent fragen" for screen readers (axe: `label-content-name-mismatch`).

All 18 cases with the lines ran without a deviation.

## Checked again on 2026.12.30.5

The three points that were on `main`. The full shop again gives 27 of 43 late orders and 6 false alarms, and all 18 cases with the lines ran without a deviation.

| | 2026.12.30.4 | 2026.12.30.5 |
|---|---|---|
| Begun for two days, 20 of 40 pieces finished, so 4 h left | 1 h left | **solved:** 4 h left |
| The button "Fertig" of a finished step | another name for screen readers | **solved:** axe finds nothing on the work steps |
| Order board, answer in the browser | 5.2 to 5.4 s, with some more orders | **better, not solved:** 3.5 to 3.7 s. Asked alone, same orders: 1.3 s, before 1.7 s |

**Run a second time on a new installation, with the same results.** We also measured until the board can be seen: **3.6 to 5.6 s**, on .3 and .4 it was 4.8 and 5.0 s (one
measurement each). So a person hardly notices the faster answer. Of about 4.3 s, 0.4 s go by before the page asks, 3.4 s until the answer is there and 0.5 s for drawing 300 cards.

The page still asks for the board, the tasks and the number of notifications at the same moment, and each takes as long as the others. *Done when* the three
share one answer, or the page shows the board first. Points 1, 2, 3 and 5 of [the list for .4](#for-the-core-what-is-left) are open and unchanged: this release does not touch them.

## Checked again on 2026.12.30.6

**The order board is fast enough, and nothing late is missing from it.** The full shop again gives 27 of 43 late orders and 6 false alarms.

| Order board with 330 orders | 2026.12.30.5 | 2026.12.30.6 |
|---|---|---|
| Until it can be seen, five times | 3.6 to 4.4 s | **solved:** 2.0 to 2.3 s |
| Late orders that are not on the board | 6 of 33 | **solved:** none, all 33 are there and at risk |
| Pieces booked while the board is being read, board asked again at once (8 times) | – | always the new number |
| The assistant button: "oder fragen" is read as "Assistent fragen" | open | **still open:** the text is only hidden from screen readers. Someone who says "oder fragen" to voice control does not reach it. *Done when* the name begins with the visible words |

All 18 cases with the lines ran without a deviation.

### For the Core, what is left

1. **Dates that know the queue**: 16 of 43 late orders are still missed. This is the only big point left for the dates.
2. **Time on a work step**, and **a right only for reporting**.
3. ["Stands since" for one machine, a question before finishing pieces while steps are open, and a list "Bitte prüfen"](test-report-2026-12-30-troubles.md#for-the-core).
4. Small: the name of the assistant button.

Not tested: the mail with a customer's own order number, and the process bar of a finished order.

## Checked again on 2026.12.30.7

This release changes nothing in Manufacturing, Inventory or Sales, so the 18 cases with the lines were not repeated. The full shop gives the same numbers:
27 of 43 late orders, 6 false alarms.

| Question | Result |
|---|---|
| Order board with 330 orders, until it can be seen, five times | 2.1 to 2.3 s, as on .6 |
| Are all late orders there? | yes, all 33 that the workload names, each at risk and in the column "Fertigung" |
| An order shipped, invoiced and paid | **right:** every step of the process bar is done, nothing is "in progress" any more |

### Recommendations for the Core, in this order

1. **Dates that know the queue.** The board now shows every late order that NABS knows. It does not know 16 of the 43. Plan all groups one after the other,
   earliest delivery first ([why all groups](#why-nabs-is-wrong)). *Done when* `run 1.75` names more than 35 of the 43.
2. **Time on a work step**, with setup or run. *Done when* an order shows planned and real hours for each step.
3. **A right only for reporting** begun, pieces and done. *Done when* the person at the machine can report without being able to change the plan.
4. **"Stands since" for one machine, and a question before finishing pieces while steps are open**
   ([breakdowns and wrong reports](test-report-2026-12-30-troubles.md#for-the-core)).
5. **"Fertigung" should stay in the process bar once the pieces are built.** New: as long as an order is being made, its file shows the stage. After the last piece it is gone, and the
   bar goes from "Beschaffung" to "Lieferung", as if the order had been bought. *Done when* the stage stays, with its tick.
6. Small: a paid and closed order is still called "Im Plan" at the top. "Abgeschlossen" would say it. And the assistant button is still read as "Assistent fragen".

## Checked again on 2026.12.30.8

**The dates know the queue now.** NABS names every late order before it happens. The price is more false alarms, and most of them have one cause.

| The full shop, `run 1.75` | .7 | .8 | .8 without the day between two steps |
|---|---|---|---|
| Late orders that NABS names, of 43 | 27 | **43** | 43 |
| Called late, but in time in the shop | 6 | **23** | **5** |
| Order board with 330 orders, until it can be seen | 2.1 to 2.3 s | **1.3 to 1.5 s** | |

- With [breakdowns](test-report-2026-12-30-troubles.md#checked-again-on-202612308) NABS names 46 of 47, with 14 false alarms (without the day between two steps 45 and 4).
- All 66 orders that the workload calls late are on the board and at risk.
- The 18 cases with the lines ([`tests/run.py`](../tests/run.py)) all pass.
- 57 orders say where they wait, for example "wartet vor Bohrwerk". That is the group where the others cost them most time.

**Where the false alarms come from.** Our shop allows one working day between two steps when it promises a date (`gap_days` 1). NABS also adds this day to every step when it works out
the queue. In the shop a part that is late goes straight to the next machine. 19 of the 23 false alarms are ready one or two days before delivery, and 11 of them are molds with
many steps. We set the day to 0 for a comparison: 18 of the 23 disappear and no late order is lost.

### For the Core, what is left

1. **Two uses for the day between two steps.** Keep it for planning back from the delivery date. For the question "will it be too late?" leave it out, or show a second, weaker mark such as
   "eng" for orders that are late only because of it. *Done when* `run 1.75` names at least 42 of 43 with fewer than 10 false alarms.
2. **Time on a work step**, with setup or run. *Done when* an order shows planned and real hours for each step.
3. **A right only for reporting** begun, pieces, done and now also "Maschine steht". The person who sees the standing machine gets 403 today, because the report needs the right to change the plan.
4. **"Fertigung" should stay in the process bar** once the pieces are built, and a paid order should not be called "Im Plan" (see .7).

## Checked again on 2026.12.30.9: trying out

New is **"Durchspielen"**: move orders to another week, take a quotation along, add hours, compare up to three ways and take one over.

![The page for trying out, with the orders in the weeks of each machine group](images/try-out.png)

- **It is exact.** We moved one order to the front and gave the grinding two shifts. After taking it over, all dates, weeks and waiting groups were the same as in the trial.
  Before that nothing was saved, and after undoing it everything was as before.
- **It is fast:** 0.06 s with 330 orders. It works with the keyboard, too, and axe finds nothing at 1440 and 390 px.
- Wrong input (25 hours, an end before the start, 201 steps) is refused with 422 and a clear text.

**But the count "zu spät" hardly shows what helps.** The same extra hours in the simulated shop, for 30 days:

| Late orders | Now | Grinding in two shifts | Grinding, bending, deburring and sink EDM in two shifts | Sawing in two shifts |
|---|---|---|---|---|
| Shop | 43 | 31 | 22 | 43 |
| NABS | 65 | **65** | 54 | 66 |
| NABS without the day between two steps | 48 | 44 | 31 | 48 |

With the second shift at the grinding, NABS moves 20 orders forward by one to five working days, 56 days together, which is right. They still count as late, because the day between two steps has added about a week before.
A planner who tries the best measure first sees "65 zu spät" twice and gives up.

The run itself: 43 of 43 late orders named, 22 false alarms (.8: 23). The 18 cases with the lines all pass. The board needs 1.9 to 2.4 s until it can be seen, on .8 it was 1.3 to 1.5 s. Nothing in this release touches the board,
so the difference is probably our test machine, and the faster figure of .8 should not be taken as progress either.

### For the Core, in this order now

1. **The day between two steps must not count for "too late"** (point 1 of .8). It now also hides the effect of a second shift. *Done when* a second shift at the grinding lowers the count from about 45 to about 30.
2. **Show days as well as the count** for each way, for example "65 zu spät, zusammen 56 Tage früher". Then a measure that helps is seen even if no order gets in time.
3. **"Was es bedeutet": first what changes.** The table begins with the late orders by delivery date. With 65 of them, the ones that the trial changes stand far down.
4. **More hours for several weeks in one go.** A second shift for a month is five dialogs today, one per week and group.
5. Still open from .8: time on a work step, a right only for reporting, and "Fertigung" in the process bar.

## Checked again on 2026.12.30.10

**The dates of a full shop are reliable now.** The day between two steps no longer makes an order late, as asked for above.

| | .7 | .9 | .10 |
|---|---|---|---|
| Late orders that NABS names, of 43 | 27 | 43 | **43** |
| Called late, but in time in the shop | 6 | 22 | **5** |
| With breakdowns and wrong reports: named, of 47 | – | – (.8: 46) | 45 |
| … called late, but in time in the shop | – | – (.8: 14) | 4 |
| Order board with 330 orders, until it can be seen | 2.1 to 2.3 s | 1.9 to 2.4 s | 1.8 to 2.1 s |

- **Solved: a second shift can be seen in "Durchspielen".** At the grinding the count goes from 48 to 44, in four groups from 48 to 31. In the shop it is 43 to 31 and 43 to 22, so NABS still shows less than
  there is to gain. It gives every step at least one whole day; in the shop two short steps fit into one.
- **Solved: the order file** of a shipped and paid order keeps "Fertigung" with its tick and says "Abgeschlossen" at the top.
- **Solved: the assistant button** has its visible words in its name.
- All 48 orders that the workload calls late are on the board and at risk. A standing machine moves the dates and "Läuft wieder" restores them, as on .8. The 18 cases with the lines all pass.

### For the Core, what is left

1. **Time on a work step**, with setup or run. *Done when* an order shows planned and real hours for each step. This is the biggest gap now: the plan is good, but nobody can see whether its hours are right.
2. **A right only for reporting** begun, pieces, done and "Maschine steht". A worker gets 403 for all that belongs to the workload.
3. **"Durchspielen":** show the days that are won beside the count, list the changed orders first, and allow more hours for several weeks in one go.
4. **How much time an order has to spare**, and the list "Bitte prüfen" for wrong reports ([breakdowns and wrong reports](test-report-2026-12-30-troubles.md#checked-again-on-202612308)).

## Checked again on 2026.12.30.11

**The hall now works with NABS for real, and the role "Workshop" is right in the API. In the browser it lacks the button "Maschine steht".**

[![Left: NABS shows that a turn-mill center stands. Right: its light in the hall is red.](images/hall-live.jpg)](hall-live.mp4)

*[Video](hall-live.mp4) (97 seconds, a working day from 6 to 22 o'clock).* Every light of the simulated hall is read, and each change is reported at once under
the machine's own access: 54 steps begun, 50 done, 19 orders finished, 117 times, one breakdown and its end. No report was refused; the steps and pieces in NABS are those of the shop.
The hall and NABS were recorded in slow steps and put side by side.

| | .10 | .11 |
|---|---|---|
| Late orders that NABS names, of 43 | 43 | 43 |
| Called late, but in time in the shop | 5 | 5 |
| Order board with 330 orders, until it can be seen | 1.8 to 2.1 s | 1.4 to 1.5 s |

The 18 cases with the lines all pass.

### A person with only the role "Workshop"

A real user, invited, with a password of their own, and an API access with the same role:

| | Expected | Happened |
|---|---|---|
| Step begun, done, and each taken back | yes | yes, also in the browser |
| Machine stands, runs again | yes | yes in the API; **no button in the browser** |
| Pieces finished, own working time | yes | yes |
| Change work steps, machine groups or hours | no | 403; no button |
| Take over a trial from "Durchspielen" | no | the button is missing; trying out works |
| Ship, correct stock, buy, new assembly order, take pieces back | no | 403 |
| Calculations, invoices, users, times of others | no | 403 |

- **Bug, UI:** the component for a standstill shows its button only with `manufacturing.workload.write` (`src/machine-standstill.ts`, `mayWrite`), although the API and the page
  around it accept `manufacturing.workload.report`. Admin sees 20 buttons, the workshop user none. *Done when* a user with only this role can report "Maschine steht" and "Läuft wieder".
- The order board always tells this user "Nicht alles konnte gelesen werden: Bestellungen". It is not a fault, they just have no right to purchase orders. *Done when* what a person may not see is left out without a warning.
- They see the value of each order and the area Vertrieb, because the role holds `sales.order.read`. The company should decide whether a machine operator sees prices.
- A company can have at most 50 API accesses. With one for each machine that is close: 36 of them are used here.

### Second shift at the grinding, tried again

| | NABS late | Shop late |
|---|---|---|
| Today | 47 | 43 |
| Grinding 16 instead of 8 hours a day, five weeks | 43; 17 orders earlier, 96 days in all | 31 |

The dialog now does this in one go ("Montag bis Freitag", "Bis KW 4"), and page and API give the same numbers. The days won are shown and changed orders come first. The dialog starts with
"Samstag": who overlooks that adds five Saturdays instead of a shift.

### A big request while the grinding is full

Written as a quotation with a calculation, not yet issued; the shop is the same simulation with the order added.

| Request | Delivery | NABS alone | With "Durchspielen" | Shop |
|---|---|---|---|---|
| 150 shafts | 20 January | too late | in time (19 January), nobody else later | in time (13 January) |
| 600 shafts | 27 January | too late (23 February) | too late (10 February), no other order newly late | too late (4 February) |
| 600 shafts, second shift at the grinding | 27 January | | too late (29 January), 1 late order fewer | in time (26 January), 10 late orders fewer |

NABS gives the right answer to "can we take it, and what would it need?". Two things stand in the way: a quotation that is still written is only counted with `?quotation=`, and the page
"Durchspielen" never sends it, so the answer comes only after the quotation is out. And a person must guess which group to try.

### For the Core and UI, what is left

1. **The button "Maschine steht"** for the role "Workshop" (bug above).
2. **Suggest a measure at the bottleneck.** NABS knows where the late orders wait (`waits_at`) and can try hours out in 0.05 seconds. *Done when* the workload page says, for example,
   "Zweite Schicht beim Rundschleifen: 4 Aufträge weniger zu spät, 96 Tage gewonnen. Durchspielen?" and the button opens the trial filled in. A person decides.
3. **Try out a quotation while it is written**: a link from the calculation to "Durchspielen" with this quotation taken along.
4. **Time on a work step**, with setup or run. The first half is already on the main branch of the Core.
5. **How much time an order has to spare**, and the list "Bitte prüfen" for wrong reports.

## Checked again on 2026.12.30.12

**Time can now be booked on a work step, and the order shows booked beside planned hours.** Point 1 of the list from .10 is done, except for setup and run apart.
In the shop of this report nothing else changed: NABS names 43 of 43 late orders, calls 5 late that are not, and took all 1,568 time reports. The 18 cases with the lines all pass.
The button "Maschine steht" is still missing for the role "Workshop" (read in the code of the UI).

The shop now also runs without an end: [report](workshop.md), [what NABS still lacks for it](workshop-requirements.md).

## Checked again on 2026.12.30.13

- **Solved: "Maschine steht" for the role "Workshop".** The user with only this role has the button at every machine group. The order board no longer warns them that purchase orders could not be read.
- **Solved: how much time an order has to spare**, and the list "Bitte prüfen" ([details](test-report-2026-12-30-troubles.md#checked-again-on-2026123013)).
- The full shop is as before: 43 of 43 late orders named, 5 called late that are not, 1,568 time reports taken.

**New bug: between midnight and 1 o'clock (2 o'clock in summer) the role "Workshop" gets yesterday's plan.** At 0:49 on 31 December `GET /manufacturing/workload` said `today` 2026-12-31 to the
office and 2026-12-30 to an access with the role "Workshop". For 26 of 348 orders the two saw different dates. That is the night shift.
Cause: `services/sales/src/workload.rs` asks for the country in the company profile and takes the UTC day when the person may not read it. This role may not. Inventory and Manufacturing take the German day in that case
(`nabs_company_day::today()`). *Done when* both roles get the same `today` at 0:30.

**On the board the workshop user now sees "0 gefährdet, 300 ohne geprüften Termin"**, the admin "32 gefährdet, 21 blockiert". The warning is gone, but so is the reason why nothing is at risk.
*Done when* the board says that dates are not checked for lack of a right, or leaves the counters out.

## Checked again on 2026.12.30.14

- **Solved: try out a quotation while it is written.** From the workload with `?quotation=`, "Durchspielen" takes the unfinished request along: "Eilanfrage: 150 Welle 42CrMo4" lies in the weeks of its machine groups, before
  the quotation is out.
- **Solved: planned hours are written like booked ones**: "1:31 h gebucht von 1:20 h geplant". The hours of the step beside it are still "0,37 h".
- The full shop is as before: 43 of 43 late orders named, 5 called late that are not. The 18 cases with the lines all pass, on .13 as well (`parallel` failed once on .13 with a short pause of line 1, then passed three times).
- The plan of the day before for the role "Workshop" after midnight is still in the code of the main branch.

### The role "Workshop" once more

| A person with only this role | |
|---|---|
| Begin and finish a step, take both back, report a finished piece, own time | works |
| Change steps or machine groups, ship, correct stock, create assembly and purchase orders, see calculations, invoices and users | refused, 403, and the plan stays as it was |
| Browser: "Maschine steht" with a reason, then "Läuft wieder" | works at all 19 groups without a standstill, tried at one |
| Requests refused while looking around in the browser | none |
| "Bitte prüfen" | shows a skipped step, but nothing about time |

- **Open: the person who made a mistake with time does not hear of it.** A worker books 1,300 minutes on a step planned with far less. The office sees "too much time"; the worker who booked it gets the list without it and `times: false`,
  and the page does not say that times were left out. The time of others is rightly hidden. *Done when* the list compares one's own times for everybody, or says that times are not checked.
- **Still open:** the order board says "0 gefährdet, 0 blockiert, 300 ohne geprüften Termin" to this role.

## Checked again on 2026.12.31.1

| Point | Now |
|---|---|
| The order board tells the role "Workshop" that dates are not checked | **Solved:** "Ob Liefertermine halten, ist hier nicht geprüft: Dir fehlt das Recht, Bestellungen zu sehen.", without "0 gefährdet" |
| Planned hours beside a step | **Solved:** "1:38 h" like the booked ones |
| An entry corrected by the foreman, set to 0 by its owner | **Solved:** it stays with 0 minutes and its whole history; an entry nobody corrected can still be removed |
| Yesterday's plan after midnight | In the release, **not tested yet**: it shows only between 0 and 1 o'clock |
| A worker hears of their own time mistakes | Still open here, built on the main branch of core (#1133) |
| The full shop | As before: 43 of 43 late orders named, 5 called late that are not, 1,568 times booked |
| The role "Workshop" | Everything it may do works, everything it may not is refused, no refused request in the browser |
| The 18 cases with the lines | All pass |
| The permanent workshop | Three weeks caught up: 270 orders, 766 step times, no report refused, no difference between the shop and NABS. 12 of its 14 questions for machines are still open |

## Checked again on 2026.12.31.2

**Solved: whoever makes a mistake with time now hears of it.** Three people looked at "Bitte prüfen":

| Mistake of one worker | The office | The worker | A colleague |
|---|---|---|---|
| 900 minutes on one step | sees it | sees it | nothing |
| The same 30 minutes twice | sees it | sees it | nothing |
| 200 minutes, and a colleague 200 more: together too much | sees it | nothing | nothing |

The last row is right: neither of the two did anything wrong that they could know of.

In the browser, with two people who have only the role "Workshop": one books 1,300 minutes on a step planned with 70. They read "Bitte prüfen (1)" and
"10 Sägen · AO-00000166: Viel Zeit: 21:40 h, geplant 1:10 h". The page of the other has no such list.

As before: the full shop (43 of 43 late orders named, 5 called late that are not), the wrong reports (28 of 38 listed, no false alarm, empty after the
corrections) and the role "Workshop". Manufacturing, stock and sales did not change, so the 18 cases with the lines were not repeated. Still to be tested: the
plan after midnight.

## Checked again on 2026.12.31.3

Tested on a throwaway installation: core `cc2faf5`, ui `b94b48b`. **Machines report themselves now** (core #1137), and the permanent workshop uses it: one access instead of 36, and no
machine books time as a person any more. The eight points we had asked for, one by one, with what is left: [report for the Core](report-for-core-2026-12-31.md#what-we-found-in-202612313).

| Test | Result |
|---|---|
| Three weeks with one access | 256 orders, no difference, no working time of people |
| A journal of the version before, changed over in the middle of a shift, back to the old version, and forward again | 290 orders, 859 steps with old time of people unchanged, no difference; no report lost or booked twice |
| Four weeks while everything goes wrong | 458 orders, 5,716 machine reports, 26 breakdowns, 596 scrapped pieces; killed 52 times, NABS away 36 times. Of 29,463 requests 832 got a 503, 895 were booked but the answer was lost, 695 met a server that was away. No report refused, none lost, none twice, no difference |
| People change the plan in NABS (`shop.changes`) | 10 of 10 |
| Browser at 1440 and 390 px on the running shop: choose a machine, time lapse, all five questions with an access that only reads | Works; no error, no internal address, the whole hall fits on a phone. axe found two flaws in the table of an answer; both are put right |
| The 18 cases with the assembly lines and the bridge | All pass |
| The full shop | As before: 43 of 43 late orders named, 5 called late that are not |
| The role "Workshop" | As before: everything it may do works, everything else is refused |

Still to be tested: the plan after midnight.

## Checked again on 2026.12.31.4

Core `4f02c48`, ui `3f6be78`. This release only changes how a replaced part is recorded on a delivered product. For the workshop nothing is different, better or worse.

| Test | Result |
|---|---|
| Three weeks of the permanent workshop | 178 orders, each machine report compared, no difference |
| People change the plan in NABS (`shop.changes`) | 10 of 10 |
| The 18 cases with the assembly lines and the bridge | All pass |
| The full shop | 43 of 43 late orders named, 5 called late that are not; 1,568 times booked |
| The role "Workshop", and mistakes with time | As before |
| What is missing (`shop.gaps`) | The same 7 of 9 |
| A beginning that arrives late | **Still opens a finished report again**, and the next report of the machine gets 409 |

Not repeated: the change-over of an old journal, the four weeks while everything goes wrong, and the browser test of the hall. Still to be tested: the plan after midnight.

## Checked again on 2026.12.31.5

Core `389248e`, ui `3f6be78`. This release only changes the assistant, and for the workshop everything is as on 2026.12.31.4: three weeks of the permanent workshop
(284 orders) without a difference, `shop.changes` 10 of 10, the full shop (43 of 43 late orders named, 5 called late that are not), the role "Workshop" and
mistakes with time. The same 7 of 9 points are missing, and a beginning that arrives late still opens a finished report again. Manufacturing, stock and sales
did not change, so the 18 cases were not repeated. Still to be tested: the plan after midnight.

## Checked again on 2026.12.31.6

Core `58d7cd7`, ui `3f6be78`.

**Solved: a finished machine report stays finished.** Its beginning was sent once more after the end, eight times at once, after the next report of the machine
and after a correction of the end: always 200 with the finished report, with the same end, pieces and sums. The next report of the machine is taken. A beginning
with another time that would overlap gets 409 `machine_busy`.

**Numbers with zeros at the end are taken** and stored without them: `48.00` is read back as `48`, `2.50` as `2.5`.

| Where | `48.00`, `2.50` | `2,50`, `02.50`, `.50`, `2.5e0`, text | More decimals, negative |
|---|---|---|---|
| Hours and minutes of a work step, hours of a machine group and its exceptions, trial | Yes | 422 | `2.505` and `-2.50`: 422 |
| Hours in a calculation | Yes | 400 | 422 |
| Prices in a calculation and a quotation | Yes | 400 | `2.505` is taken as a price, `-2.50` 422 |
| Pieces in a quotation | `2.00` yes, `2.50` pieces 422 | 400 | 422 |
| Purchase order to a supplier: price, pieces, hours | Yes | 400 (`2,50`) | Not tested |
| Free purchase draft (`manual-drafts`): price | **Only with two decimals**: `48.00` yes, `48` 400 | 400 | 400 |
| Free purchase draft: quantity | **Only without zeros at the end**: `2.5` yes, `2.50` 400 | 400 | `1.125` is taken |

The same quotation sent again with `48` instead of `48.00` is the same (200), with `49` it is another one (409). A 400 does not say which field is wrong.

| Test | Result |
|---|---|
| Three weeks of the permanent workshop | 275 orders, no difference |
| People change the plan in NABS (`shop.changes`) | 10 of 10 |
| The 18 cases with the assembly lines and the bridge | All pass |
| The full shop | 43 of 43 late orders named, 5 called late that are not; 1,568 times booked |
| The role "Workshop", and mistakes with time | As before |
| What is missing (`shop.gaps`) | The same 7 of 9 |

Still to be tested: the plan after midnight.

## Checked again on 2026.12.31.7

Core `e964b55`, ui `843e1a6`. **A machine can report that it stands**, with `kind: standstill` and a reason. Tried at "Fräsen 3-Achs", five machines with 15 hours a day.

| Asked | Result |
|---|---|
| 1. From 10:12 to 11:25 | **Yes**, the group loses 1.22 hours: 73 minutes, rounded to hundredths. Sent again: no change |
| 2. Standstill that goes on | **Yes**, the 15 hours of today are gone; ended at 11:25, 1.22 hours are missing. A beginning that arrives late does not open it again |
| 3. Correction and taking back | **Yes**, corrected to 30 minutes 0.5 hours; with the end set to the beginning nothing is missing, also when it was still going on |
| 4. Step still running, no reason | **Yes**, 409 `machine_busy` with the ID of the other report, also the other way round and for two standstills; of eight at once one is taken. Without a reason, with an empty one or one of 81 characters 422; also with a step or pieces, and for a run with a reason |
| 5. Browser | **Yes, after a click.** Next to the group: "1 von 5 in Betrieb · 2 im Stillstand". A click shows machine, "Steht seit 31.12.2026, 10:12" and the reason, also on a phone; HTML in a reason is shown as text. The machines that stand are not at the top |
| 6. The group stands too | **Yes**, one machine of the group for the day and its own standstill: 15 hours, not 16.2. The whole group stands and one reports itself: 75 hours, all of them, never less than nothing. Taken back, all hours return |
| 7. Free purchase draft | **Yes**, `48` is saved as `48.00`, `2.50` as `2.5`; `2,50` and a price of `2.505` get 400. The same draft with the other spelling is the same (200) |

What we noticed beyond that: NABS does not know when people work, so a standstill from 2:00 to 4:00 at night takes two hours, and one from yesterday 10:12 to today 7:00
takes seven of today. With [shifts](report-for-core-2026-12-31.md#1-shifts-solved-in-2026123110) both would be right. And if the office enters one machine of a group as standing while *another* one
reports 73 minutes itself, only the larger loss counts, because the office does not say which machine it means.

### The workshop reports its standstills itself

Every breakdown is now a report of the machine, by the minute and with its reason, instead of whole days for the group.

| Test | Result |
|---|---|
| A running shop is changed over in the middle of a breakdown | The standstill of the group ends, the machine reports the rest; 269 orders, each standstill compared by beginning, end and reason, no difference |
| The version of the pilot (`933cd5c`), changed over in a breakdown, back and forward again | 355 orders, no difference; both standstills that were going on are ended for the group, and the machines reported the rest |
| Going back while a machine is broken | Does not work: the old version stops with an error, the journal stays whole, and the new version goes on with it. [Go back](../shop/README.md#coming-from-an-earlier-version) when none is broken |
| Four weeks while everything goes wrong | 458 orders, 5,749 machine reports about work, 38 standstills with 152 hours; killed 49 times, NABS away 35 times. Of 28,737 requests 870 got a 503, 867 were booked but the answer was lost, 503 met a server that was away. No report refused, no difference |
| Browser at 1440 and 390 px: machine, time lapse, all five questions | Works, axe finds nothing |
| People change the plan in NABS (`shop.changes`) | 10 of 10 |

### The rest of the round

Three weeks of the shop as it was before, 281 orders, no difference. All 18 cases with the assembly lines and the bridge pass. The full shop, the role "Workshop" and mistakes with time are as before.
`shop.gaps` finds 4 of 7 missing: rework, queue, trial with one machine less, OEE.

One thing is lost: the standstill of a group can say until when it will probably last, the report of a machine cannot. A repair until Friday is missing in the plan of today only.

## Checked again on 2026.12.31.8

It changes offers, calculations and texts of the assistant, nothing in manufacturing or stock. Our orders are made from offers, so the whole round ran again, with no difference: three weeks of the shop with standstills
by the minute (286 orders), changes by people 10 of 10, the full shop, the role "Workshop" and all 18 cases. `shop.gaps` still finds 4 of 7 missing.

## Checked again on 2026.12.31.9

- **Solved: the plan after midnight.** At 0:05 on 1 January the office and the role "Workshop" both got `today` 2027-01-01, and the same dates for all 391 orders.
- **New: "What would help"** suggests Saturdays or a second shift. The numbers are right, but [the best way is missing](report-for-core-2026-12-31.md#4-what-would-help-solved-in-202701011).
- The whole round shows no difference: three weeks of the shop, changes by people 10 of 10, the full shop, the role "Workshop", all 18 cases.

## Checked again on 2026.12.31.10

- **Solved: [shifts](report-for-core-2026-12-31.md#1-shifts-solved-in-2026123110)**, right in every case we asked for. Left over: two shifts that overlap are counted twice, and saving machine groups without `shifts` deletes them.
- **The workshop works in the shifts of NABS now**, and sends them along when it saves machine groups. The version before is refused (422) as soon as the company has shifts. It got early, late and
  night shifts while it ran: 352 orders, no difference. Without shifts it does exactly what it did before (9,053 events of four weeks are the same).
- "What would help" still misses the best way: a second shift at Entgraten saves 11 orders, the best suggestion 4.
- The whole round: three weeks of the shop with 255 orders and no difference, changes by people 10 of 10, the full shop and the role "Workshop" as before. 17 of the 18 cases passed at once. In `parallel` line 1 paused
  once for a moment, with all numbers right; five more runs at the same speed passed. The same happened on two earlier versions.
- `shop.gaps` finds 4 of 7 missing: rework, queue, trial with one machine less, OEE.

## Checked again on 2027.01.01.1

- **Solved: [the best suggestion for more hours](report-for-core-2026-12-31.md#4-what-would-help-solved-in-202701011), [shifts that overlap, and shifts that stay](report-for-core-2026-12-31.md#1-shifts-solved-in-2026123110)** when a program leaves them out.
- The workshop (269 orders), changes by people (10 of 10), the full shop and the role "Workshop" show no difference, and all 18 cases pass.
- `shop.gaps` finds 4 of 7 missing: rework, queue, trial with one machine less, OEE.

## Shifts of the shop corrected, 1 January 2027

Four mistakes of the shop, not of NABS, reported on `91f9af3`, each now has a test in [test_simulation.py](../shop/test_simulation.py) that fails on the version before:

| | Before | Now, as NABS 2027.01.01.1 |
|---|---|---|
| 6:00 to 14:00 and 13:30 to 22:00, 30 minutes break each, also in exceptions | 930 minutes; 901 minutes of work were done in one day | 900; the last minute is made the next morning |
| 22:00 to 6:00 and 5:30 to 13:30, 30 minutes break each | 900 minutes | 870 |
| `Shop.hours()` for 6:00 to 14:00 and 8:00 to 16:00 | 16 hours | 10 |
| A step set to a day whose first shift begins at 5:30 | began at 6:00 | begins at 5:30 |
| Time lapse at 5:50 in an early shift | showed the shift that had begun at 5:30 | shows the next day |

Found on the way: work outside that was sent off before 6:00 in an early shift was due back a day too early.

- 2,688 days with random shifts, half of them exceptions: the shop and NABS have the same minutes on every one.
- A shop with overlapping shifts in six groups, moved from the journal of `91f9af3` in the middle of a shift while a machine stood: 435 orders, no difference.
- Back to `91f9af3` and forward again with the same journal: 428 orders, no difference.
- The workshop, the full shop and all 18 cases pass as before. `shop.changes` did not run through: see [below](#checked-again-on-202701014).

## Checked again on 2027.01.01.2 and 2027.01.01.3

- **Solved: [holidays for the whole company](report-for-core-2026-12-31.md#5-holidays-solved-in-202701012).** Two small things are left over there.
- The shop closes on the holidays of NABS. With shifts, the calendar DE-BW and company holidays from 24 to 28 December set in the middle of the work: 337 orders, no difference, and nothing began on those days but in the night shift of the evening before.
- The full shop on 2027.01.01.3 is as before: 43 of 43 late orders, 5 falsely late. The demo data has the calendar DE-BW since 2027.01.01.2; `tests/workshop.py` knows no holidays and takes it out, otherwise 36 are falsely late.
- All 18 cases and the role "Workshop" pass on 2027.01.01.2; `shop.changes` did not run through: see [below](#checked-again-on-202701014); manufacturing, stock and sales are the same in 2027.01.01.3.
- 2027.01.01.3: 32 templates for article classes; 25 could be created as they are, the other 7 the demo company has already with other attributes. The new units are there.
- `shop.gaps` finds 4 of 7 missing: rework, queue, trial with one machine less, OEE.

## The page after a start, 1 January 2027

A mistake of the shop since `96cc310`: after a start the web page stayed away with `'Shop' object has no attribute 'planned'`, because the page asks for the queue before the first minute has passed. The workshop itself went on. Our runs
had no page and did not see it. Now the start of the page with a new and with an old journal is a test, and it was tried with a new journal, a restart and the time lapse on NABS 2027.01.01.3. In the evening and at the weekend the queue
on the page left out steps with a start day; it shows them again.

One group, two machines, 6:00 to 14:00 with a break of 30 minutes, hours of a machine in the week of 4 January 2027, the shop as NABS: 37.5 without holidays, 30 with DE-BW, 15 with company holidays on 7 and 8 January as well.

## Checked again on 2027.01.01.4

- New: the customer's own order number with a new order and in the directory of orders. Found by both lists, in capital letters or not, also when two orders have the same number; part of a number finds nothing; empty and longer than 60
  characters are refused. A number saved with small letters ("Po-77 x") is found only as it was saved, not as "PO-77 X"; so says the contract.
- The workshop, 10 of 10 changes by people, the full shop (43 of 43 late orders, 5 falsely late), the role "Workshop" and all 18 cases pass. Manufacturing is the same as in 2027.01.01.3, so what is left over there is too.
- **Corrected:** this report said 10 of 10 changes by people for our versions `96cc310` and `6cd4c9d`. In truth `shop.changes` broke off after its first check, for the same reason as the page after a start, and we overlooked it.
  Since `0de4077` it runs through again. Its check of the second shift expected work on New Year's Day; it now takes the next day on which the company is open.

## Checked again on 2027.01.01.5 and 2027.01.01.6

- **Solved in 2027.01.01.5: "What would help" suggests no day the company is closed.** Details are in the [report for the Core](report-for-core-2026-12-31.md#5-holidays-solved-in-202701012). Left over there: public holidays that are over cannot be read.
- 2027.01.01.5: 37 templates for article classes; 30 could be created as they are, the other 7 the demo company has already with other attributes. The payment reminder is not tested.
- 2027.01.01.6: only administrators rename articles. Accesses with one of the other six roles get 403 and the name stays; the administrator can, and a second time with the old revision is refused (409). The proposal of the assistant and the
  file import are not tested.
- The workshop, 10 of 10 changes by people, the full shop (43 of 43 late orders, 5 falsely late) and the role "Workshop" pass on both versions.
- On 2027.01.01.5 17 of the 18 cases passed at once. In `parallel` line 1 paused once for a moment, as on earlier versions; four more runs there and five on 2027.01.01.6 passed. We do not know the cause. The other 17 were not repeated on
  2027.01.01.6: manufacturing, stock and sales are the same there.
- `shop.gaps` finds 4 of 7 missing: rework, queue, trial with one machine less, OEE.

## Checked again on 2027.01.02.1

- New: trying out the workload shows the days the company is closed, with their names, as the workload page does; right on a desktop and a phone. The payments for several invoices and the mails of the assistant are not tested.
- The workshop, 10 of 10 changes by people, the role "Workshop" and all 18 cases pass, `parallel` at once.
- The full shop names 43 of 44 late orders and 4 falsely. The one it misses is ready on the day of delivery, NABS says a day earlier. Manufacturing has not changed since 2027.01.01.6; the simulation starts from today's date, so another day gives
  slightly other numbers.
- "What would help" can promise one order less than it brings: [report for the Core](report-for-core-2026-12-31.md#4-what-would-help-solved-in-202701011).
- `shop.gaps` finds 4 of 7 missing: rework, queue, trial with one machine less, OEE.

## Checked again on 2027.01.02.2 and 2027.01.02.3

- New in .2: **"Can we do this in time?" for a quotation** (`GET /manufacturing/workload/quotations/{id}`). We asked for 39 quotations, 13 articles in three sizes, in the full shop with 345 orders. Each answer is what the same question gives as a trial: the day
  at the end of the queue and in front (33 were too late, 10 of them in time in front), the orders that would then be late (12 times), and more hours that help (3 times, and nobody is late by them). Nothing was changed by asking. We did not look at the page.
- **Solved in .2: a suggestion promises what it brings**, see the [report for the Core](report-for-core-2026-12-31.md#4-what-would-help-solved-in-202701011).
- New in .3: **further suppliers of an article.** Their number finds the article, a purchase order a person states takes their number, price, quantity price and lead time, another one can be made the preferred one and turned back, and wrong lists are refused. All as
  the contract says. One small thing (P3): the contract of `createStatedPurchaseOrder` still says that the lead time counts only for the preferred supplier. Merging articles and the page are not tested.
- The workshop, 10 of 10 changes by people, the full shop (43 of 44 late orders, 4 falsely late), the role "Workshop" and all 18 cases pass. The full shop, the role and the 18 cases ran on .2; manufacturing, stock and sales are the same in .3.
- New on our side: the machines speak OPC UA, MQTT or REST, see [the workshop](workshop.md#3-tests). Nothing in NABS had to change for it.
- Seen on our side: a shop that begins one week ago and is very busy can scrap parts before the next delivery. NABS rightly refuses to finish those pieces ("Not enough components reserved"); after twelve tries the shop put four such reports aside for a person. It
  now waits for the delivery. Checked on .3: in a run of two weeks 139 pieces waited for three raw parts and were booked after the delivery, with no difference in the end; in a run of one week a report still waits for the delivery of Monday.
- `shop.gaps` finds 4 of 7 missing: rework, queue, trial with one machine less, OEE.

## Run it again

See [`tests/README.md`](../tests/README.md#the-workshop). `plan` needs no NABS, `run` needs 2026.12.30.3 or newer. The table of five sets and
the single questions came from one-off scripts that are not in the repository. The simulation starts from today's date, so another day gives slightly
other numbers.
