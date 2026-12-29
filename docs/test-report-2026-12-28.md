# Test report, 28 December 2026

Two rounds on one day. The first found that the line never learns to stop. The bridge and the line were
then changed, and [the repeat](#the-repeat-the-line-runs-only-with-a-release) passed every case. The
first round is described first.

## First round

Many small bookings from a machine while people work on the same orders: does NABS keep the count?

**Yes, for the books. Not yet for the shop floor.** No piece was booked twice, and no piece the line
made for an open order was lost, even when all of NABS was killed. In every run, the pieces NABS shows
as finished matched its stock movements exactly. But the line never learns that it should stop. After
a cancelled order it built 7 more units that no system knows about.

| Test | Result |
|---|---|
| 1. Bridge, broker and NABS fail during the order | passed |
| 2. Update while the line runs | counts correct; the line does **not** wait |
| 3a. Somebody reports a piece by hand | bridge stops with the reason; one unit unaccounted for after a restart |
| 3b. Order quantity changed | **failed:** nothing stops, no message |
| 3c. Order cancelled | bridge stops with the reason; the line builds on |
| 4. Parts for 6 of 10 | passed; the line builds on without parts |
| 5a. Serial numbers | passed; built-in parts are not recorded |
| 5b. 300 pieces | passed, no slowdown; the order file is hard to read |

### Setup

- A fresh NABS installation on one computer with the demo company's synthetic data. Release
  2026.12.28.2 for test 1, updated to 2026.12.28.3 in test 2, then 2026.12.28.3.
- The robot cell of this repository in the Open Industry Project simulator in a browser, a Mosquitto
  broker, and `bridge.py` unchanged. About one unit every 9 seconds; test 5b ran at 8× speed.
- The article is BG-4004: 4 × PRT-3190, 1 × PRT-3278 and 16 × PRT-3048 per unit. Test 5a uses the
  serial-numbered BG-4002: 1 × BG-4005 and 1 × BG-4006.
- The update was started with the button in the browser. What people did in tests 3 and 4 went
  through the same API that the screens use, not through the screens.

Each comparison has three numbers: **line** (good parts the counting eye counted), **NABS** (pieces
reported finished) and **stock** (movements of the finished article and its components, checked
against the change in stock).

### 1. Failure during the order

AO-00000004, 10 pieces, release 2026.12.28.2.

- **Done:** killed the bridge after piece 2 for 12 seconds; stopped the broker after piece 4 for
  12 seconds; killed all 26 NABS containers after piece 6 and started them again 15 seconds later.
- **Expected:** exactly 10 pieces, nothing double, nothing lost.
- **Actual:** as expected. NABS was away for about 50 seconds; the bridge then booked the pieces made
  meanwhile and finished on its own. Only the killed bridge had to be started by hand.

| Line | NABS | Finished article | PRT-3190 | PRT-3278 | PRT-3048 |
|---|---|---|---|---|---|
| 10 | 10 | +10 | −40 | −10 | −160 |

### 2. Update while the line runs

AO-00000005, 40 pieces, 2026.12.28.2 → 2026.12.28.3.

- **Done:** *Administration → System → Auf Release 2026.12.28.3 aktualisieren → Update bestätigen*
  after piece 3.
- **Expected:** the line waits and goes on by itself.
- **Actual:** the update took about two minutes. The bridge waited and went on by itself. **The line
  did not wait:** it made 14 more units, which were booked within two seconds once NABS was back.
  Had somebody cancelled the order or used the parts in that time, those units would be surplus.

| Line | NABS | Finished article | PRT-3190 | PRT-3278 | PRT-3048 |
|---|---|---|---|---|---|
| 40 | 40 | +40 | −160 | −40 | −640 |

### 3. People and machine at the same time

Three orders of 10 pieces; each time somebody steps in after piece 3. Expected: the bridge stops and
names the reason.

**a) One piece reported by hand** (AO-00000008). The bridge booked the line's next piece, then stopped:
`NABS has 5 finished pieces, the line only 4: somebody reported pieces by hand. Compare both before
going on`. That is correct. The line went on to 10. Started again, the bridge saw 10 on the line and 5
in NABS, took the hand-made piece for one of the line's, and booked up to 10. The numbers agree, but if
the hand-made piece was a separate unit, 11 exist and 10 are booked. Nothing says so.

**b) Quantity changed.** Sales order reduced from 10 to 5 (AO-00000009): the assembly order stays at 10,
the bridge gets no refusal, and all 10 are built and booked. The sales order then shows "5 Stück" next to
"10 von 10 fertig". The 5 extra units are in stock and go to other waiting orders, but no message says
that too many were built. Increased from 10 to 12 (AO-00000010): 10 are built. The assembly order says
"Alles fertig; was der Auftrag braucht, ist für ihn reserviert und versandbereit", although 2 are missing.

**c) Sales order cancelled** (AO-00000011). The bridge stopped at the next piece: `NABS refused (409): The
Sales order was cancelled; this assembly order builds nothing more`. Clear. The fourth unit was already
finished, and the line went on to 10: 7 units exist that NABS does not know.

| Case | Line | NABS | Finished article | PRT-3190 | PRT-3278 | PRT-3048 |
|---|---|---|---|---|---|---|
| a) when the bridge stopped | 4 | 5, one by hand | +5 | −20 | −5 | −80 |
| a) after starting it again | 10 | 10 | +10 | −40 | −10 | −160 |
| b) reduced to 5 | 10 | 10 | +10 | −40 | −10 | −160 |
| b) increased to 12 | 10 | 10 | +10 | −40 | −10 | −160 |
| c) cancelled | **10** | **3** | +3 | −12 | −3 | −48 |

### 4. Material runs out

AO-00000012, 10 pieces, parts reserved for 6.

- **Expected:** exactly 6 booked, then a clear list of what is missing; the other 4 after goods receipt.
- **Actual:** exactly 6 booked. The bridge stopped with `NABS refused (409): Not enough components
  reserved for 1 pieces: missing 4 PRT-3190, 1 PRT-3278, 16 PRT-3048`. The assembly order in NABS says it
  better: "Teile fehlen · 0 von 4 baubar" and "Noch nicht am Lager: 16 × PRT-3190, 4 × PRT-3278,
  64 × PRT-3048". NABS proposed the purchase orders for exactly these quantities. The goods receipt
  reserved the parts for this order at once, and after starting the bridge again the other 4 were booked.
- **But:** the line had already counted unit 7 and built on. In a real cell the empty feeder would stop
  it; the simulated feeders never run empty.

| | Line | NABS | Finished article | PRT-3190 | PRT-3278 | PRT-3048 |
|---|---|---|---|---|---|---|
| when the bridge stopped | 7 | 6 | +6 | −24 | −6 | −96 |
| at the end | 10 | 10 | +10 | −40 | −10 | −160 |

### 5. Serial numbers and a large order

**a) Serial numbers** (AO-00000013, 10 pieces). Each piece got its own number, BG-4002-000003 to
BG-4002-000012, and its own product file (Produktakte). The two built-in assemblies are serial-numbered
too, but the files show 0 of 1 recorded for each: nobody is told that this is still to be done.

| Line | NABS | Finished article | BG-4005 | BG-4006 |
|---|---|---|---|---|
| 10 | 10 | +10, 10 numbers, 10 files | −10 | −10 |

**b) 300 pieces** (AO-00000014, 1,200 stock movements, about 6 minutes).

| Line | NABS | Finished article | PRT-3190 | PRT-3278 | PRT-3048 |
|---|---|---|---|---|---|
| 300 | 300 | +300 | −1,200 | −300 | −4,800 |

Bookings do not slow down. From the line's count to the booking it took a median of 25 to 29 ms in each
block of 50 pieces, 92 ms at most. Reading the order took 50 to 80 ms from start to end. Everything ran
on one computer and nobody else was working, so this is no load test.

The pages open in about half a second, but reading them is another matter:

- The assembly order lists 300 lines "28.12.2026, 11:10: 1 Stück", about 9,400 pixels.
- The order file has 300 entries "Fertig montiert für AO-00000014 · 1 x BG-4004", about 19,200 pixels.
  Quotation, confirmation and the start of assembly are at the very bottom.
- Each of these entries says "Quelle: Person", although the machine reported it, and names nobody.

### Messages a worker would not understand

| Message | Where | Problem |
|---|---|---|
| `NABS does not answer (<urlopen error [Errno 111] Connection refused>), trying again` | bridge | Program text |
| `NABS does not answer (503), trying again` | bridge | A number, repeated every 2 seconds, 59 times during the update; does not say that an update is running or that nothing is lost |
| `Line: offline`, then `Line: unreachable` | bridge | The broker was gone; the line was fine and running |
| `NABS refused (409): …` | bridge | The reason is clear, the "409" is not |
| `Not enough components reserved for 1 pieces: missing 4 PRT-3190, …` | NABS, through the bridge | Numbers without names, only what the next unit needs, not the remaining order |
| `Compare both before going on` | bridge | Does not say what to do when the numbers differ |
| `NABS refused (403): Operation not permitted in the requested scope` | NABS, through the bridge | Seen earlier while setting up; does not name the missing permission |
| "Alles fertig; was der Auftrag braucht, ist … versandbereit" | NABS, assembly order | Wrong when the sales order was increased meanwhile |
| "Quelle: Person" | NABS, order file | Wrong for a machine |

All messages of the bridge and the reasons NABS gives it are English; the screens are German.

### What to do about it

In this repository, first to last:

1. **Tell the line to stop** when the bridge stops, and let it pause while NABS is away. This closes the
   gap in tests 2, 3c and 4. *Done, see the repeat below.*
2. Notice a changed quantity: compare the sales order's quantity, or have NABS say it (below). *Done.*
3. Plain messages: one when NABS goes away and one when it is back, without numbers from the program. *Done.*

For NABS to decide; this repository changes nothing there. Points 1 to 3 came with release 2026.12.28.5,
point 4 was left out on purpose:

1. What should happen to an open assembly order when its sales order is reduced or increased? At least
   a hint on both records.
2. Combine equal completions in the assembly order and the order file ("300 Stück, 11:10 to 11:16").
3. Show the API access as the source of a booking instead of "Person".
4. Point out serial-numbered parts that were built in but not recorded.

### Limits of these tests

- One run per case, on one computer, with a simulated line. The line itself was never stopped or restarted
  during these orders.
- The first runs of tests 3a and 3b were repeated because the test script failed; the bridge and NABS
  behaved the same in the first run of 3a, 3b was cut off.
- Scrap, machine downtime and cycle times were left out on purpose.

## The repeat: the line runs only with a release

What changed here:

- The bridge renews a release once a second. After 5 seconds without one the line pauses by itself and
  keeps its job and count.
- The bridge reads the assembly order and the customer order every 3 seconds, not only when it books.
- It tells its own pieces from those reported by hand, also after a restart.
- Its messages are in German and say what to do.

Setup as before, on a fresh installation: 2026.12.28.4, updated with the button to 2026.12.28.5 in test 2,
then 2026.12.28.5. Everything at normal speed, except the last 27 pieces of test 2 at 2×. Orders of 10
pieces, 40 in test 2. "Parts" means that the components in stock changed by exactly what NABS's finished
pieces need; this held in every row.

| Case | When the line stands | Line | NABS | Finished article | Parts | Said by the bridge |
|---|---|---|---|---|---|---|
| 2. Update (AO-00000003) | paused about a second after NABS closed | 4 | 3 | +3 | exact | NABS away, nothing lost, goes on by itself |
| – after the update, unaided | | 40 | 40 | +40 | exact | NABS is back |
| 3a. Reported by hand (AO-00000012) | 2 seconds later | 3 | 4 | +4 | exact | "NABS hat 4 Stück, die Linie 3", one by hand |
| – started again without counting | does not start | 3 | 4 | +4 | exact | the same again, nothing booked |
| – counted, line cleared, started | | 9 | 10 | +10 | exact | 9 of the line and 1 by hand |
| 3b. Reduced to 5 (AO-00000006) | 2 seconds later | 3 | 3 | +3 | exact | "von 10 auf 5 Stück geändert", planned 10 |
| – started again | does not start | 3 | 3 | +3 | exact | only 5 wanted, 10 planned; ask the office |
| – started with `--anyway` | | 10 | 10 | +10 | exact | makes all, as asked |
| 3b. Increased to 12 (AO-00000010) | 2 seconds later | 3 | 3 | +3 | exact | "von 10 auf 12 Stück geändert", planned 10 |
| – started again | | 10 | 10 | +10 | exact | |
| 3c. Cancelled (AO-00000008) | 2 seconds later | 3 | 3 | +3 | exact | cancelled; ask the office, clear the line |
| 4. Parts for 6 of 10 (AO-00000009) | at the next piece | 7 | 6 | +6 | exact | the missing parts by name; 1 piece of the line not booked |
| – after goods receipt | | 10 | 10 | +10 | exact | |
| New: bridge killed (AO-00000007) | 4.8 seconds later | 3 | 3 | +3 | exact | |
| – started again | | 10 | 10 | +10 | exact | |
| New: broker stopped (AO-00000011) | about 5 seconds later | – | – | – | – | broker away; how to start it; goes on by itself |
| – broker started, unaided | | 10 | 10 | +10 | exact | the line is connected |

Where line and NABS differ, the bridge gives both numbers. In 3b, NABS now says it too: "Auftragsmenge
geändert. Der Auftrag braucht nur 5. Darüber hinaus gebaut oder geplant: 5." The completions are one line
("13:06–13:08 Uhr: 10 Stück").

Two messages were wrong in the first run of the repeat and were corrected: a stopped broker was first
reported as a line that is off, and a line that already stood as one that does not answer. Some wording was
smoothed as well. The cases
3a and "broker stopped" were run again after that; the table shows these runs.

### What remains

- **One unit too many when parts are missing.** The bridge heard of it when it booked, so the line had made
  that unit already. *Solved the same day, [see below](#afterwards-no-piece-without-parts).*
- **The 5 seconds are the simulator's time.** At 8× speed the release runs out between two renewals.
- The API access needs one more permission, `sales.order.read`.

### Missing in NABS

1. **An assembly order cannot be made smaller.** *Since 2026.12.28.8 it can,
   [see below](#lowering-an-assembly-order-and-several-lines-with-nabs-2026122811).* If the customer wants 5 instead of 10 and 3 are finished,
   nobody can tell NABS to stop at 5. A person can only let all 10 be made (`--anyway`), or report the
   remaining 2 by hand and leave the order open with 5 pieces.
2. **A finished piece cannot be taken back.** *Since 2026.12.28.13 it can,
   [see the next report](test-report-2026-12-29.md).* A piece reported by hand by mistake stays in the assembly
   order and in stock; only a stock correction is possible.
3. **Reasons for a refusal are in English only.** The bridge words missing parts, cancelled and changed
   orders itself; any other reason reaches the worker in English.

## Afterwards: no piece without parts

NABS already knows how many parts are reserved for an assembly order (`GET /v1/inventory/assembly-orders/{id}`,
permission `inventory.reservation.read`, which the access had before). The bridge now reads this and gives
the line only as many pieces as there are parts for. The rest follows as a second job once parts are there,
so no half-built unit stays on the line. Tested with NABS 2026.12.28.6, parts for 6 of 10:

| Case | Line | NABS | Finished article | Parts | Said by the bridge |
|---|---|---|---|---|---|
| 4. Parts for 6 (AO-00000003) | 6 | 6 | +6 | exact | at the start: parts for 6 of 10; at the end: the missing parts for the other 4 by name |
| – after goods receipt, started again | 10 | 10 | +10 | exact | |
| 4. Goods received while the line runs (AO-00000004) | 10 | 10 | +10 | exact | goes on by itself |
| Bridge killed, once more (AO-00000005) | 10 | 10 | +10 | exact | |

If somebody takes reserved parts away while the line runs, the bridge notices within seconds. A piece that
is finished in that moment is named as not booked. This case was tested with stand-ins only.

## Parts in metres and kilograms, with NABS 2026.12.28.7

Test 4 again with this release: with parts for 6 of 10, line and NABS both stand at 6 and stock matches;
after the goods receipt 10 and 10 (AO-00000003).

Then 10 pieces of a new test article with 2.345 m of cable, 0.125 kg of grease and 2 sensors each
(AO-00000004). Line 10, NABS 10. One stock movement per piece and part; their sums, the change in stock and
the quantity NABS shows as consumed are equal to the third decimal:

| | Per piece | Stock before | Stock after | Change | Movements |
|---|---|---|---|---|---|
| Finished article | | 0 | 10 | +10 | 10 × 1 |
| Cable | 2.345 m | 23.457 | 0.007 | −23.450 | 10 × −2.345 |
| Grease | 0.125 kg | 1.253 | 0.003 | −1.250 | 10 × −0.125 |
| Sensor | 2 | 20 | 0 | −20 | 10 × −2 |

With only 15 m of cable, enough for 6.39 pieces, line and NABS both stop at 6 (AO-00000005): 14.070 m used,
0.930 m left, and the bridge names the missing 8.45 m. After the cable was counted at 50 m, started again:
10 and 10, 23.450 m used in all.

The wording of measured quantities ("8,45 m Steuerleitung") was smoothed after these runs and checked with
stand-ins.

## Lowering an assembly order and several lines, with NABS 2026.12.28.11

Bridge and line unchanged. Except for the first, the cases are in [`tests`](../tests/README.md) and can be repeated.

| Case | Line | NABS | Stock and movements | |
|---|---|---|---|---|
| Customer order 10 → 5 after 3 pieces, then the office lowers the assembly order to 5 (AO-00000003) | 5 | 5, completed | exact | The bridge stops until the assembly order is lowered. NABS frees the parts of the other 5 at once. |
| Assembly order lowered to 5 while the line runs (AO-00000004, AO-00000017) | 5 | 5, completed | exact | The bridge notices by itself and the line stops at 5. |
| Three lines at 0.5, 1 and 2 times the speed (AO-00000019 to 21) | 4, 3, 10 | 4, 3, 10 | exact | Line 2 had parts for 3 of 6 and stopped there. The bridge of line 3 was killed after 4 pieces and started again. Line 1 never paused. |
| One line at 8, 4, 2, 1 and 0.5 times the speed, 5 pieces each (AO-00000022 to 26) | 5 each | 5 each | exact | 8 pauses at 8×, 2 at 4×, none from 2× down |
| **The same order on two lines** (AO-00000014) | **2 + 5** | **5** | as NABS | parts for 5 of 6 |
| – again (AO-00000016) | **2 + 6** | **6**, completed | as NABS | both bridges end without an error |

### What we found

1. **The same order on two lines makes pieces nobody counts.** Both lines begin with piece 1, and both
   bridges book it under the same number, so NABS counts it once. Two pieces were made and their parts used
   up without a record, and no message says so.
2. **After lowering, the old job stays on the line.** The line still holds its job of 10 pieces, and the
   next order starts only after somebody clears it with Stop and Play. The bridge says so.
3. **From 4× speed on the line pauses now and then**, because the release is renewed every second of real
   time but lasts 5 seconds of the simulator's time. Nothing is lost or counted twice.
4. NABS gives newly counted parts to the assembly orders that already wait for them, whichever line they
   were meant for.

Not tested: lowering an assembly order to exactly what is finished, or cancelling it, while the line runs.
