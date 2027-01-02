# The workshop that never stops

29 machines and 7 benches that take orders, buy material, set up, make parts, break down, make scrap and ship, day and
night, connected to [Not Another Business System](https://github.com/notbs-org/core). The hall is a web page.

![The hall. Each machine has a signal light and a tag with its good pieces; CNC-Drehen 4 has broken down and its order is shown on the right.](../docs/images/shop-hall.jpg)

```
customers, machines  <->  journal (SQLite)  <-- HTTPS -->  NABS
                              |
                              +--> web page: state and fixed questions, no access to NABS
```

NABS leads. The shop works only on assembly orders that are open there, with the work steps, dates and hours that NABS holds. It
reports what happens. [What it was tested with](../docs/workshop.md) ·
[What NABS still lacks for it](../docs/workshop-requirements.md)

## Run

**Only with a company that has nothing but test data:** it creates orders, purchases and stock movements all day.

1. NABS 2026.12.31.7 or newer. Create a role with the permissions below and one API access with it: it reports for all 36 machines.
   Fill `.env` (see `.env.example`) with that access.
2. `docker compose -f compose.shop.yaml up -d --build`, then open <http://127.0.0.1:8095/>.

Without Docker, with Python 3.11 or newer and the npm package `three` 0.188.0 unpacked somewhere:

```sh
set -a; . ./.env; set +a
SHOP_THREE=/path/to/three python3 -m shop          # --weeks-back 3 begins three weeks ago and catches up
```

Keep the journal (`shop.db`, in Docker the volume `state`) and the API access: the reports are repeatable only with both.
For the questions of visitors you may name a second access that only reads, `SHOP_READER_ID` and `SHOP_READER_SECRET`: it needs
`manufacturing.workload.read` and `sales.calculation.read`. Without it, the first one asks.

Stop and start whenever you like. The shop makes up for the time it was away.

<details><summary>Permissions</summary>

`inventory.purchase-receipt.write`, `inventory.reservation.read`, `inventory.shipment.write`, `inventory.stock-correction.write`,
`inventory.warehouse-stock.read`, `manufacturing.assembly-order.complete`, `manufacturing.assembly-order.create`,
`manufacturing.assembly-order.read`, `manufacturing.bom-revision.draft`, `manufacturing.bom-revision.release`,
`manufacturing.plan.read`, `manufacturing.settings.write`, `manufacturing.workload.read`, `manufacturing.workload.write`,
`master-data.article-commercial.write`, `master-data.article-unit-roles.write`, `master-data.article.read`,
`master-data.article.register`, `master-data.company-profile.read`, `master-data.partner.read`, `master-data.purchase-price.read`,
`procurement.purchase-order.draft.write`, `procurement.purchase-order.issue`, `procurement.purchase-order.read`,
`registry.working-time.read` (only for `shop.check`), `sales.calculation.read`, `sales.calculation.write`,
`sales.order.confirm`, `sales.order.draft.create`, `sales.order.read`, `sales.quotation.convert`, `sales.quotation.draft.write`,
`sales.quotation.issue`, `sales.quotation.read`, `sales.quotation.record-decision`

</details>

## Coming from an earlier version

Until December 2026 every machine booked its time as a person, with an access of its own (`SHOP_MACHINES`). A shop that already runs goes on with
its journal, its orders and its stock; nothing is booked again. NABS must be 2026.12.31.7 or newer.

1. Stop the shop. With the **old** version, let it send what is left: the same command or container as before, with `--port 0 --catch-up`. It ends by itself.
2. Copy the journal: `shop.db`, and `shop.db-wal` and `shop.db-shm` if they are there. Back up NABS too.
3. Take the new version and start it. `SHOP_MACHINES` is no longer read. If times or standstills of the old version are still waiting, the shop does not start and says how many.

At its first start the shop names its 36 machines in NABS (hours, exceptions and other groups stay as they are) and writes
`machines_report_since` into the journal. Work that is going on is reported from the beginning of its present phase, which was not booked yet.
A standstill that is going on ends for the group, and the machine reports the rest of it itself, by the minute.
Older time stays the time of people that it was: overlapping or not, nothing is converted. Pieces of earlier phases of a step that has already begun are not
reported at the step; the finished pieces of the order are complete as before. `python3 -m shop.check` compares both, the old time and the new
reports. Delete the 36 old accesses by hand when you no longer want to go back.

**Going back:** stop the new version when no machine works and none is broken, at night or at the weekend, with nothing waiting (`--catch-up` again). Then start the old one with the same
journal and its `SHOP_MACHINES`. Do not go back with the copy of the journal once the new version has reported anything: the shop would live those hours again.
While a machine works, its report in NABS would stay open. Coming forward again works the same way as the first time.

The tables of the journal are unchanged; new kinds of report are `works` and `worked` instead of `time`, and `stops` and `stopped` instead of
`stands` and `runs`.

A journal written up to `91f9af3` goes on without a migration: stop the shop, update, start it. The shop takes the shifts from NABS with its next request. What was produced before stays as it was reported; orders are not
counted again. Going back to `91f9af3` works too.

Where a machine group has only hours, a standstill ends in NABS in the evening and begins again in the morning: NABS does not know when people work
and would count the night. Where it works in shifts (NABS 2026.12.31.10 or newer), the machine stands until it runs again.

## Nights and weekends

The shop keeps the hours of NABS, from 6 o'clock on, or the shifts if a machine group works in shifts. Without a night shift nothing moves at night, nor at the weekend.
Time that two shifts share counts once and every break is taken off, so that a machine works exactly the minutes NABS plans. NABS does not know where a break lies: the shop puts it at the end of the shift,
before the next one takes over. A step set to a day begins with the first shift of that day, also before 6 o'clock.

Holidays are set in NABS, once for the company (2027.01.01.2 or newer); the demo data has those of Baden-Württemberg. The shop reads them and closes: no machine, no customer, no truck. Only a group with other hours for
that day alone works, and the night shift of the evening before goes on until the morning.

The button **Zeitraffer** shows the next working day at
ten minutes a second, framed and labelled as a preview. It is a copy that runs ahead ([preview.py](preview.py)): nothing of it is
booked, and new orders and deliveries of that day are missing. The shop itself goes on beside it.

## Machines that speak for themselves

By default the simulation reports what its machines do. With `--machines shop/machines.toml`, they say it themselves over OPC UA, MQTT or REST, and the
shop knows only what came over the wire. [machines.toml](machines.toml) says for each machine or group: the protocol, whether it speaks
up or is asked every so many minutes, what it calls its signals and states, and its mistakes: a broken connection, a wrong clock,
counters that begin anew, jobs nobody scanned, messages that come twice or late. All of it can be combined and changed between two starts.

```sh
docker compose -f compose.shop.yaml -f compose.machines.yaml up -d --build        # brings a broker
pip install -r shop/requirements.txt; python3 -m shop --machines shop/machines.toml   # needs a broker, such as mosquitto
python3 -m shop.links shop.db             # what each machine really did, what was reported, and what was unclear
```

What a machine did not say for certain is not guessed: the time and the pieces are put aside, the page says "unklar: bitte prüfen", and
`--settled` lists them. Add them in NABS by hand if you need them. Two things cannot be noticed: what happens entirely between two looks, and a counter
that began anew without a connection and is already higher than before.

The machines keep their state in the journal, so an older journal goes on as it is. Before you go back to a version that does not know
`--machines`, start this one once without it. Nothing but the shop itself uses the three ports, all on 127.0.0.1 and without passwords: this is a simulation.

## Goods in

![A truck at the gate, pallets to be counted, two people and the shelves.](../docs/images/shop-goods-in.jpg)

By default the raw parts of a purchase order are simply there one morning. With `--goods-in`, or `SHOP_GOODS_IN=1` in `.env`, a truck brings them: it
waits for the one dock, two people unload, count and put away, from 7:00 to 15:30 with a break. Now and then something is missing, damaged, the
wrong article or too much. Then only the good pieces are booked, and another truck brings the rest some days later.

NABS leads here too. It says what is ordered and what is in stock, and the page shows its numbers, not ours. The shop reports

- what was counted, as the receipt of the purchase order, onto the place `WE`; more than NABS still expects is not booked but told to a person
- where it was put: onto the shelf where NABS already has the article, otherwise onto one of `R-01` to `R-13`
- the day the supplier names for the rest, as the supplier's confirmation

At the first start it adds these shelves to the company's warehouse and puts the raw parts that lie on no shelf onto theirs. Complaints stay
in the journal: NABS has no place for them. The access needs four more permissions: `inventory.warehouse.read`, `inventory.warehouse.write`,
`inventory.warehouse-stock.place`, `procurement.purchase-order.confirmation.write`.

It can be switched on and off between two starts with the same journal. What is on its way when you switch it off comes the simple way. Before
you go back to a version that does not know it, start this one once without it and let it send everything (`--catch-up`).

## When something stops

- **NABS is away:** the shop goes on, reports wait in the journal, and the page says so. They go out in order once it is back.
- **The shop is killed:** start it again. State and reports are written in one transaction, and each report has an ID that follows
  from what it is about, so NABS books it once.
- **NABS refuses a report:** it is tried twelve times over some minutes, then put aside. The page says so in red from the third
  time on, and the log and the journal hold the reason. Put it right in NABS, then `python3 -m shop --journal shop.db --settled`
  lists what was refused and takes the warning away. In Docker:
  `docker compose -f compose.shop.yaml exec shop python -m shop --journal /state/shop.db --settled`.
- **Raw parts are missing**, such as after scrap: NABS takes the finished pieces only once the next delivery is there. The report and what
  follows it for this order wait for that, and the page says so. `--catch-up` ends without them, and `shop.check` lists them as open.
- **"gleich" on the page** means pieces and work steps at the last comparison, with nothing refused or on its way. `shop.check`
  compares everything, machine reports and shipments too.
- **Somebody reports by hand in NABS:** the shop does not overwrite it. The page counts it under differences.

## Test

```sh
python3 -m unittest shop.test_simulation   # without NABS: four weeks, the same after any restart
python3 -m unittest shop.test_yard         # without NABS: trucks, people and shelves
python3 -m unittest shop.test_links        # without NABS: the three protocols, with all mistakes; needs mosquitto and shop/requirements.txt
python3 -m shop.trouble trouble.db         # three weeks, 346 orders, killed every few seconds, NABS failing; about five minutes; add a seed, the weeks and options of the shop: trouble.db 5 4 --goods-in
python3 -m shop.check trouble.db           # compares every order, step, minute, piece, shipment and raw part with NABS
python3 -m shop.changes trouble.db         # people change the plan in NABS, the shop follows (needs sales.order.cancel too)
python3 -m shop.gaps                       # asks NABS for what is still missing
```

## Settings

`SHOP_LINKS` public address of NABS; without it the page has no links to orders · `SHOP_HOST` public name behind an HTTPS proxy · `SHOP_ZONE` time zone,
`Europe/Berlin` · `python3 -m shop --help`

Sources and licenses: [NOTICES.txt](NOTICES.txt), also at `/notices.txt` on the page.
