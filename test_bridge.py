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
from decimal import Decimal

import paho.mqtt.client as mqtt

import bridge

HERE = pathlib.Path(__file__).parent
ORDER = "0b6f3c4e-8f57-4a43-9d6c-53c4d3a1c001"
SALES = "0b6f3c4e-8f57-4a43-9d6c-53c4d3a1c002"
NUMBER = "AO-00000007"
SILENCE = 2  # seconds without a renewal until the line pauses; 5 in program.st


def free_port():
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return found.getsockname()[1]


class Nabs(http.server.ThreadingHTTPServer):
    """Answers like Manufacturing; `lose` drops that many answers after booking."""

    def __init__(self, quantity=10):
        super().__init__(("127.0.0.1", 0), Handler)
        self.quantity, self.commands, self.lose = quantity, {}, 0
        self.attempts = []
        self.fill_before_next = False
        self.take_backs = []
        self.supply = quantity  # the pieces there are parts for, two springs each
        self.cable = Decimal(100)  # metres, 2.345 for each piece
        self.away = False
        self.wanted, self.status = quantity, "confirmed"
        self.token, self.lock = 0, threading.Lock()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def view(self):
        done = sum(self.commands.values()) - len(self.take_backs)
        cancelled = self.status == "cancelled"
        return {"id": ORDER, "assembly_order_number": NUMBER, "take_backs": self.take_backs,
                "state": "cancelled" if cancelled else "open" if done < self.quantity else "completed",
                "sales_order_id": SALES, "sales_order_number": "SO-00000003", "line_id": "line",
                "components": [{"sku": "SPR-1", "name": "Feder"}, {"sku": "CBL-1", "name": "Kabel"}],
                "completions": [{"command_id": command, "quantity": {"value": str(count), "unit": "EA"}}
                                for command, count in self.commands.items()],
                "quantity": {"value": str(self.quantity), "unit": "EA"},
                "completed": {"value": str(done), "unit": "EA"},
                "open": {"value": str(0 if cancelled else self.quantity - done), "unit": "EA"}}

    def stock(self):
        done = sum(self.commands.values())
        supply = min(self.supply, self.quantity)
        return {"components": [{"sku": "SPR-1", "per_unit": {"value": "2", "unit": "EA"},
                                "reserved": {"value": str(2 * max(0, supply - done)), "unit": "EA"},
                                "outstanding": {"value": str(2 * (self.quantity - max(supply, done))), "unit": "EA"}},
                               {"sku": "CBL-1", "per_unit": {"value": "2.345", "unit": "M"},
                                "reserved": {"value": str(self.cable - done * Decimal("2.345")), "unit": "M"},
                                "outstanding": {"value": str(max(0, (self.quantity * Decimal("2.345") - self.cable)
                                                                 .normalize())), "unit": "M"}}]}

    def sales(self):
        return {"id": SALES, "order_number": "SO-00000003", "status": self.status,
                "lines": [{"id": "line", "quantity": {"value": str(self.wanted), "unit": "EA"}}]}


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
        with self.server.lock:
            if self.server.away:
                return self.answer(503, {})
            if not self.allowed():
                return None
            if self.path == f"/v1/sales/orders/{SALES}":
                return self.answer(200, self.server.sales())
            if self.path == f"/v1/manufacturing/assembly-orders/{ORDER}":
                return self.answer(200, self.server.view())
            if self.path == f"/v1/inventory/assembly-orders/{ORDER}":
                return self.answer(200, self.server.stock())
            return self.answer(200, {"items": [self.server.view()], "next_after": None})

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
            asked = json.loads(body)
            command, quantity = asked["command_id"], int(asked["quantity"]["value"])
            nabs.attempts.append(command)
            if nabs.fill_before_next:
                nabs.fill_before_next = False
                nabs.commands["by-hand"] = nabs.quantity - sum(nabs.commands.values())
            known = nabs.commands.get(command)
            if known not in (None, quantity):
                return self.answer(409, {"detail": "already recorded with other facts"})
            if known is None:
                if quantity > int(nabs.view()["open"]["value"]):
                    return self.answer(409, {"detail": "more than is open"})
                if sum(nabs.commands.values()) >= nabs.supply:
                    return self.answer(409, {"detail": "Not enough components reserved for 1 pieces"})
                nabs.commands[command] = quantity
            if nabs.lose:
                nabs.lose -= 1
                return self.connection.close()
            return self.answer(200 if known else 201, nabs.view())


class Line:
    """program.st with a part every 0.6 s, published like OIP does."""

    def __init__(self, port):
        self.port, self.made, self.pace = port, 0, 0.6
        self.lock = threading.Lock()
        self.reset()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self.connected
        self.client.on_message = self.written
        self.client.will_set("oip/status", "offline", retain=True)
        self.client.reconnect_delay_set(1, 1)
        self.client.connect_async("127.0.0.1", port)
        self.client.loop_start()
        self.working = True
        threading.Thread(target=self.work, daemon=True).start()

    def reset(self):
        self.job, self.target, self.good, self.running = "", 0, 0, False
        self.release, self.renewed = 0, 0.0

    @property
    def held(self):
        return not self.release or time.monotonic() - self.renewed > SILENCE

    def publish(self):
        state = ("held" if self.held else "running") if self.running else "done" if self.job else "idle"
        self.client.publish("oip/tags/Report", f"{self.job};{self.good};{state}", retain=True)

    def connected(self, client, *_):
        client.subscribe("oip/set/#")
        with self.lock:
            self.publish()
        client.publish("oip/status", "running", retain=True)

    def written(self, _client, _data, message):
        order = message.payload.decode()
        with self.lock:
            if message.topic.endswith("/Release"):
                if int(order) != self.release:
                    self.release, self.renewed = int(order), time.monotonic()
                return self.publish()
            if not self.running and order != self.job:
                self.job, self.target = order, int(order.split(";")[0])
                self.good, self.running = 0, True
                self.publish()

    def work(self):
        while self.working:
            time.sleep(self.pace)
            with self.lock:
                if self.running and self.held:
                    self.publish()
                elif self.running:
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

    def bridge(self, *arguments):
        url = f"http://127.0.0.1:{self.nabs.server_port}"
        process = subprocess.Popen(
            [sys.executable, "-u", HERE / "bridge.py", "7", *arguments], text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=os.environ | {"NABS_URL": url, "NABS_TOKEN_URL": url + "/token",
                              "NABS_CLIENT_ID": "test", "NABS_CLIENT_SECRET": "test",
                              "NABS_TENANT": "t", "NABS_ORGANIZATION": "o",
                              "MQTT_PORT": str(self.port), "MQTT_TOPIC": "oip"})
        self.addCleanup(process.stdout.close)
        self.addCleanup(lambda: self.end(process))
        return process

    def until(self, reached, seconds=20):
        deadline = time.monotonic() + seconds
        while not reached():
            self.assertLess(time.monotonic(), deadline, "it takes too long")
            time.sleep(0.02)

    def assertPaused(self):
        self.until(lambda: self.line.held)
        made = self.line.made
        time.sleep(0.6)
        self.assertEqual(self.line.made, made)
        self.assertLess(made, self.nabs.quantity)

    def stopped(self, process):
        """It ended for a person to decide, the line stands; what it said."""
        output, _ = process.communicate(timeout=25)
        self.assertNotEqual(process.returncode, 0, output)
        self.assertPaused()
        self.assertNotRegex(output, r"Traceback|Errno|\b[45]\d\d\b")
        return output

    def finished(self, process, made=10):
        output, _ = process.communicate(timeout=40)
        self.assertEqual(process.returncode, 0, output)
        self.assertEqual(sum(self.nabs.commands.values()), 10, output)
        self.assertEqual(len(self.nabs.commands), 10, output)
        self.assertEqual(self.line.made, made, output)
        return output

    def test_undisturbed(self):
        self.assertNotIn("Linie leeren", self.finished(self.bridge()))

    def test_returned_piece_does_not_reuse_the_original_booking(self):
        order = self.nabs.view()
        first = bridge.command(order, 1, "oip")
        self.nabs.commands[first] = 1
        self.nabs.take_backs.append({"completion_id": first, "quantity": {"value": "1", "unit": "EA"}})
        self.assertIn("zurückgenommen", self.stopped(self.bridge()))
        self.assertEqual(self.nabs.attempts, [])
        self.assertEqual(self.line.made, 0)

    def test_command_is_specific_to_a_line_and_survives_restarting_the_bridge(self):
        order = self.nabs.view()
        first = bridge.command(order, 1, "oip")
        self.assertNotEqual(first, bridge.command(order, 1, "second"))
        self.nabs.lose = 1
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) == 1)
        self.end(process)
        self.finished(self.bridge())
        self.assertEqual(self.nabs.attempts[0], first)
        self.assertEqual(list(self.nabs.commands), [bridge.command(order, i, "oip") for i in range(1, 11)])

    def test_another_line_reporting_the_same_piece_stops_ours(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        with self.nabs.lock:
            other = bridge.command(self.nabs.view(), 1, "second")
            self.assertNotIn(other, self.nabs.commands)
            self.nabs.commands[other] = 1
        self.assertIn("von Hand oder von einer anderen Linie", self.stopped(process))
        self.assertEqual(self.line.release, 0)
        self.assertEqual(sum(self.nabs.commands.values()), self.line.made + 1)

    def test_full_order_refuses_a_piece_and_reports_the_unbooked_count(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        with self.nabs.lock:
            booked = len(self.nabs.commands)
            self.nabs.fill_before_next = True
        output = self.stopped(process)
        self.assertIn("schon voll", output)
        self.assertIn("von Hand oder von einer anderen Linie", output)
        self.assertEqual(self.line.release, 0)
        self.assertEqual(self.line.made - booked, 1)
        self.assertIn("Von der Linie noch nicht in NABS gebucht: 1.", output)
        self.assertEqual(len(self.nabs.attempts), booked + 1)

    def test_lowering_the_order_stops_the_unfinished_job_immediately(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 3)
        with self.nabs.lock:
            self.nabs.quantity = 5
        self.until(lambda: len(self.nabs.commands) == 5)
        self.until(lambda: self.line.release == 0, seconds=0.5)
        output, _ = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 0, output)
        self.assertIn("Linie leeren", output)
        self.assertEqual((self.line.made, self.line.target, self.line.running), (5, 10, True))
        self.assertTrue(self.line.held)
        again, _ = self.bridge().communicate(timeout=5)
        self.assertIn("Linie leeren", again)
        self.assertEqual(len(self.nabs.attempts), 5)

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

    def test_line_pauses_while_nabs_is_away(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 3)
        self.nabs.away = True
        self.assertPaused()
        time.sleep(3)
        self.nabs.away = False
        output = self.finished(process)
        self.assertEqual(output.count("NABS ist nicht erreichbar"), 1, output)
        self.assertEqual(output.count("NABS ist wieder da"), 1, output)

    def test_line_pauses_while_the_broker_is_away(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 1)
        self.nabs.quantity = 60  # so that the line cannot finish before it notices
        self.line.target = 60
        self.end(self.broker)
        self.assertPaused()
        made = self.line.made
        self.start_broker()
        self.until(lambda: self.line.made > made)
        self.until(lambda: len(self.nabs.commands) > made)
        self.end(process)
        output = process.stdout.read()
        self.assertEqual(output.count("Der Broker"), 1, output)
        self.assertNotIn("Linie ist aus", output)

    def test_line_is_off(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 1)
        self.line.client.publish("oip/status", "offline", retain=True)
        time.sleep(4)
        self.end(process)
        output = process.stdout.read()
        self.assertEqual(output.count("Die Linie ist aus"), 1, output)
        self.assertNotIn("Der Broker", output)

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
        self.assertIn("Zähler verloren", output)
        booked, lost = len(self.nabs.commands), self.line.made
        self.finished(self.bridge(), made=lost + 10 - booked)

    def test_makes_only_what_there_are_parts_for(self):
        self.nabs.supply = 4
        output = self.stopped(self.bridge())
        self.assertIn("Teile sind für 4 von 10 Stück da", output)
        self.assertIn("Für die übrigen 6 Stück fehlen Teile: 12 × Feder (SPR-1)", output)
        self.assertEqual((self.line.made, len(self.nabs.commands)), (4, 4))
        self.nabs.supply = 10
        self.finished(self.bridge())

    def test_measured_parts(self):
        self.nabs.cable = Decimal("9.379")  # a millimetre short of the fourth piece
        output = self.stopped(self.bridge())
        self.assertIn("fehlen Teile: 14,071 m Kabel (CBL-1)", output)
        self.assertEqual((self.line.made, len(self.nabs.commands)), (3, 3))
        self.nabs.cable = Decimal("23.45")
        self.finished(self.bridge())

    def test_goes_on_when_parts_arrive_in_time(self):
        self.nabs.supply = 4
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        self.nabs.supply = 10
        self.finished(process)

    def test_does_not_start_without_parts(self):
        self.nabs.supply = 0
        self.assertIn("20 × Feder (SPR-1)", self.stopped(self.bridge()))
        self.assertEqual(self.line.made, 0)

    def test_parts_are_taken_away_meanwhile(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        self.nabs.supply = 2
        self.assertIn("fehlen Teile", self.stopped(process))
        # A piece the line made nevertheless is named, also after a restart.
        if self.line.made > 2:
            self.assertIn("noch nicht in NABS gebucht: 1", self.stopped(self.bridge()))
        self.nabs.supply = 10
        self.finished(self.bridge())

    def test_another_order_leaves_the_line_alone(self):
        self.line.written(None, None, mqtt_message("oip/set/Order", "50;AO-00000001;0"))
        self.line.written(None, None, mqtt_message("oip/set/Release", "99"))
        for _ in range(2):  # running, then paused
            output, _ = self.bridge().communicate(timeout=20)
            self.assertIn("ein anderer Auftrag (AO-00000001)", output)
            self.assertEqual(self.line.release, 99)
            self.until(lambda: self.line.held)

    def test_a_piece_reported_by_hand_is_not_taken_for_one_of_the_line(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        with self.nabs.lock:
            self.nabs.commands["by-hand"] = 1
        self.assertIn("1 Stück von Hand", self.stopped(process))
        made, booked = self.line.made, dict(self.nabs.commands)
        output = self.stopped(self.bridge())  # started again without a decision
        self.assertIn("1 Stück von Hand", output)
        self.assertEqual((self.line.made, self.nabs.commands), (made, booked))
        self.assertIn(f"NABS hat {len(booked)} Stück, die Linie {made}", output)
        self.assertNotIn("antwortet nicht", output)
        self.line.restart()  # counted, and the line cleared
        self.finished(self.bridge(), made=made + 10 - len(booked))

    def test_customer_order_is_cancelled(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        self.nabs.status = "cancelled"
        self.assertIn("SO-00000003 ist storniert", self.stopped(process))

    def test_customer_order_changes(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        self.nabs.wanted = 8
        self.assertIn("von 10 auf 8 Stück geändert", self.stopped(process))
        self.assertIn("braucht nur 8 Stück", self.stopped(self.bridge()))
        self.finished(self.bridge("--anyway"))

    def test_customer_order_grows(self):
        process = self.bridge()
        self.until(lambda: len(self.nabs.commands) >= 2)
        self.nabs.wanted = 12
        self.assertIn("von 10 auf 12 Stück geändert", self.stopped(process))
        self.finished(self.bridge())


if __name__ == "__main__":
    unittest.main()
