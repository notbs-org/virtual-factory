# Virtual Factory

An experiment: a simulated production line makes the pieces of an assembly order in
[Not Another Business System](https://github.com/notbs-org/core) and reports each good piece back.

The line runs in the browser in the [Open Industry Project](https://www.openindustryproject.org/)
simulator. This is an independent demonstration, not affiliated with or endorsed by that project.

![Left: the assembly order in NABS with its finished pieces. Right: the simulated cell, where two robots fit parts to carriers on the conveyor.](screenshot.jpg)

*Synthetic data; both sides show the same running order.*

```
NABS  <-- HTTPS -->  bridge.py  <-- MQTT -->  simulated line and PLC
```

The line is an assembly cell. A carrier passes two stations; at each, a robot takes a part from its
feeder and fits it. The counting eye at the end counts the finished unit. It makes about one unit
every nine seconds.

A person starts the bridge with the number of an assembly order. The bridge gives the line the open
quantity, the line counts good parts, and the bridge books each one as a finished piece. Neither
system is changed; without this repository, nothing of it shows.

## Try it

You need Docker, Python 3.10 or newer, and a NABS installation with **synthetic data** and an open
assembly order whose components are reserved. Use a test company: finished pieces are booked for real.

1. In NABS, create a role with `manufacturing.assembly-order.read`,
   `manufacturing.assembly-order.complete`, `inventory.reservation.read` and
   `master-data.article.read`, and an API access with it ([how](https://github.com/notbs-org/core/blob/main/docs/api-access.md)).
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

- **Bridge:** the line pauses. Start the bridge again with the same order and it goes on. A piece is
  one command with a fixed ID, so it is booked once.
- **Broker:** nothing can reach the line, so it goes on. The bridge catches up when the broker is back.
- **NABS:** the line pauses and the bridge repeats the same command until NABS is back. Both then go on.
- **Line (Stop and Play):** its count is gone, and the bridge ends. Start it again; the line makes the
  pieces NABS still has open.
- **A missing component, pieces reported by hand, or a cancelled order:** the bridge ends, says
  so and pauses the line. It notices when it books the next piece, so one more is finished by then.
  Start it again with the same order to go on. After a cancelled order, clear the line with Stop and Play.

[Five tests against a real installation](docs/test-report-2026-12-28.md) show what held and what did
not before the line could be paused.

## The line's variables

| Variable | Direction | Meaning |
|---|---|---|
| `Order` | to the line | `<parts to make>;<assembly order>;<pieces finished before>`; the same one again changes nothing |
| `Hold` | to the line | `true` pauses the job, `false` lets it go on |
| `Report` | from the line | `<order>;<good parts>;<idle\|running\|held\|done>` |

A real PLC that offers these three variables can take the simulator's place. Its safety functions stay
in the PLC; `Hold` is not one of them. The broker here has no login and listens on this computer only: do not expose it.

## Check

```sh
python3 test_bridge.py     # needs mosquitto and paho-mqtt
```

The line's own tests in `line/tests` run in the simulator.

[Apache-2.0](LICENSE)
