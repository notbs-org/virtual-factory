# Test report, 30 December 2026: breakdowns and wrong reports

NABS 2026.12.30.1, throwaway installation, synthetic data only. Nothing in NABS was changed. The shop is the
[job shop with 29 machines](test-report-2026-12-29-workshop.md), full, with troubles:
`python3 tests/workshop.py run 1.75 troubles`.

## In short

- **NABS refuses what is impossible** (more pieces than ordered, more than 24 hours a day): 14 of 52 wrong reports.
- **It accepts the other 38 without a word.** Simple rules on the data it has today would point at 24 of them; with time that names its step, at **35 of 38**.
- **Everything can be put right.** After the corrections NABS knew the truth again for all 330 orders.
- But only the person who made a wrong time entry can correct it, and nothing shows that it was changed.
- **A breakdown cannot be reported.** Shorter hours for a machine group even add work at the weekend.

## Breakdowns

A machine breaks down after 150 hours of work on average and stands for about 3 hours, sometimes a day or more. These are our assumptions. We found
only single case studies, such as [120 hours and 10 hours](https://jurnal.polinema.ac.id/index.php/j-meeg/article/download/8273/5137/37793)
for one CNC machine. One milling machine also stands for a week.

| | Without | With breakdowns |
|---|---|---|
| Machines standing in three weeks | – | 144 h |
| Orders finished | 130 | 127 |
| Open orders that will be late | 43 | **47** |
| … NABS says late | 27 | 30 |
| In time, but NABS says late | 22 | 18 |

### What NABS can do when a machine stands

| Try | Result |
|---|---|
| Report "machine stands" as working time | 422: time belongs to an order, an assembly order, an own assembly or a service case |
| The person at the machine enters other hours for the group | 403: needs the right for the settings |
| The only boring mill, 0 h for a week | week 1 goes from 163 to 271 %, **but not one more order is late** |
| All 5 CNC lathes, 0 h for a week | week 1 goes from 96 to 239 %, 6 more orders are late |
| One of 5 lathes stands: 12 instead of 15 h, Wednesday to Tuesday | **one order less is late** |

**The last line is an error to fall into.** Other hours count for every day from first to last, **also for Saturday and Sunday**, on which the group does not
work. So the breakdown added 2 × 12 hours for each lathe, and NABS plans turning until Sunday, 3 January. Our own test had made the same mistake for
the milling machine; it now enters each working day on its own.

## Wrong reports

52 mistakes in 1,566 time reports and the steps and pieces of 330 orders. Kinds and numbers are our choice; we found no study on how often they happen.
"To be noticed" counts the accepted mistakes that a simple rule finds, on what NABS holds today and if each time entry named its work step.

| Wrong report | Made | Refused | To be noticed today | With time per step |
|---|---|---|---|---|
| Time, one digit too many (90 → 900 min) | 6 | 5 | 0 | 1 |
| Time in hours instead of minutes (120 → 2 min) | 6 | – | 1 | 3 |
| Time on the order of a neighbour | 6 | – | 4 | 6 |
| Time reported twice | 6 | 1 | 5 | 5 |
| Finished step not reported | 6 | – | **0** | **6** |
| Step reported on the wrong order | 6 | – | 6 | 6 |
| Pieces, one digit too many | 4 | 4 | – | – |
| Pieces, one digit too few | 4 | – | 4 | 4 |
| All pieces reported twice | 4 | 4 | – | – |
| Pieces of an order still being made | 4 | **–** | 4 | 4 |
| **Together** | **52** | **14** | **24 of 38** | **35 of 38** |

The rules, and how often they were wrong:

| Rule | Orders | Without a mistake |
|---|---|---|
| A step is done before an earlier one | 3 | 0 |
| Pieces are finished, steps are not | 4 | 0 |
| All steps are finished, pieces are not | 8 | 0 |
| The same time twice: person, day, order, minutes and note | 5 | 0 |
| Less than half the planned time on the finished steps | 7 | 0 |
| *With time per step:* less than half the planned time | 14 | 0 |
| *With time per step:* more than 1.5 times the planned time | 5 | 0 |
| *With time per step:* all the time is used, the step is not finished | 11 | 5 |

The real times scatter only by about 8 % here. In a real shop these rules would be wrong more often.

**The worst one:** pieces of an order that is still being made are accepted. The finished goods are in stock and can be shipped, and
the order has no open hours any more in the workload.

### Correcting

| | |
|---|---|
| Step reported wrongly | taken back, 200 |
| Pieces reported wrongly | taken back with a reason; who, when and why stay visible |
| Time, by the person who entered it | 200, also with another order. **The old value is gone**, an entry with 0 minutes is deleted without a trace |
| Time, by the foreman or a colleague | **404** |
| Time on an order that is completed, or on a day more than a year ago | accepted |
| Time in the future | 422 with a clear text |

## For the Core

Most important first. Points 1 and 4 of the [workshop report](test-report-2026-12-29-workshop.md#for-the-core), "begun" and time on a work step, help here, too.

1. **Other hours only on days on which the group works**, or say plainly that they also count at the weekend.
   *Done when* 12 instead of 15 hours from Wednesday to Tuesday never makes an order earlier.
2. **"Stands since" for one machine**, by the person at the machine, ended the same way, with a reason. NABS takes one machine out of the
   group's hours until then. The hours a machine stood are then known without another form.
   See also [point 6](test-report-2026-12-29-bottleneck.md#6-a-breakdown-can-only-be-entered-as-other-hours-for-whole-days).
3. **Ask before finishing pieces while steps are open**: "Schleifen and Messen are not done yet. Finish anyway?" A question, not a ban.
4. **A short list "Bitte prüfen"** for the foreman, with the first five rules above. They need no new data. No blocking and no approval.
   *Done when* `run 1.75 troubles` lists the 24 mistakes.
5. **The foreman can correct the time of others**, with its own right. The entry keeps the old value and who changed it, as taking back pieces does.
6. **Error against the contract:** hours `2.50` match the pattern of `WorkHours`, `^\d{1,6}(\.\d{1,2})?$`, but are refused with 422 "Invalid request body".

## Checked again on 2026.12.30.3

- **Point 1 is solved.** 12 instead of 15 hours for the lathes from Wednesday to Tuesday now leaves the weekend closed. The number of late orders stays the same (33) instead of going down.
- **Point 6 is solved.** `2.50` is accepted.
- With begun steps, 3 orders are falsely called late instead of 18. NABS names 28 of the 47 late ones, before 30.
- The 52 wrong reports have the same result: 14 refused, 24 of 38 to be noticed, 35 with time per step, and all corrected.
- **A new question:** NABS takes a begun step as worked on for every hour of the calendar, also while its machine stands. "Stands since" (point 2) would solve that, too.

Points 2 to 5 are open.

## Checked again on 2026.12.30.8

**Points 2 and 3 are solved.** [`workshop.py`](../tests/workshop.py) now reports the broken milling machine and the seven breakdowns that went over a night as "Maschine steht" instead of
changing the hours of the group.

| `run 1.75 troubles` | .3 | .8 |
|---|---|---|
| Late orders that NABS names, of 47 | 28 | **46** |
| Called late, but in time in the shop | 3 | **14** ([why](test-report-2026-12-29-workshop.md#checked-again-on-202612308)) |

### Do the dates move when a machine stands, and come back?

Four times machines were reported as standing in the running shop, and the same standstill was given to the simulation.

| Standing | Late in the shop | Late orders that NABS names | "Läuft wieder" |
|---|---|---|---|
| none | 47 | 46 | |
| The only boring mill, 5 working days | 51 | 50, **with all 4 new ones** | all dates as before |
| 2 of 5 CNC lathes, 5 days | 47 | 46 | all dates as before |
| all 5 CNC lathes, 5 days | 47 | 46 | all dates as before |
| 1 of 2 saws, 3 days | 47 | 46 | all dates as before |

- **The dates move in the right direction and by the right amount.** For lathes and saws the shift is within one working day of the shop in 114 of 126 comparisons.
  Three of the four orders that the boring mill delays were already called late before, as false alarms.
- **An order with time to spare keeps its date at first.** NABS plans back from the delivery date, so a standstill uses up the reserve before the date moves. That is right for "too late or not", but
  nobody sees that the reserve is gone: SO-00000260 has the same date before and after, and in the shop it is ready four days later.
- A few orders become ready earlier, because others that were in front of them are held up at the standing machine. The shop does the same.
- A begun step stops while its machine stands: 40 hours begun three working days ago have 24 left; with the machine down on all of these days it is 40 again, and the date moves from 1 to 6 January.
- In the browser it takes one dialog with four fields; the week shows "zu" and "Steht seit 30.12.2026", and "Läuft wieder" is in the same dialog. More machines than the group has, an end today and a start in the
  future are refused with 422 and a clear text.
- Finishing pieces while steps are open asks: "Noch nicht als erledigt gemeldet: 20 Abkanten, … Trotzdem fertig melden?"

### For the Core

1. **Show when the reserve is used up**, for example "noch 1 Tag Luft". *Done when* a standstill can be seen on every order that waits for the machine, not only on the late ones.
2. **Let the person at the machine report it.** With the rights of a worker it is 403.
3. Small: only whole days can be reported. Most repairs take a few hours. For a week plan that is good enough; "since" with a time would be enough if it is ever needed.

Points 4 ("Bitte prüfen") and 5 (correcting the time of others) are still open.

## Checked again on 2026.12.30.13

**Points 4 and 5 are solved: NABS lists what does not fit together, and the foreman can correct the time of others.** The reserve before the delivery date is shown, too.

![The list "Bitte prüfen" on the workload page: a skipped step, little time, the same time twice and much time](images/please-check.png)

[`workshop.py`](../tests/workshop.py) now books each time on its work step and compares the wrong reports with this list.

| Wrong report | Made | Refused | Listed by NABS |
|---|---|---|---|
| Time, one digit too many | 6 | 5 | 1 |
| Time in hours instead of minutes | 6 | – | 3 |
| Time on the order of a neighbour | 6 | – | 6 |
| Time reported twice | 6 | 1 | 5 |
| Finished step not reported | 6 | – | **0** |
| Step reported on the wrong order | 6 | – | 5 |
| Pieces, one digit too many | 4 | 4 | – |
| Pieces, one digit too few | 4 | – | 4 |
| All pieces reported twice | 4 | 4 | – |
| Pieces of an order still being made | 4 | – | 4 |
| **Together** | **52** | **14** | **28 of 38** |

- **No false alarm:** all 35 entries belonged to an order with a mistake, and a shop without mistakes (330 orders, 1,568 times) has an empty list. After the corrections it is empty again.
- The list answers in 0.1 seconds with 345 orders.
- The six steps that were finished but not reported cannot be seen: their time is used up, the step is open, and nothing says so. Our own rule for that was wrong in 5 of 11 cases, so leaving it out is right.
- Times in hours instead of minutes are missed where a second report on the same step brings it over half the plan, or where less than 30 minutes are missing.

### The foreman

A role with `registry.working-time.correct`: 900 to 90 minutes, 200, and the entry keeps the old value with who and when. A colleague without the right gets 404. Set to 0 by the foreman, the entry stays with its history.

**Gap:** the person who made the entry can still set it to 0 after the foreman corrected it. Then **the entry and its whole history are gone**. To repeat: book 900 minutes as A, correct to 90 as the foreman,
correct to 0 as A; `GET /workspace/working-time` no longer shows it. *Done when* an entry that somebody else corrected stays with 0 minutes, as it does when the foreman removes it.

### Working days to spare

| | |
|---|---|
| Compared with the simulated shop, 154 orders in time | the same in 80, one day off in 58, at most two days off in 148 |
| "kein Tag Luft mehr" (8 orders) | the shop has -1 to 2 days left |
| Both grinding machines stand for a week | SO-00000333 falls from 5 days to 1, although its date stays the same; one order becomes late |
| All 5 CNC lathes stand for a week | 57 instead of 49 late, all 37 waiting orders change |
| "Läuft wieder" | everything as before |

That was [point 1 from .8](#for-the-core-1): a standstill can now be seen on orders that are not late yet.

## Checked again on 2026.12.30.14

A new installation, simulated from 31 December: 349 orders, 1,566 times, 52 wrong reports. **The list "Bitte prüfen" gives the same result as on .13:** 14 refused, 28 of the other 38 listed, every one of the 35 entries
belongs to an order with a mistake, and after the corrections the list is empty and all orders are right in NABS.

After the corrections NABS names 45 of the 47 orders that are late in the simulated shop and calls 4 late that are not. The two it misses are SO-00000174 (one day) and SO-00000347; both are hoods, whose welding is at 201 % this week.

The gap with the foreman is still there: the author sets the corrected entry to 0, and the entry is gone with its history. **Solved in 2026.12.31.1.**

## Not tested

A machine that stands longer than reported (NABS then counts it as standing until somebody says it runs; that needs a day to pass).


Mistakes in the browser, forgotten running clocks, scrap, part of the pieces reported twice, and the wrong material taken.
