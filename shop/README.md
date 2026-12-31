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

1. In NABS, create a role with the permissions below and an API access with it. Fill `.env` (see `.env.example`) with that access.
   For the times of the machines, create one more access per machine with the role *Werkstatt* and put them into a file
   `[{"client_id": "…", "client_secret": "…"}, …]`, 36 in the order of `GROUPS` in `tests/workshop.py`. Name the file in
   `SHOP_MACHINES`. Without it, times stay in the journal, because NABS has time of people only.
2. `docker compose -f compose.shop.yaml up -d --build`, then open <http://127.0.0.1:8095/>.

Without Docker, with Python 3.11 or newer and the npm package `three` 0.188.0 unpacked somewhere:

```sh
set -a; . ./.env; set +a
SHOP_THREE=/path/to/three python3 -m shop          # --weeks-back 3 begins three weeks ago and catches up
```

Keep the journal (`shop.db`, in Docker the volume `state`) and the API access: the reports are repeatable only with both.
Stop and start whenever you like. The shop makes up for the time it was away.

<details><summary>Permissions</summary>

`inventory.purchase-receipt.write`, `inventory.reservation.read`, `inventory.shipment.write`, `inventory.stock-correction.write`,
`inventory.warehouse-stock.read`, `manufacturing.assembly-order.complete`, `manufacturing.assembly-order.create`,
`manufacturing.assembly-order.read`, `manufacturing.bom-revision.draft`, `manufacturing.bom-revision.release`,
`manufacturing.plan.read`, `manufacturing.settings.write`, `manufacturing.workload.read`, `manufacturing.workload.write`,
`master-data.article-commercial.write`, `master-data.article-unit-roles.write`, `master-data.article.read`,
`master-data.article.register`, `master-data.company-profile.read`, `master-data.partner.read`, `master-data.purchase-price.read`,
`procurement.purchase-order.draft.write`, `procurement.purchase-order.issue`, `procurement.purchase-order.read`,
`registry.working-time.read`, `registry.working-time.record`, `sales.calculation.read`, `sales.calculation.write`,
`sales.order.confirm`, `sales.order.draft.create`, `sales.order.read`, `sales.quotation.convert`, `sales.quotation.draft.write`,
`sales.quotation.issue`, `sales.quotation.read`, `sales.quotation.record-decision`

</details>

## Nights and weekends

The shop keeps the hours of NABS, so at night and at the weekend nothing moves. The button **Zeitraffer** shows the next working day at
ten minutes a second, framed and labelled as a preview. It is a copy that runs ahead ([preview.py](preview.py)): nothing of it is
booked, and new orders and deliveries of that day are missing. The shop itself goes on beside it.

## When something stops

- **NABS is away:** the shop goes on, reports wait in the journal, and the page says so. They go out in order once it is back.
- **The shop is killed:** start it again. State and reports are written in one transaction, and each report has an ID that follows
  from what it is about, so NABS books it once.
- **NABS refuses a report:** it is tried twelve times over some minutes, then put aside. The page says so in red from the third
  time on, and the log and the journal hold the reason. Put it right in NABS, then `python3 -m shop --journal shop.db --settled`
  lists what was refused and takes the warning away. In Docker:
  `docker compose -f compose.shop.yaml exec shop python -m shop --journal /state/shop.db --settled`.
- **"gleich" on the page** means pieces and work steps at the last comparison, with nothing refused or on its way. `shop.check`
  compares everything, times and shipments too.
- **Somebody reports by hand in NABS:** the shop does not overwrite it. The page counts it under differences.

## Test

```sh
python3 -m unittest shop.test_simulation   # without NABS: four weeks, the same after any restart
python3 -m shop.trouble trouble.db         # three weeks, 346 orders, killed every few seconds, NABS failing; about five minutes
python3 -m shop.check trouble.db           # compares every order, step, minute, piece, shipment and raw part with NABS
python3 -m shop.changes trouble.db         # people change the plan in NABS, the shop follows (needs sales.order.cancel too)
python3 -m shop.gaps                       # asks NABS for what is still missing
```

## Settings

`SHOP_LINKS` public address of NABS; without it the page has no links to orders · `SHOP_HOST` public name behind an HTTPS proxy · `SHOP_ZONE` time zone,
`Europe/Berlin` · `python3 -m shop --help`

Sources and licenses: [NOTICES.txt](NOTICES.txt), also at `/notices.txt` on the page.
