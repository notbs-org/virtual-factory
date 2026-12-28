# Test report, 28 December 2026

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

## Setup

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

## 1. Failure during the order

AO-00000004, 10 pieces, release 2026.12.28.2.

- **Done:** killed the bridge after piece 2 for 12 seconds; stopped the broker after piece 4 for
  12 seconds; killed all 26 NABS containers after piece 6 and started them again 15 seconds later.
- **Expected:** exactly 10 pieces, nothing double, nothing lost.
- **Actual:** as expected. NABS was away for about 50 seconds; the bridge then booked the pieces made
  meanwhile and finished on its own. Only the killed bridge had to be started by hand.

| Line | NABS | Finished article | PRT-3190 | PRT-3278 | PRT-3048 |
|---|---|---|---|---|---|
| 10 | 10 | +10 | −40 | −10 | −160 |

## 2. Update while the line runs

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

## 3. People and machine at the same time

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

## 4. Material runs out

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

## 5. Serial numbers and a large order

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

## Messages a worker would not understand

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

## What to do about it

In this repository, first to last:

1. **Tell the line to stop** when the bridge stops, and let it pause while NABS is away. This closes the
   gap in tests 2, 3c and 4. *Done the same day, see below.*
2. Notice a changed quantity: compare the sales order's quantity, or have NABS say it (below).
3. Plain messages: one when NABS goes away and one when it is back, without numbers from the program.

For NABS to decide; nothing was changed there:

1. What should happen to an open assembly order when its sales order is reduced or increased? At least
   a hint on both records.
2. Combine equal completions in the assembly order and the order file ("300 Stück, 11:10 to 11:16").
3. Show the API access as the source of a booking instead of "Person".
4. Point out serial-numbered parts that were built in but not recorded.

## Afterwards: the line can be paused

The bridge now pauses the line (`Hold`) while NABS is away and whenever it ends before the job does; if it is
killed, the broker does it. Tried on a fresh installation of the same release, each time with 10 pieces:

| Case | Before | Now |
|---|---|---|
| Bridge killed after piece 3 | line goes on | paused at 3 for 20 seconds, then 10 made and booked |
| NABS unreachable for 35 seconds | line goes on | paused at 4, then 10 made and booked, without help |
| Order cancelled after piece 3 | line makes 10, NABS has 3 | paused at 4, NABS has 3 |
| Parts for only some of 10 | with parts for 6: line makes 10, NABS has 6 | with parts for 3: paused at 4, NABS has 3; 10 made and booked once the parts were there |

One unit too many remains: the bridge hears of a cancelled order or a missing part only when it books
the next piece. While the broker is away, nothing can reach the line and it goes on.

## Limits of these tests

- One run per case, on one computer, with a simulated line. The line itself was never stopped or restarted
  during these orders.
- The first runs of tests 3a and 3b were repeated because the test script failed; the bridge and NABS
  behaved the same in the first run of 3a, 3b was cut off.
- Scrap, machine downtime and cycle times were left out on purpose.
