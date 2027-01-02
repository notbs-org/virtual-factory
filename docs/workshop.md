# The permanent workshop: what works, what is missing, where it could go

As of 2026-12-31, with 2026.12.31.7. How to run it: [shop/README.md](../shop/README.md). What NABS lacks:
[workshop-requirements.md](workshop-requirements.md). All companies, orders and people are invented; the tests ran against a
throwaway installation. Neither the public demo nor the productive server was touched.

## 1. What there was, and what became of it

| Part | Before | Now |
|---|---|---|
| Workshop of 29 machines, 7 benches, 16 groups | A test that plays three weeks and ends | `shop/`: runs without an end, by the clock |
| Times, article data, groups | `tests/workshop.py` | Reused unchanged |
| 3D models | `tests/hall.oip`, made for the Open Industry Project | Reused unchanged: the page reads the same files |
| `workload:try`, role *Werkstatt* | Used in tests | Used for the questions of visitors and for all reports from the shop floor |
| Assembly line, `bridge.py`, `line/`, `live/` | Runs one order piece by piece | **Untouched** |

**Why not the MQTT bridge.** `bridge.py` books each piece for one line and stops the line when NABS is away. That is right for one
line. Here 36 machines have to go on during an outage, and thousands of pieces would be thousands of bookings. The new connector
takes over its best idea, command IDs that follow from what is reported, and adds a journal. A real machine that speaks MQTT would
hand its events to the same journal: `--machines` does that today with simulated machines that speak OPC UA, MQTT or REST, see [the connector](../shop/README.md#machines-that-speak-for-themselves).

## 2. The connector

| Function | State |
|---|---|
| Unique ID per machine and bench | Yes, NABS has them by name in their group |
| Machine – customer order – assembly order – step | Yes |
| Begin and end of a step | Yes |
| Interruption and going on | The machine report ends and another begins; the reason stays in the journal |
| Actual setup and run time | Yes, as machine reports on the work step, setup and run apart; nobody's working time |
| Good pieces | Per order, as completions; per step with the machine reports |
| Scrap | At the step with the machine reports, as a stock correction with a reason, and a remake batch as additional steps |
| Standstill with cause | Yes, by the minute and for the machine itself; where NABS knows no shifts, it ends in the evening and begins again in the morning |
| Plans changed in NABS | Holidays, quantity, date, cancellation, steps, `start` of a step, hours and second shifts, orders entered by the office |
| Outage of network or server | The shop goes on, reports wait in order and follow |
| Restart | State and reports in one SQLite transaction; goes on where it stopped and makes up for the time |
| Booked once | Every report has an ID that follows from what it is about |
| Machines by OPC UA, MQTT or REST | With `--machines`: for each machine the protocol, events or looks every so many minutes, its own names and states, and its mistakes. What it did not say for certain is put aside for a person |
| Goods in | With `--goods-in`: trucks, one dock, two people who unload, count and put away; short, damaged, wrong and surplus goods; receipts, shelves and the supplier's new day go to NABS |
| Plan and actual | Compared every few minutes; the page shows the number of differences and of refused reports |

Missing: a machine that is not simulated, and everything in the list of requirements.

## 3. Tests

| Test | Result |
|---|---|
| `shop.test_simulation`, without NABS | 27 of 27: four weeks give the same events and the same state after any restart; at least 330 orders; pieces, scrap and minutes add up; one machine does one job at a time, and its reports do not overlap; a journal of the version before goes on |
| `shop.test_links`, without NABS | 6 of 6: OPC UA, MQTT and REST, each with events and with looks, minute by minute and piece by piece what the machine did; with all mistakes and restarts nothing is reported that was not so, and what is missing is called unclear |
| `shop.trouble` with `--machines` on 2027.01.02.3, three weeks | 329 orders, killed 58 times, NABS away 46 times. 31 machines and benches speak for themselves as in `shop/machines.toml`. No report refused, nothing twice, no overlap, no difference to NABS. Every piece is reported or called unclear: 58 of 68,255 good pieces and 448 minutes in 21 cases, from machines without a connection or with looks every 5 to 15 minutes. Times of machines that are only looked at can be a few minutes off. Without `--machines` the same journal goes on |
| `shop.trouble` on 2026.12.30.12: three weeks in 309 seconds | **346 orders, killed 32 times, NABS away 22 times.** Of 18,688 requests 580 got a 503, 535 were booked but the answer was lost, 423 met a server that was away. Result: **no booking lost, none twice.** Equal in both systems: finished pieces, minutes and shipments of 346 orders, begin and end of 894 steps, minutes of 871 steps, 13 raw parts, 19 groups. No report was refused |
| The same with another seed on 2026.12.30.14 | 324 orders, killed 29 times, NABS away 24 times, no difference |
| The same with another seed on 2026.12.30.11 | 346 orders, killed 31 times, NABS away 28 times, no difference |
| `shop.changes`: people change the plan in NABS | 10 of 10: a step set to today comes first, one set to a later day waits, a step is added and another removed, second shift, fewer pieces, cancelled order, a wrong "done" is shown as a difference and disappears when taken back, an order entered by the office |
| `shop.trouble` on 2026.12.31.3, four weeks | 458 orders, 5,716 machine reports, 26 breakdowns, 596 scrapped pieces; killed 52 times, NABS away 36 times. Of 29,463 requests 832 got a 503, 895 were booked but the answer was lost, 695 met a server that was away. No report refused, none lost, none twice, no difference |
| `shop.trouble` on 2026.12.31.7, four weeks, with standstills by the minute | 458 orders, 5,749 machine reports about work, 38 standstills with 152 hours; killed 49 times, NABS away 35 times. Of 28,737 requests 870 got a 503, 867 were booked but the answer was lost, 503 met a server that was away. No report refused, no difference |
| Three weeks caught up on 2026.12.31.3, with one access for all machines | 256 orders, about 1,800 machine reports, each compared by machine, begin, end, good pieces and scrap; no report refused, no difference, no working time of people |
| Real time, NABS switched off for a minute | The hall goes on and says so, the questions answer 503, and the reports follow |
| The page when NABS refuses, on 2026.12.30.14: times of one machine refused on purpose | It says so in red from the third refusal on; "gleich" only after a comparison with nothing refused or open. No internal address of NABS in what the browser gets |
| Time lapse of the next working day | From a Saturday it shows Monday, framed and labelled; it has no access to NABS or the journal, and the shop goes on beside it |
| Change-over on 2026.12.31.3: a journal of the version before goes on, goes back and comes forward again | 290 orders, each compared, no difference; the old time of people is unchanged |
| Page | No accessibility finding (axe) at 1440 and 390 px; machines can be chosen in 3D, in the list and by keyboard; no access data in what the browser gets; foreign host names and POST are refused |

The simulated three weeks also hold free weekends, 37 standstills, 351 scrapped pieces with remake batches, eleven
deliveries of raw parts and four requests for rush orders.

**The questions, asked of a shop with 32 late orders:** a milling machine fails for a week: no further order is late, the other three
take over. A second shift helps most at deburring: 26 instead of 32 late. A rush order of 150 shafts fits, and no other is late because of
it. If raw parts come ten days later, 6 of 28 waiting orders are late. One order pulled forward is done on 18 instead of 27 January.

**Found and put right on the way:** the shop could not start when the answer to a release got lost while it set up the company; now every step may be repeated, tested with the first
answer to each write request lost. A reorder that collided with a purchase made at the same moment was repeated for ever with an ID that NABS
had to refuse; it is now left to the next day.

Not tested: several days without interruption in real time, more than one shop per company, and the page with many visitors.

## 4. Proposal for the public website

The page of the factory on notbs.org shows a video today. The hall can take its place in three steps.

1. **A company of its own.** A separate installation or tenant for the workshop only, never the public demo company: the shop creates
   about 15 orders on a working day.
2. **Shop and connector beside it**, reachable from outside only through the HTTPS proxy, with `SHOP_HOST` set. The browser gets two
   things: the state of the hall (`/events`) and the answers to five fixed questions (`/ask/…`). It sends no order number, no quantity
   and no text, and it never sees an address, a token or a user of NABS. Answers are kept for 60 seconds, so many visitors cause one
   request. The questions use `workload:try`, which saves nothing. The proxy limits connections per address.
3. **The link into NABS** ("Auftrag in NABS öffnen") only when visitors may sign in there with a role that only reads. Without
   `SHOP_LINKS` there is no link.

**Before going public:** one week of running without an operator; a limit for the size of journal and database; and a decision whether
old orders are kept (about 4,000 a year) or the company starts anew each quarter. If step 2 is too much for the start, the hall can
run without NABS on the simulation alone, as the assembly line does, but then the questions have no answers.

**Who decides:** publishing, the server and the address need the maintainer. Nothing of this has been set up.
