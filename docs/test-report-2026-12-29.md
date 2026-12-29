# Test report, 29 December 2026: taking a finished piece back

NABS 2026.12.28.14, demo company, synthetic data only. The cases are in [`tests`](../tests/README.md).
Nothing in NABS was changed. What is open for the Core is
[in one list](test-report-2026-12-29-bottleneck.md#for-the-core).

## In NABS: `taken_back`

Order of 3 pieces of BG-4004. "All" means the order, the finished article, its three parts, their
reservation and what counts as consumed.

| Step | Answer | Result |
|---|---|---|
| One piece finished, then one too many reported | 201 | 2 finished |
| Taken back | 201 | all as before the wrong report, parts reserved again |
| The same `command_id` again | 200 | nothing moved |
| The same `command_id` with another reason | 409 `command_reused` | nothing moved |
| The same piece with a new `command_id` | 409 | nothing moved |
| Unknown completion | 409 `unknown_completion` | nothing moved |
| Empty reason | 422 | nothing moved |
| With the access of the line, which only reports | 403 | nothing moved |
| The old report sent again | 200 | nothing booked, the piece stays open |
| Finished for real, 3 of 3 | 201 | completed |
| A piece of the completed order taken back | 201 | open again, then finished again |
| All 3 shipped, then one taken back | 409 `already_shipped` | nothing moved |

Checked by hand as well:

- **Serial numbers** (BG-4005, 2 pieces in one report): without a number 422 `serial_numbers_needed`; with it
  only this piece is taken back, its unit stays and is unfinished; the same number can be finished again.
- **Cancelled customer order:** 409 `order_cancelled`, nothing moved.

## On the line: `interrupted`, `shared`, `lowered`

With the bridge of 29 December (`67fdb56`):

| Case | Line | NABS | |
|---|---|---|---|
| A piece of the line taken back while it runs | 3, held | 2 | The bridge stops the line and says why, also after a new start. The rest was reported by hand; the next order ran. |
| The same order on two lines | 6 + 1 | 6 | Line 2 stops after its first piece and names it as not booked. Before: 2 + 6 made, 6 counted, no message. |
| Lowered from 10 to 5, line cleared, next order of 2 | 5, 2 | 5, 2 | The bridge stops the line and asks to clear it. |

Stock and movements match NABS in `shared` and `lowered`.

## What we found

1. **After a take-back the line cannot finish the order.** The bridge stops on purpose; the remaining pieces
   have to be reported by hand. The bridge before `67fdb56` stopped as well, but blamed a piece reported by hand.
2. **A wrong serial number gets the reason `serial_numbers_needed`,** as if none had been given. So does one
   that was taken back already.

3. **A numbered piece that was taken back has to be built.** Its serial number and product file stay, so
   lowering the assembly order below it is 409 `pieces_finished`. This follows the contract, but whoever
   reported a piece of an order that is no longer wanted cannot close that order this way.

## Afterwards: measured parts, built-in pieces, part deliveries

Same release, no line needed. Everything matched.

| Case | Result |
|---|---|
| `measured`: 7 pieces with 2.345 m, 0.125 kg and 2 pieces of parts each; 4 taken back at once, then one by one | After each step stock, reservation and consumption are exactly what they were with that many pieces. At the end 16.415 m and 0.875 kg are used. |
| `built_in`: a part built beforehand is in a finished machine, without and with serial numbers | 409 `already_installed`, nothing moved. Once the machine is taken back, the part can be, too. |
| `gone`: a finished piece was counted out of the stock | 409 `not_in_stock`, nothing moved |
| `partly_shipped`: 1 of 3 pieces shipped, without and with serial numbers | The 2 in stock can be taken back, finished again and shipped; the shipped one is 409 `already_shipped`. |

Without serial numbers NABS cannot tell pieces apart: it takes back those that are still in stock, whichever
report is named.
