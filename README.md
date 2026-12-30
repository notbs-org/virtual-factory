# Virtual Factory

An experiment: a simulated production line makes the pieces of an assembly order in
[Not Another Business System](https://github.com/notbs-org/core) and reports each good piece back.

The line runs in the [Open Industry Project](https://www.openindustryproject.org/) simulator,
in its editor or through its headless Core API. This is an independent demonstration,
not affiliated with or endorsed by that project.

[![Video. Left: the assembly order in NABS with its finished pieces. Right: the simulated cell, where two robots fit parts to carriers on the conveyor.](screenshot.jpg)](video.mp4)

*[Watch the video](video.mp4) (73 seconds): an order for six pieces from start to finish. Synthetic data; the right
side is the simulator's replay of the same run.*

```
NABS  <-- HTTPS -->  bridge.py  <-- MQTT -->  simulated line and PLC
```

The line is an assembly cell. A carrier passes two stations; at each, a robot takes a part from its
feeder and fits it. The counting eye at the end counts the finished unit. It makes about one unit
every nine seconds.

A person starts the bridge with the number of an assembly order. The bridge gives the line the open
quantity, the line counts good parts, and the bridge books each one as a finished piece. Neither
system is changed; without this repository, nothing of it shows.

A second test has a whole job shop, 29 machines and 7 benches in 3D, that reports each step to NABS:
[video](docs/hall-live.mp4), [how](tests/README.md#the-workshop-in-3d).

**[The workshop that never stops](shop/README.md)** is the same job shop as a permanent simulation: orders, material, shifts,
breakdowns, scrap and shipping, in step with a NABS test company, with the hall as a web page.

## Watch the cell live

With Docker Compose and a WebGL 2 browser:

```sh
docker compose -f compose.live.yaml up -d --build
```

Open [the split screen](http://127.0.0.1:8090/) and press **Produktion starten**.
The robots, PLC, counting eye, MQTT and bridge run live. The example order and its
stock are in memory. All tabs share one run. [Using a NABS test company, stopping
the demo and licenses](docs/live.md).

## Run with the OIP editor and NABS

You need Docker, Python 3.10 or newer, and a NABS installation with **synthetic data** and an open
assembly order whose components are reserved. Use a test company: finished pieces are booked for real.

**Before upgrading from order-only command IDs**, finish all running jobs with the old bridge.
Switching IDs mid-job can book pieces twice. Give each line its own `MQTT_TOPIC` (default `oip`)
and keep that name across restarts. Set the same topic in the simulator.

1. In NABS, create a role with `manufacturing.assembly-order.read`,
   `manufacturing.assembly-order.complete`, `inventory.reservation.read`,
   `master-data.article.read` and `sales.order.read`, and an API access with it ([how](https://github.com/notbs-org/core/blob/main/docs/api-access.md)).
   Copy `.env.example` to `.env` and fill it in.
2. Start the broker and prepare the bridge and the line:

   ```sh
   docker compose up -d
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   (cd line && python3 -m zipfile -c ../line.oip project.json scene.json plc tests)
   ```
3. Open the [simulator](https://www.openindustryproject.org/app/) and import `line.oip` with
   *Project → Import Project*. Under *Simulation → Controller Properties → MQTT publisher*, set the
   broker to `ws://127.0.0.1:9001`, keep the topic `oip` and tick the box. Press **Play** and keep
   the tab visible: a hidden tab pauses the line.
4. Start the order:

   ```sh
   set -a; . ./.env; set +a
   .venv/bin/python bridge.py AO-00000007
   ```

The order in NABS now goes from 0 to its full quantity. For an installation with its own
certificate, set `SSL_CERT_FILE` to its `ca.pem`.

## When something stops

The line runs only while the bridge renews its release, once a second. Without it the line pauses by
itself after 5 seconds and keeps its job and count. The bridge prints, in German, what happened and
what to do.

- **NABS or the broker is away:** the line pauses. Both go on by themselves when it is back.
- **The bridge ends or crashes:** the line pauses. Start the bridge again with the same order and
  topic. The order ID, topic and piece number determine the command ID, so retries book a piece once.
- **A component is missing:** the line makes only the pieces there are reserved parts for. Then the bridge
  names what is missing and ends. Receive the goods and start again; if they came in time, it goes on by itself.
- **Somebody reported pieces by hand or on another line:** the bridge pauses the line. Compare
  the counts on all lines with NABS. If the order is full, the bridge reports how many pieces it
  could not book. Resolve discrepancies in the office, clear the lines with Stop and Play and
  restart on one line if pieces remain open.
- **The office reduced the assembly quantity:** when NABS is finished but the line still has its
  original job, the bridge withdraws the release. Clear the line with Stop and Play before the next order.
- **A completion was taken back:** the original booking remains on file. The bridge stops for
  manual reconciliation and leaves further bookings on this order to the office.
- **The customer order was cancelled or its quantity changed:** the bridge notices within seconds, gives
  both numbers and ends. If fewer pieces are wanted than planned, only `bridge.py AO-… --anyway` goes on.
- **The line was cleared (Stop and Play) during an order:** its count is gone, and the bridge ends.
  Count, then start again.

A unit already at the counting eye may still be counted after the pause. The bridge says so if it is
not booked. It never changes an order in NABS.

The [test report](docs/test-report-2026-12-28.md) shows each case with a real installation.

## The line's variables

| Variable | Direction | Meaning |
|---|---|---|
| `Order` | to the line | `<parts to make>;<assembly order>;<pieces finished before>`; the same one again changes nothing |
| `Release` | to the line | a number that changes at least every 5 seconds lets the line run; `0`, or no change, pauses it |
| `Report` | from the line | `<order>;<good parts>;<idle\|running\|held\|done>` |

A real PLC that offers these three variables can take the simulator's place. Its safety functions stay
in the PLC; `Release` is not one of
them. The broker here has no login and listens on this computer only: do not expose it.

## Check

```sh
python3 test_bridge.py     # needs mosquitto and paho-mqtt
python3 test_live.py       # split-screen controls and example order; needs paho-mqtt
```

The line's own tests in `line/tests` run in the simulator.

[Apache-2.0](LICENSE)
