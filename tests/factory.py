"""What the tests need around bridge.py: the office's side of NABS, the lines and the comparison.

Everything here talks to the published API and to the broker, as any client would.
"""

import datetime
import http.server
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
        sales = self.sell(sku, quantity, price, delivery)
        return self.build(sales["id"], sales["lines"][0]["id"], quantity)

    def sell(self, sku, quantity, price=None, delivery=None):
        """A confirmed customer order that Inventory knows."""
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
        return sales

    def change(self, order, quantity):
        """The customer wants another quantity of this assembly order's line."""
        sales = self.call("GET", f"/sales/orders/{order['sales_order_id']}")
        return self.ask("POST", f"/sales/orders/{sales['id']}/change", {
            "command_id": str(uuid.uuid4()), "expected_revision": sales["revision"], "lines": [
                {"id": line["id"], "quantity": ea(quantity) if line["id"] == order["line_id"] else line["quantity"]}
                for line in sales["lines"]]})

    def buy(self, sales_order, sku):
        """Order what this customer order lacks from the suppliers; the purchase order and its line for `sku`."""
        drafts = self.call("POST", f"/procurement/sales-orders/{sales_order}/purchase-orders", {"command_id": str(uuid.uuid4())})
        [(purchase, line)] = [(draft["purchase_order_id"], line["line_id"]) for draft in drafts["purchase_orders"]
                              for line in draft["lines"] if line["sku"] == sku]
        self.call("POST", f"/procurement/order-purchase-orders/{purchase}/issue", {
            "command_id": str(uuid.uuid4()), "expected_revision": 1})
        for _ in range(60):  # Inventory hears of it from Procurement
            if self.ask("GET", f"/inventory/purchase-orders/{purchase}/receipts")[0] == 200:
                break
            time.sleep(0.3)
        return purchase, line

    def receive(self, purchase, line, quantity):
        return self.ask("POST", f"/inventory/purchase-orders/{purchase}/receipts", {
            "command_id": str(uuid.uuid4()), "lines": [{"line_id": line, "quantity": ea(quantity)}]})

    def build(self, sales_order, line, quantity):
        """An assembly order for a line of the customer order, or for a part of a machine on it."""
        value = {"id": str(uuid.uuid4()), "sales_order_id": sales_order, "line_id": line, "quantity": ea(quantity)}
        for _ in range(20):  # on a busy computer the stock hears of a new customer order a moment later
            status, order = self.ask("POST", "/manufacturing/assembly-orders", value)
            if "sales_order_line_not_found" not in str(order):
                break
            time.sleep(0.5)
        assert status in (200, 201), order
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

    def __init__(self, line, number, *arguments, env=None):
        self.line, self.said = line, []
        self.process = subprocess.Popen(
            [sys.executable, "-u", HERE.parent / "bridge.py", number, *arguments],
            env={**os.environ, "MQTT_TOPIC": line, **(env or {})}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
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


class Gate:
    """Stands between a bridge and NABS, so that a test can take NABS away from this bridge alone."""

    def __init__(self):
        self.mode = "open"
        # "away": no answer. "busy": 503 to a finished piece, which NABS never gets.
        # "lost": NABS books the piece, but its answer never arrives.
        self.reports = []  # (command, what NABS answered or None) of every finished piece that came by
        gate, target = self, urllib.parse.urlsplit(os.environ["NABS_URL"])

        class Handler(http.server.BaseHTTPRequestHandler):
            def handle_request(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
                mode, piece = gate.mode, self.path.endswith("/completions")
                status = answer = None
                if mode != "away" and not (mode == "busy" and piece):
                    request = urllib.request.Request(f"{target.scheme}://{target.netloc}{self.path}", body, {
                        name: value for name, value in self.headers.items() if name.lower() not in ("host", "connection")})
                    try:
                        with urllib.request.urlopen(request, timeout=30) as response:
                            status, answer = response.status, response.read()
                    except urllib.error.HTTPError as error:
                        status, answer = error.code, error.read()
                if piece:
                    gate.reports.append((json.loads(body)["command_id"], status))
                if mode == "busy" and piece:
                    status, answer = 503, b"{}"
                if mode == "away" or (mode == "lost" and piece):
                    self.close_connection = True
                    return
                self.send_response(status)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            do_GET = do_POST = handle_request

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        here = f"http://127.0.0.1:{self.server.server_port}"
        self.env = {"NABS_URL": here, "NABS_TOKEN_URL": here + urllib.parse.urlsplit(os.environ["NABS_TOKEN_URL"]).path}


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
