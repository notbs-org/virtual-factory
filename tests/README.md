# Tests with several lines

These tests run real simulated lines against a real installation and compare three counts at the end: the
pieces on the lines, the assembly orders in NABS and the stock with its movements. `bridge.py`
and the line run unchanged; every line gets its own MQTT topic (`line1`, `line2`, …) and its own speed.

Use a throwaway installation with the demo data, never one with real data: the tests sell, count stock and
finish orders.

| Case | What happens |
| --- | --- |
| `parallel` | Three lines at different speeds, an order each, all from the same stock. One has no parts, the bridge of another is killed and started again; the third must not notice. |
| `speed` | The same order at 8, 4, 2, 1 and 0.5 times the speed. |
| `shared` | Two people start the same order. Compare each line with its own bookings and any explicitly reported unbooked pieces. Check stock against all accepted bookings. |
| `lowered` | The office lowers the order from 10 to 5 pieces while the line runs. Check that the line is held at 5, clear it with Stop and Play, then check the next 2 pieces. |
| `taken_back` | A piece too many is reported by hand, taken back and finished again; then take-backs that must be refused, such as of a shipped piece. Needs no line. |
| `interrupted` | A piece the line made is taken back while it runs. The bridge has to stop the line and say why. |
| `measured` | Pieces with parts in metres and kilograms are taken back. Needs no line, nor do the next three. |
| `partly_shipped` | 1 of 3 pieces is shipped; the others can be taken back, this one cannot. |
| `built_in` | A piece in a finished machine cannot be taken back until the machine is. |
| `gone` | A finished piece that is no longer in stock cannot be taken back. |
| `bottleneck` | One line makes parts for two others. One of these is overbooked in NABS, then breaks down in the middle of an order. A small foreman program (`shop.py`) proposes another line or longer hours, the test agrees, and the lines follow what NABS has stored. Start the lines with `4 2 1`. |
| `serials` | Taking back with a wrong serial number, one taken back already, and too few numbers. Needs no line. |
| `away` | NABS gives no answer, refuses a finished piece, or books it while its answer is lost. A gate in the test does that to this bridge alone. |
| `restarted` | The bridge is killed four times in one order, also with a piece that is not booked yet. |
| `scarce` | Two orders at once need the same part, which is enough for 5 of 8 pieces. Needs two lines. |
| `delivered` | A bought part arrives in two deliveries, the second also while the line runs. |
| `changed` | The customer wants fewer, then more pieces, while the line runs. |
| `first_count` | A part that was never in stock is counted while two orders wait for it, with and without `version_id`; then the line starts. Needs NABS 2026.12.29.2. |

## Run

1. Start the broker and set the variables for `bridge.py` as in the [README](../README.md).
2. Create a second API access for the office and set `OFFICE_CLIENT_ID` and `OFFICE_CLIENT_SECRET`. Its role needs
   `inventory.purchase-receipt.write`, `inventory.reservation.read`, `inventory.shipment.write`, `inventory.stock-correction.write`, `inventory.warehouse-stock.read`,
   `inventory.warehouse-stock.journal.read`, `manufacturing.settings.write`, `manufacturing.workload.read`,
   `manufacturing.workload.write`, `manufacturing.assembly-order.complete`, `manufacturing.assembly-order.create`,
   `manufacturing.assembly-order.read`, `manufacturing.plan.read`, `master-data.article.read`, `master-data.article.register`,
   `master-data.article-unit-roles.write`, `manufacturing.bom-revision.draft`, `manufacturing.bom-revision.release`,
   `master-data.company-profile.read`, `master-data.partner.read`, `master-data.purchase-price.read`,
   `procurement.purchase-order.draft.write`, `procurement.purchase-order.issue`, `procurement.purchase-order.read`,
   `sales.order.change`, `sales.order.confirm`,
   `sales.order.draft.create`, `sales.order.read`, `sales.quotation.convert`, `sales.quotation.draft.write`,
   `sales.quotation.issue`, `sales.quotation.read` and `sales.quotation.record-decision`.
3. Start Open Industry Project's development server (`npm run dev -- --port 5199`) and the lines, here three
   at half, normal and double speed. This needs [Playwright](https://playwright.dev/).

   ```sh
   node tests/lines.mjs 0.5 1 2
   ```

4. Run a case. It ends with `AGREE` or `DIFFERENT`.

   ```sh
   python3 tests/run.py parallel
   ```

## The workshop

`workshop.py` needs no lines: it simulates a job shop with 29 machines and reports setup, run and finished steps to NABS.

```sh
python3 tests/workshop.py plan        # only the simulation
python3 tests/workshop.py run         # a normal month
python3 tests/workshop.py run 1.75    # a full shop; use a fresh installation, the orders add up
python3 tests/workshop.py run 1.75 troubles    # with breakdowns and wrong reports, which are then corrected
```

The company must record working time and use the workload. The office access also needs `registry.working-time.record` and
`registry.working-time.read`. A day has at most 24 hours per access, so each machine needs its own: `WORKSHOP_ACCESSES`
is a JSON file with a list of 36 `{"client_id", "client_secret"}`. In the test their role had `registry.working-time.record`,
`registry.working-time.read`, `manufacturing.assembly-order.read`, `manufacturing.plan.read` and `sales.order.read`. Keep the file out of the repository.

### The workshop in 3D

![The hall: 29 machines and 7 benches in 16 groups, with signal lights, operators and waiting pallets](../docs/images/hall.jpg)

Open [`hall.oip`](hall.oip) in Open Industry Project (**Import project**) and press Play. The signal lights play one day of the full shop with
breakdowns, 6 to 22 o'clock in 96 seconds: green makes parts, amber is set up, red has broken down, dark is free. A pallet stands for
up to five orders that wait at 6 o'clock. [Video](../docs/hall.mp4). By itself the hall reports nothing to NABS.

`python3 tests/hall_live.py` connects it: NABS gets the shop as it stood yesterday evening, then the hall plays in the simulator and every change of a
light becomes a report of that machine, with an access of its own and only the role "Workshop" (NABS 2026.12.30.11 or newer).
[Video, side by side](../docs/hall-live.mp4). It needs `WORKSHOP_ACCESSES`, an empty test installation, Node with Playwright, and the simulator on port 5199
(`npx vite --port 5199` in its folder, or `SIM_URL`). The day in `hall.oip` must be today: build it again with `DAY` in `hall.py`.

`python3 tests/hall.py OIP_FOLDER` builds it again from `workshop.py` (needs a checkout of Open Industry Project with `npm install`, numpy and Pillow).

The machines are simple models made in `hall.py`. The operator is
["Mannequin_mp" by Martin Prokš](https://github.com/FreeCAD/FreeCAD-library/tree/master/DummiesAndSculptures/Mannequin_mp) from the FreeCAD library
([CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)), converted to GLB with fewer surfaces and in color.

Results are in the reports in [docs](../docs).
