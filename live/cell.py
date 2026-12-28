"""Run the repository's line in OIP Core. Only the two PLC inputs come from MQTT."""
import base64
import json
import queue
import re
import select
import struct
import subprocess
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt

LINE = Path(__file__).resolve().parents[1] / "line"
HZ = 60
STEPS = 6


def unpack(frame, key, kind="f"):
    data = base64.b64decode(frame[key]["base64"], validate=True)
    return struct.unpack(f"<{len(data) // 4}{kind}", data)


def view(frame):
    """Keep cargo identities stable even when OIP changes the row order."""
    ids = unpack(frame, "ids", "I")
    positions, quats = unpack(frame, "positions"), unpack(frame, "quats")
    sizes, colors = unpack(frame, "halfExtents"), unpack(frame, "colors")
    boxes = []
    for i, ident in enumerate(ids):
        x, q = 3*i, 4*i
        values = positions[x:x+3] + quats[q:q+4] + sizes[x:x+3] + colors[x:x+3]
        boxes.append([ident, *(round(n, 5) for n in values)])
    return {"boxes": boxes, "joints": frame["joints"],
            "runningLight": frame["lamps"]["light"]["seg1"],
            "waitingLight": frame["lamps"]["light"]["seg2"],
            "eyes": {k: v["led"] for k, v in frame["lamps"].items() if "led" in v},
            "belts": {k: round(v["travel"], 4) for k, v in frame["conveyorMotion"].items()}}


class Core:
    """The CLI accepts one JSON request per line. Its process gets no NABS credentials."""
    def __init__(self):
        self.proc = subprocess.Popen(
            ["node", "scripts/core.mjs", str(LINE)], cwd="/oip",
            env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def reply(self):
        if not select.select([self.proc.stdout], [], [], 20)[0]:
            raise TimeoutError("OIP Core")
        response = json.loads(self.proc.stdout.readline())
        if not response["ok"]:
            raise RuntimeError(response["error"]["code"])
        return response["value"]

    def request(self, op, **args):
        msg = dict(op=op, session=self.session, **args)
        if op != "start":
            msg["run"] = self.run
        self.proc.stdin.write(json.dumps(msg).encode() + b"\n")
        self.proc.stdin.flush()
        return self.reply()

    def start(self):
        project = self.reply()
        if project.get("repairs"):
            raise RuntimeError("Project needs repair")
        self.session = project["session"]
        self.run = self.request("start")["run"]

    def tick(self, inputs):
        if inputs:
            self.request("input", input={"type": "writePlcVars", "values": inputs})
        state = self.request("step", steps=STEPS, tags=["Report"])
        if state["hz"] != HZ:
            raise RuntimeError("Unexpected clock")
        return state["tags"]["Report"], view(self.request("frame")), state["step"]

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()


class Cell:
    def __init__(self, host, topic, number, publish):
        self.host, self.topic, self.number, self.publish = host, topic, number, publish
        self.inputs = queue.SimpleQueue()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self.connected
        self.client.on_message = self.receive
        self.client.will_set(topic + "/status", "offline", retain=True)
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.last = 0

    def connected(self, client, _, flags, reason, properties):
        if not reason.is_failure:
            client.subscribe(self.topic + "/set/+")

    def receive(self, client, _, message):
        name = message.topic.rsplit("/", 1)[-1]
        text = message.payload.decode("ascii", errors="replace")
        if name == "Order" and self.number and re.fullmatch(r"[1-9]\d*;" + re.escape(self.number) + r";\d+", text):
            self.inputs.put((name, text))
        elif name == "Release" and re.fullmatch(r"\d{1,9}", text):
            self.inputs.put((name, int(text)))

    def work(self):
        core = Core()
        try:
            core.start()
            self.client.connect(self.host, 1883, keepalive=15)
            self.client.loop_start()
            deadline = time.monotonic()
            while not self.stop.is_set():
                values = {}
                while not self.inputs.empty():
                    name, value = self.inputs.get()
                    values[name] = value
                report, frame, step = core.tick(values)
                self.last = time.monotonic()
                if self.client.is_connected():
                    self.client.publish(self.topic + "/status", "running")
                    self.client.publish(self.topic + "/tags/Report", report)
                    self.ready.set()
                self.publish(report, frame, step / HZ)
                # Never rush through an outage. The PLC watchdog runs on simulation time.
                deadline = max(deadline + STEPS / HZ, self.last)
                self.stop.wait(max(0, deadline - time.monotonic()))
        finally:
            self.client.disconnect()
            self.client.loop_stop()
            core.close()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=25)
