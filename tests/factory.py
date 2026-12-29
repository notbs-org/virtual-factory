"""What the tests need around bridge.py: the office's side of NABS, the lines and the comparison.

Everything here talks to the published API and to the broker, as any client would.
"""

import datetime
import json
import os
import pathlib
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from decimal import Decimal

import paho.mqtt.client as mqtt

HERE = pathlib.Path(__file__).parent


def log(*text):
    print(datetime.datetime.now().strftime("%H:%M:%S"), *text, flush=True)


def ea(quantity):
    return {"value": str(quantity), "unit": "EA"}


class Office:
    """People in the office: they sell, order assembly, change orders and count stock."""

    made = []  # assembly orders of this test

    def __init__(self, env=os.environ):
        self.env, self.token, self.until = env, None, 0

    @classmethod
    def leave(cls):
        """Lower what is still open to what is finished, or it would take the parts of the next test."""
        office = cls()
        for order in cls.made:
            now = office.assembly(order)
            if now["state"] == "open":
                # Refused if a taken-back piece keeps its product file; that order stays open.
                office.ask("PUT", f"/manufacturing/assembly-orders/{order['id']}/quantity", {"quantity": now["completed"]})

    def _open(self, url, data, headers, method):
        request = urllib.request.Request(url, data, headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode(errors="replace")

    def ask(self, method, path, body=None):
        if time.time() > self.until:
            _, answer = self._open(self.env["NABS_TOKEN_URL"], urllib.parse.urlencode({
                "grant_type": "client_credentials", "client_id": self.env["OFFICE_CLIENT_ID"],
                "client_secret": self.env["OFFICE_CLIENT_SECRET"]}).encode(), {}, "POST")
            self.token, self.until = answer["access_token"], time.time() + answer["expires_in"] / 2
        return self._open(self.env["NABS_URL"] + "/v1" + path, None if body is None else json.dumps(body).encode(), {
            "Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
            "X-Nabs-Tenant": self.env["NABS_TENANT"], "X-Nabs-Organization": self.env["NABS_ORGANIZATION"]}, method)

    def call(self, method, path, body=None):
        status, answer = self.ask(method, path, body)
        if status not in (200, 201):
            raise SystemExit(f"{method} {path}: {status} {str(answer)[:600]}")
        return answer

    def warehouse(self, sku):
        status, answer = self.ask("GET", "/inventory/article-stock?" + urllib.parse.urlencode({"sku": sku}))
        return answer["warehouses"][0] if status == 200 and answer["warehouses"] else None

    def stock(self, sku, field="in_stock"):
        warehouse = self.warehouse(sku)
        return Decimal(((warehouse or {}).get(field) or {"value": "0"})["value"])

    def add(self, sku, quantity, unit="EA"):
        """Count this much more (or less) of an article."""
        if quantity:
            self.call("POST", "/inventory/stock-corrections", {
                "command_id": str(uuid.uuid4()), "sku": sku, "reason": "Virtual factory test",
                "counted": {"value": f"{(self.stock(sku) + quantity).normalize():f}", "unit": unit}})

    def order(self, sku, quantity, parts_for=None, price=None, delivery=None, count=True):
        """A customer order with its assembly order, and free parts for so many pieces of it."""
        self.add(sku, -self.stock(sku, "available"))  # or the order would take finished pieces from stock
        for line in self.call("GET", f"/manufacturing/boms/{sku}/v1.0")["lines"] if count else ():
            per = line.get("quantity") or ea(line["pieces"])
            pieces = quantity if parts_for is None else parts_for
            self.add(line["sku"], Decimal(per["value"]) * pieces - self.stock(line["sku"], "available"), per["unit"])
        quotation = str(uuid.uuid4())
        for customer in self.call("GET", "/partners?role=customer&limit=20")["items"]:
            status, answer = self.ask("POST", "/sales/quotations", {"id": quotation, "offer": {
                "customer_id": customer["id"], "lines": [{"sku": sku, "quantity": ea(quantity)} | ({} if price is None else {
                    "unit_price": {"amount": price, "currency": "EUR", "per": ea(1)}})]}})
            if status == 201:
                break
        else:
            raise SystemExit(f"No quotation: {status} {answer}")
        now, path = datetime.datetime.now(datetime.timezone.utc), f"/sales/quotations/{quotation}"
        self.call("POST", path + "/issue", {
            "expected_revision": 1, "valid_until": (now + datetime.timedelta(days=14)).isoformat()})
        self.call("POST", path + "/accept", {"expected_revision": 2})
        sales = self.call("POST", path + "/conversion", {
            "command_id": str(uuid.uuid4()), "expected_revision": 3,
            "delivery_date": str(delivery or now.date() + datetime.timedelta(days=30))})
        for _ in range(60):
            status, answer = self.ask("GET", f"/inventory/sales-orders/{sales['id']}/stock-coverage")
            if status == 200 and answer.get("lines"):
                break
            time.sleep(0.3)
        return self.build(sales["id"], sales["lines"][0]["id"], quantity)

    def build(self, sales_order, line, quantity):
        """An assembly order for a line of the customer order, or for a part of a machine on it."""
        order = self.call("POST", "/manufacturing/assembly-orders", {
            "id": str(uuid.uuid4()), "sales_order_id": sales_order, "line_id": line, "quantity": ea(quantity)})
        self.made.append(order)
        return order

    def assembly(self, order):
        return self.call("GET", f"/manufacturing/assembly-orders/{order['id']}")

    def movements(self, sku, since):
        """What assembly booked of these articles, from the stock ledger."""
        warehouse, after, rows = self.warehouse(sku)["warehouse_id"], None, []
        while True:
            query = {"limit": 50} | ({"after": after} if after else {})
            page = self.call("GET", f"/inventory/warehouses/{warehouse}/stock-movements?" + urllib.parse.urlencode(query))
            rows += [row for row in page["rows"] if row["recorded_at"] >= since and row["kind"] == "assembly"]
            after = page.get("next_after")
            if not after or page["rows"][-1]["recorded_at"] < since:
                return rows


class Lines:
    """What each line reports, and Stop and Play on it."""

    def __init__(self):
        self.reports = {}  # line -> [(time, order text, good, state)]
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = lambda client, *_: client.subscribe("+/tags/Report")
        self.client.on_message = self._heard
        self.client.connect(os.environ.get("MQTT_HOST", "127.0.0.1"), int(os.environ.get("MQTT_PORT", "1883")))
        self.client.loop_start()

    def _heard(self, _client, _data, message):
        job, good, state = message.payload.decode().rsplit(";", 2)
        self.reports.setdefault(message.topic.split("/")[0], []).append((time.time(), job, int(good), state))

    def last(self, line):
        return self.reports[line][-1]

    def good(self, line, number):
        """Good pieces the line counted for this assembly order, over all its jobs."""
        jobs, count = {}, 0
        for _, job, good, _ in self.reports.get(line, []):
            if f";{number};" in job:
                if good < jobs.get(job, 0):  # the line was cleared and began again
                    count += jobs[job]
                jobs[job] = good
        return count + sum(jobs.values())

    def pauses(self, line, number, since=0):
        """How often a running job of this order was held."""
        states = [state for at, job, _, state in self.reports.get(line, []) if f";{number};" in job and at >= since]
        return sum(pair == ("running", "held") for pair in zip(states, states[1:]))

    @staticmethod
    def control(path):
        with urllib.request.urlopen("http://127.0.0.1:5300" + path, timeout=60) as response:
            return json.loads(response.read())


class Bridge:
    """bridge.py as it ships, for one line; prints and keeps what it says."""

    def __init__(self, line, number, *arguments):
        self.line, self.said = line, []
        self.process = subprocess.Popen(
            [sys.executable, "-u", HERE.parent / "bridge.py", number, *arguments],
            env={**os.environ, "MQTT_TOPIC": line}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))  # also when started in the background
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for text in self.process.stdout:
            self.said.append(text.rstrip())
            log(f"  {self.line}:", text.rstrip())

    def until(self, text, seconds=90):
        end = time.time() + seconds
        while time.time() < end:
            if any(text in said for said in self.said):
                return
            if self.process.poll() is not None and not self.reader.is_alive():
                break
            time.sleep(0.05)
        raise SystemExit(f"{self.line} never said {text!r}")

    def wait(self, seconds=240):
        code = self.process.wait(seconds)
        self.reader.join()
        return code


class Books:
    """Compares lines, NABS and stock since this moment."""

    def __init__(self, office, lines, orders):
        self.office, self.lines, self.orders = office, lines, orders
        self.sku = orders[0]["sku"]
        self.parts = {part["sku"]: Decimal(part["per_unit"]["value"]) for part in orders[0]["components"]}
        self.before = {sku: office.stock(sku) for sku in [self.sku, *self.parts]}
        self.since = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def compare(self, where, unbooked=None):
        """Check line counts less explicitly reported exceptions, and the full stock ledger."""
        agree, total = True, 0
        for order in self.orders:
            number = order["assembly_order_number"]
            now, good = self.office.assembly(order), [self.lines.good(line, number) for line in where[number]]
            done = int(now["completed"]["value"])
            total += done
            missing = sum((unbooked or {}).get(line, 0) for line in where[number])
            agree &= sum(good) == done + missing
            log(f"{number}: lines {' + '.join(map(str, good))}, NABS {done} of {now['quantity']['value']} ({now['state']})")
            if missing:
                log(f"{number}: {missing} explicitly reported as unbooked")
        rows = self.office.movements(self.sku, self.since)
        for sku in self.before:
            expected = total if sku == self.sku else -total * self.parts[sku]
            stock = self.office.stock(sku) - self.before[sku]
            moved = sum((Decimal(str(row["warehouse_delta"])) for row in rows if row["item"].get("sku") == sku), Decimal(0))
            agree &= expected == stock == moved
            log(f"{sku}: expected {expected}, stock {stock:+}, movements {moved:+}")
        log("AGREE" if agree else "DIFFERENT")
        return agree
