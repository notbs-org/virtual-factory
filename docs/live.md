# Live split screen

Run the [example](../README.md#watch-the-cell-live) first. The first build needs access to
GitHub, npm, PyPI and the container and Alpine registries. The browser then loads everything
from the local service. Set `FACTORY_PORT` if port 8090 is in use. Stop it with:

```sh
docker compose -f compose.live.yaml down
```

## What runs where

The editor and split screen share [`line/`](../line/) and [`bridge.py`](../bridge.py).
OIP Core runs the project and its PLC at 60 simulation steps per second. The adapter passes
`Order` and `Release` to the PLC and publishes `Report` to the bridge over a dedicated
Mosquitto network. The browser receives snapshots over server-sent events at up to 10 Hz.
It draws the robot joints, workpieces, sensor LEDs and belt travel with Three.js. The
conveyors, fence and lights are simplified. Orbit and zoom are local to each viewer.
Closing a tab leaves the simulation running. Refreshing shows its current state.

The compact order panel shows reported pieces and component quantities. The example uses
an in-memory order for six BG-4004 units. A new run gets a fresh order and a fresh cell.
The example does not call NABS, even when a `.env` file is present.

## Connect one existing assembly order

**Confirming the number in the terminal makes real stock movements.** Use only a
disposable company with synthetic data, an open assembly order, reserved parts and
the five permissions listed in the [editor instructions](../README.md#run-with-the-oip-editor-and-nabs).
Ensure that no other bridge or operator is working on this order. Check the target company
and both HTTPS URLs before starting. The container needs to reach them and trust their
certificates. Keep the six settings from [`.env.example`](../.env.example) in a private
file outside the checkout. Use a recent Compose version with `run --env-from-file`.

Stop the example. Replace the sample number below with the actual assembly order number:

```sh
docker compose -f compose.live.yaml build factory
docker compose -f compose.live.yaml run --rm --service-ports \
  --env-from-file "$HOME/.config/virtual-factory/company.env" \
  factory python -m live.server --order AO-00000007
```

Open the same local address. Enter the number in the terminal to start, or press Enter
without a number to cancel. The browser has no start control in this mode. The server
uses the existing bridge's OAuth client, checks and per-piece command IDs. It reads
reserved and consumed quantities from Inventory. It never creates or resets orders.
After completion, use Ctrl+C to exit and `docker compose -f compose.live.yaml down`
to stop the broker. The simulation state is ephemeral. After an interruption check
the counter against NABS and reconcile any discrepancy before starting again.

Keep connected orders local and use an SSH tunnel for remote viewing. The broker trusts
its isolated network. Do not publish it, attach untrusted containers or expose the Python
HTTP server directly to the Internet. Use separate Compose projects, credentials and
companies for a demonstration and integration tests.

## Hosting the in-memory example

Only behind an HTTPS reverse proxy, start the container with
`python -m live.server --example-host factory.example.org`, replacing the hostname
with your own. The server continuously runs six-piece examples, including when nobody
is watching. After each order the last carrier leaves the line and a new order starts.
Every viewer shares the same run and controls only their own camera. The cell restarts
after 60 orders to bound its history. This option excludes `--order`. Supply no ERP credentials. Give the
proxy access to port 8090 on a private network and keep MQTT on a second internal
network. Preserve `Host`, disable buffering on `/events`, limit concurrent streams and
allow only GET and HEAD. The server rejects `POST /start` in this mode. The regular
Compose file remains local with a manual start button.

## Sources and licenses

The [Dockerfile](../live/Dockerfile) pins the sources. The web server exposes the
following notices in the footer. Keep them with any redistributed copies.

* Virtual Factory: [Apache-2.0](../LICENSE). The unmodified NABS dark lockup and favicon
  come from the [organization's brand kit](https://github.com/notbs-org/.github/tree/d80a8640fce71ab2bfe92b469b6a2c8fe22e1ed5/brand)
  ([Apache-2.0](https://github.com/notbs-org/.github/blob/d80a8640fce71ab2bfe92b469b6a2c8fe22e1ed5/LICENSE)).
* Open Industry Project: Copyright (c) 2024-present, Automation Standard LLC and Contributors.
  [MIT](https://github.com/Open-Industry-Project/Open-Industry-Project/blob/70d2886f69573cc43e75b24c822a71fade9687b8/LICENSE).
  The build includes the Core runtime and its upstream notices. The browser uses
  `SixAxisRobot.glb`, `sixaxis/BaseColor.webp` and `examples/parts/six-axis-robot/rig.json`.
  See [upstream media and example terms](https://github.com/Open-Industry-Project/Open-Industry-Project/blob/70d2886f69573cc43e75b24c822a71fade9687b8/THIRD_PARTY_NOTICES.md#3d-models-textures-and-other-media).
* Three.js 0.188.0 and its loaders, utilities and controls: [MIT](https://github.com/mrdoob/three.js/blob/r188/LICENSE).
  Original license texts are served at `/license.txt`, `/oip-license.txt`,
  `/oip-notices.txt` and `/three-license.txt`. Dependencies in the build retain their
  own licenses. Review the full dependency set before distributing container images.
