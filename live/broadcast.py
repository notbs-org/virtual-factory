"""Private producer for one dedicated, disposable NABS demo company. No HTTP listener."""
import argparse
import fcntl
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit
import uuid

import bridge
from .orders import Connected, Example, PARTS, each, run_cell, summary

ACCESS = Path("/access/company.json")
DRAIN = Path("/access/drain")
PRESENT = Path("/audience/present")
STATE = Path("/state")
FEED = Path("/feed/live.json")


class AwaitInventory(bridge.Stop):
    pass


def save(path, data, durable=False):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as out:
        json.dump(data, out, separators=(",", ":"), allow_nan=False)
        if durable:
            out.flush()
            os.fsync(out.fileno())
    tmp.replace(path)
    if durable:
        fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def require(condition):
    if not condition:
        raise bridge.Stop("Unexpected demo company or order state")


def watching():
    try:
        return 0 <= time.time() - PRESENT.stat().st_mtime < 3
    except FileNotFoundError:
        return False


class Production(Connected):
    automatic = True

    def __init__(self, config, line, upstream, organization):
        require(config["organization"] == organization and config["company"] == "Virtual Factory GmbH")
        self.origin = config["url"]
        self.host = urlsplit(self.origin).hostname
        require(self.host and self.origin == "https://" + self.host)
        require(config["token_url"] == self.origin + "/realms/nabs/protocol/openid-connect/token")
        self.upstream = upstream
        self.ca = ssl.create_default_context(cafile="/access/ca.pem")
        self.customer = str(uuid.UUID(config["customer"]))
        self.path = STATE / (self.customer + ".json")
        super().__init__({"NABS_" + k.upper(): v for k, v in config.items()}, line)

    def _send(self, url, data, headers):
        """Bound outages; preserve the verified TLS name on a private network."""
        require(url.startswith(self.origin + "/"))
        conn = http.client.HTTPSConnection(self.host, timeout=4, context=self.ca)
        try:
            if self.upstream:
                # The connection still verifies the public hostname and sends it as SNI.
                conn._create_connection = lambda *a, **kw: socket.create_connection(self.upstream, timeout=4)
            conn.request("GET" if data is None else "POST", url[len(self.origin):], data, headers)
            response = conn.getresponse()
            if response.status == 404 and url.endswith("/stock-coverage"):
                raise AwaitInventory("Inventory has not received the sales order yet")
            if response.status not in (200, 201, 401):
                raise bridge.Stop(f"Demo API HTTP {response.status} at {urlsplit(url).path.split('/')[2]}")
            return response.status, json.loads(response.read(512 * 1024))
        except (OSError, ValueError, http.client.HTTPException) as exc:
            # The interactive bridge can wait forever. A broadcast must switch to examples.
            raise bridge.Stop("Demo API unavailable") from exc
        finally:
            conn.close()

    def checkpoint(self, **changes):
        self.lot.update(changes)
        save(self.path, self.lot, durable=True)

    def prepare(self):
        require(self.call("/company-profile")["legal_name"] == self.env["NABS_COMPANY"])
        self.lot = json.loads(self.path.read_text()) if self.path.exists() else {}
        if not self.lot or self.lot.get("closed"):
            if not watching() or DRAIN.exists():
                return None
            require(not self.call("/manufacturing/assembly-orders?state=open")["items"])
            self.lot = {}
            self.checkpoint(sales=str(uuid.uuid4()), confirm=str(uuid.uuid4()),
                            assembly=str(uuid.uuid4()), counted=0)
        lot = self.lot
        if "line" not in lot:
            draft = self.call("/sales/orders", dict(id=lot["sales"], offer=dict(
                customer_id=self.customer, lines=[dict(sku="BG-4004", quantity=each(6))])))
            require(draft["id"] == lot["sales"] and draft["revision"] == 1)
            sales = self.call(f"/sales/orders/{lot['sales']}/confirmation",
                              dict(command_id=lot["confirm"], expected_revision=1))
            require(sales["status"] == "confirmed" and len(sales["lines"]) == 1)
            self.checkpoint(line=sales["lines"][0]["id"])
        if not lot.get("created"):
            # Sales confirms before its event has reached Inventory.
            for attempt in range(10):
                try:
                    self.call(f"/inventory/sales-orders/{lot['sales']}/stock-coverage")
                    break
                except AwaitInventory:
                    if attempt == 9:
                        raise
                    time.sleep(0.35)
            self.call("/manufacturing/assembly-orders", dict(id=lot["assembly"], sales_order_id=lot["sales"],
                      line_id=lot["line"], quantity=each(6)))
            self.checkpoint(created=True)
        order = self.order({"id": lot["assembly"]})
        self.validate(order)
        # A lost reply may already have committed. Only replay a counted but missing piece.
        completed = bridge.pieces(order, "completed")
        require(completed <= lot["counted"] <= min(6, completed + 1))
        if completed < lot["counted"]:
            order = self.report_piece(order, lot["counted"])
        if order["state"] == "completed":
            self.checkpoint(closed=True)
            return None
        require(order["state"] == "open")
        stock = self.stock(order)
        require({p["sku"]: p["per_unit"] for p in stock} == {sku: each(n) for sku, _, n in PARTS})
        require(self.parts(order)[0] == bridge.pieces(order, "open"))
        return order

    def validate(self, order):
        require(order["id"] == self.lot["assembly"] and order["sales_order_id"] == self.lot["sales"]
                and order["line_id"] == self.lot["line"] and order["sku"] == "BG-4004"
                and order["quantity"] == each(6) and order["state"] in ("open", "completed"))
        done = bridge.pieces(order, "completed")
        require(not order.get("take_backs") and bridge.booked_since(order, 0, self.line.booking_topic) == (done, 0))

    def find(self, number):
        order = self.order({"id": self.lot["assembly"]})
        self.validate(order)
        return order

    def report_piece(self, order, piece):
        self.validate(order)
        require(1 <= piece <= 6 and piece == bridge.pieces(order, "completed") + 1)
        self.checkpoint(counted=piece)
        result = super().report_piece(order, piece)
        self.validate(result)
        require(bridge.pieces(result, "completed") == piece)
        if piece == 6:
            require(result["state"] == "completed")
            self.checkpoint(closed=True)
        return result


class Channel:
    def __init__(self, upstream, organization):
        self.upstream, self.organization = upstream, organization
        self.lock = threading.Lock()
        self.state = {"watching": True}
        self.serial = 0
        self.backoff = 0
        self.busy = (STATE / "production.lock").open("a")

    def update(self, **fields):
        with self.lock:
            self.state.update(fields)
            save(FEED, self.state)

    def choose(self, line):
        fcntl.flock(self.busy, fcntl.LOCK_UN)
        if time.monotonic() >= self.backoff and not DRAIN.exists():
            try:
                fcntl.flock(self.busy, fcntl.LOCK_EX | fcntl.LOCK_NB)
                config = json.loads(ACCESS.read_text())
                source = Production(config, line, self.upstream, self.organization)
                pending = source.path.exists() and not json.loads(source.path.read_text()).get("closed")
                if (pending or watching()) and not DRAIN.exists():
                    order = source.prepare()
                    if order:
                        self.update(connected=True, company=config["company"], phase="starting",
                                    link=source.origin + "/?factory=" + str(uuid.UUID(order["id"])),
                                    seconds=0, counted=bridge.pieces(order, "completed"), plc="idle",
                                    order=summary(source, order))
                        return order["assembly_order_number"], source
            except Exception as exc:
                self.failed(exc)
        fcntl.flock(self.busy, fcntl.LOCK_UN)
        self.serial += 1
        source = Example(f"AO-{90000000+self.serial:08d}", line.booking_topic)
        self.update(connected=False, company=None, link=None, phase="starting", seconds=0,
                    counted=0, plc="idle", order=summary(source, source.order(None)))
        return source.number, source

    def failed(self, exc):
        print("Broadcast fallback:", str(exc) if isinstance(exc, bridge.Stop) else type(exc).__name__)
        self.backoff = time.monotonic() + 30

    def run(self):
        while True:
            try:
                run_cell(self.choose, self.update)
            except Exception as exc:
                self.failed(exc)
                self.update(phase="stopped", link=None)
                time.sleep(2)
            finally:
                fcntl.flock(self.busy, fcntl.LOCK_UN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo-organization", type=uuid.UUID, required=True)
    parser.add_argument("--upstream", help="Internal TLS host:port, with public SNI")
    args = parser.parse_args()
    address = None
    if args.upstream:
        host, port = args.upstream.split(":")
        address = (host, int(port))
    with (STATE / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        Channel(address, str(args.demo_organization)).run()
