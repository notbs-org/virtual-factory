#!/usr/bin/env python3
"""Ten pieces are booked exactly once, whatever is restarted in between.

    python3 test_bridge.py          needs mosquitto and paho-mqtt

The line and NABS are small stand-ins here: the line follows line/plc/program.st, NABS the
contract of completeAssemblyOrder. The real ones are tried by hand, see README.md.
"""

import http.server
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import paho.mqtt.client as mqtt

HERE = pathlib.Path(__file__).parent
ORDER = "0b6f3c4e-8f57-4a43-9d6c-53c4d3a1c001"
NUMBER = "AO-00000007"


def free_port():
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return found.getsockname()[1]


class Nabs(http.server.ThreadingHTTPServer):
    """Answers like Manufacturing; `lose` drops that many answers after booking."""

    def __init__(self, quantity=10):
        super().__init__(("127.0.0.1", 0), Handler)
        self.quantity, self.commands, self.lose, self.refuse = quantity, {}, 0, None
        self.away = False
        self.token, self.lock = 0, threading.Lock()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def view(self):
        done = sum(self.commands.values())
        return {"id": ORDER, "assembly_order_number": NUMBER,
                "state": "open" if done < self.quantity else "completed",
                "quantity": {"value": str(self.quantity), "unit": "EA"},
                "completed": {"value": str(done), "unit": "EA"},
                "open": {"value": str(self.quantity - done), "unit": "EA"}}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        if self.headers["Authorization"] == f"Bearer {self.server.token}":
            return True
        self.answer(401, {})
        return False

    def do_GET(self):
        if self.allowed():
            self.answer(200, {"items": [self.server.view()], "next_after": None})

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        nabs = self.server
        with nabs.lock:
            if nabs.away:
                return self.answer(503, {})
            if self.path == "/token":
                nabs.token += 1
                return self.answer(200, {"access_token": str(nabs.token)})
            if not self.allowed():
                return None
            if nabs.refuse:
                return self.answer(409, nabs.refuse)
            asked = json.loads(body)
            command, quantity = asked["command_id"], int(asked["quantity"]["value"])
            known = nabs.commands.get(command)
            if known not in (None, quantity):
                return self.answer(409, {"detail": "already recorded with other facts"})
            if known is None:
                if quantity > int(nabs.view()["open"]["value"]):
                    return self.answer(409, {"detail": "more than is open"})
                nabs.commands[command] = quantity
            if nabs.lose:
                nabs.lose -= 1
                return self.connection.close()
            return self.answer(200 if known else 201, nabs.view())


class Line:
    """program.st with a part every 0.15 s, published like OIP does."""

    def __init__(self, port):
        self.port, self.made = port, 0
        self.lock = threading.Lock()
        self.reset()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self.connected
        self.client.on_message = self.written
        self.client.reconnect_delay_set(1, 1)
        self.client.connect_async("127.0.0.1", port)
        self.client.loop_start()
        self.working = True
        threading.Thread(target=self.work, daemon=True).start()

    def reset(self):
        self.job, self.target, self.good, self.running, self.hold = "", 0, 0, False, False

    def publish(self):
        state = ("held" if self.hold else "running") if self.running else "done" if self.job else "idle"
        self.client.publish("oip/tags/Report", f"{self.job};{self.good};{state}", retain=True)

    def connected(self, client, *_):
        client.subscribe("oip/set/#")
        with self.lock:
            self.publish()
        client.publish("oip/status", "running", retain=True)

    def written(self, _client, _data, message):
        order = message.payload.decode()
        with self.lock:
            if message.topic.endswith("/Hold"):
                self.hold = order == "true"
                return self.publish()
            if not self.running and order != self.job:
                self.job, self.target = order, int(order.split(";")[0])
                self.good, self.running = 0, True
                self.publish()

    def work(self):
        while self.working:
            time.sleep(0.15)
            with self.lock:
                if self.running and not self.hold:
                    self.good += 1
                    self.made += 1
                    self.running = self.good < self.target
                    self.publish()

    def restart(self):
        with self.lock:
            self.reset()
            self.publish()

    def stop(self):
        self.working = False
        self.client.loop_stop()


def mqtt_message(topic, text):
    message = mqtt.MQTTMessage(topic=topic.encode())
    message.payload = text.encode()
    return message


class Exactly(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        self.config = tempfile.NamedTemporaryFile("w", suffix=".conf")
        self.config.write(f"listener {self.port} 127.0.0.1\nallow_anonymous true\npersistence false\n")
        self.config.flush()
        self.addCleanup(self.config.close)
        self.start_broker()
        self.addCleanup(lambda: self.end(self.broker))
        self.nabs = Nabs()
        self.addCleanup(self.nabs.server_close)
        self.addCleanup(self.nabs.shutdown)
        self.line = Line(self.port)
        self.addCleanup(self.line.stop)

    def end(self, process):
        process.kill()
        process.wait()

    def start_broker(self):
        self.broker = subprocess.Popen(["mosquitto", "-c", self.config.name],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def bridge(self):
        url = f"http://127.0.0.1:{self.nabs.server_port}"
        process = subprocess.Popen(
            [sys.executable, "-u", HERE / "bridge.py", "7"], text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=os.environ | {"NABS_URL": url, "NABS_TOKEN_URL": url + "/token",
                              "NABS_CLIENT_ID": "test", "NABS_CLIENT_SECRET": "test",
                              "NABS_TENANT": "t", "NABS_ORGANIZATION": "o",
                              "MQTT_PORT": str(self.port)})
        self.addCleanup(process.stdout.close)
        self.addCleanup(lambda: self.end(process))
        return process

    def until(self, reached, seconds=20):
        deadline = time.monotonic() + seconds
        while not reached():
            self.assertLess(time.monotonic(), deadline, "it takes too long")
            time.sleep(0.02)

    def assertPaused(self):
        self.until(lambda: self.line.hold)
        made = self.line.made
        time.sleep(0.6)
        self.assertEqual(self.line.made, made)
        self.assertLess(made, 10)

    def finished(self, process, made=10):
        output, _ = process.communicate(timeout=40)
        self.assertEqual(process.returncode, 0, output)
        self.assertEqual(sum(self.nabs.commands.values()), 10, output)
        self.assertEqual(len(self.nabs.commands), 10, output)
        self.assertEqual(self.line.made, made, output)

    def test_undisturbed(self):
        self.finished(self.bridge())

    def test_bridge_is_killed(self):
        for booked in (2, 5):
            process = self.bridge()
            self.until(lambda: len(self.nabs.commands) >= booked)
            process.send_signal(signal.SIGKILL)
            process.wait()
            time.sleep(0.4)
        self.finished(self.bridge())

    def test_line_pauses_without_the_bridge(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        self.end(process)
        self.assertPaused()
        self.finished(self.bridge())

    def test_bridge_is_away_until_the_line_is_done(self):
        """Broker and bridge are gone together, so nothing can pause the line."""
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        self.end(self.broker)
        self.end(process)
        self.until(lambda: self.line.good == 10)
        self.start_broker()
        self.finished(self.bridge())

    def test_line_pauses_while_nabs_is_away(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 3)
        self.nabs.away = True
        self.assertPaused()
        self.nabs.away = False
        self.finished(process)

    def test_broker_restarts(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 3)
        self.end(self.broker)
        time.sleep(0.5)
        self.start_broker()
        self.finished(process)

    def test_answers_and_tokens_are_lost(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 3)
        with self.nabs.lock:
            self.nabs.lose, self.nabs.token = 2, 90
        self.finished(process)

    def test_line_restarts(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 4)
        self.line.restart()
        output, _ = process.communicate(timeout=20)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("restarted", output)
        booked, lost = len(self.nabs.commands), self.line.made
        self.finished(self.bridge(), made=lost + 10 - booked)

    def test_missing_parts_stop_it(self):
        self.nabs.refuse = {"detail": "Not enough components reserved for 1 pieces: missing 2 SPR-1",
                            "missing": [{"sku": "SPR-1", "quantity": {"value": "2", "unit": "EA"}}]}
        output, _ = self.bridge().communicate(timeout=20)
        self.assertIn("missing 2 SPR-1", output)
        self.assertEqual(self.nabs.commands, {})
        self.assertPaused()
        self.nabs.refuse = None
        self.finished(self.bridge())

    def test_another_order_leaves_the_line_alone(self):
        self.line.written(None, None, mqtt_message("oip/set/Order", "50;AO-00000001;0"))
        output, _ = self.bridge().communicate(timeout=20)
        self.assertIn("busy with 50;AO-00000001;0", output)
        self.assertFalse(self.line.hold)
        self.line.hold = True
        with self.line.lock:
            self.line.publish()
        output, _ = self.bridge().communicate(timeout=20)
        self.assertIn("unfinished pieces of 50;AO-00000001;0", output)
        self.assertTrue(self.line.hold)

    def test_pieces_reported_by_hand_stop_it(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        with self.nabs.lock:
            self.nabs.commands["by-hand"] = 5
        output, _ = process.communicate(timeout=20)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("by hand", output)
        self.assertPaused()


if __name__ == "__main__":
    unittest.main()
