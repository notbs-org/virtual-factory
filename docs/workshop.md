# The permanent workshop: what works, what is missing, where it could go

As of 2026-12-30, with 2026.12.30.12. How to run it: [shop/README.md](../shop/README.md). What NABS lacks:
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
hand its events to the same journal; the simulation takes that place today.

## 2. The connector

| Function | State |
|---|---|
| Unique ID per machine and bench | In the journal; NABS knows only the group and gets the name in texts |
| Machine – customer order – assembly order – step | Yes |
| Begin and end of a step | Yes |
| Interruption and going on | Journal only, NABS has no place for it |
| Actual setup and run time | Yes, on the work step; setup and run apart only in the note |
| Good pieces | Per order, as completions. Per step only in the journal |
| Scrap | As a stock correction with a reason, and a remake batch as additional steps |
| Standstill with cause | Yes, in whole days. By the minute in the journal |
| Plans changed in NABS | Quantity, date, cancellation, steps, `start` of a step, hours and second shifts, orders entered by the office |
| Outage of network or server | The shop goes on, reports wait in order and follow |
| Restart | State and reports in one SQLite transaction; goes on where it stopped and makes up for the time |
| Booked once | Every report has an ID that follows from what it is about |
| Plan and actual | Compared every few minutes; the page shows the number of differences |

Missing: a machine that is not simulated, and everything in the list of requirements.

## 3. Tests

@@TESTS@@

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
