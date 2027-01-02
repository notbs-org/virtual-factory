"""Keeps the simulated workshop and NABS the same.

NABS leads: the shop works on nothing that is not an open assembly order there, in the order and with the hours that
NABS holds. The shop tells NABS what really happens. The journal is a SQLite file: what the shop knows and what it still has to
report are written in one transaction, so a crash loses nothing. Each report has an ID that follows from what it is about, so
sending it twice books it once.
"""
import concurrent.futures
import datetime
import decimal
import itertools
import json
import os
import sqlite3
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zoneinfo

from shop import simulation, yard
from shop.links import Links
from shop.simulation import name_id
from tests.workshop import DAY, GAP_DAYS, GROUPS, PARTS

PULL, CATCH_UP, SENDERS = 60, 120, 8  # seconds between two looks at NABS, minutes the shop works at once when it is behind
LEAD_DAYS, SUPPLIER_LATE = 3, (0, 0, 0, 0, 0, 0, 0, 1, 2, 4)  # of raw parts; days
SHORT = "waits for material:"  # the note of such a report
PATIENCE = 12  # tries before a refused report is put aside for a person
QUIET = ("interrupted", "resumed", "real", "arrived", "complained")  # NABS cannot take them; the journal keeps them
GATE = "WE", "Wareneingang"  # where goods lie until they are put away; its code comes after those of the shelves, so NABS takes parts from there last
DOWN = datetime.timedelta(minutes=3)


def log(*words):
    print(datetime.datetime.now().strftime("%H:%M:%S"), *words, flush=True)


def ea(quantity):
    return {"value": str(quantity), "unit": "EA"}


def number(value):
    return int(decimal.Decimal((value or {"value": 0})["value"]))


def blank(sku):
    return sku.replace("WS-", "WS-RAW-")


class Away(Exception):
    """NABS cannot be reached. Nobody is to blame; it is tried again until it works."""


class Refused(Exception):
    """NABS answered no. It is tried a few more times, because it may only wait for something else."""


class Short(Exception):
    """Raw parts are missing in the warehouse, such as after scrap. The report waits for the next delivery, however long that takes."""


class Nabs:
    """One API access. The token is renewed by itself."""

    def __init__(self, env=os.environ, client=None):
        self.url, self.sign_in = env["NABS_URL"].rstrip("/") + "/v1", env["NABS_TOKEN_URL"]
        self.scope = {"X-Nabs-Tenant": env["NABS_TENANT"], "X-Nabs-Organization": env["NABS_ORGANIZATION"]}
        self.client = client or {"client_id": env["NABS_CLIENT_ID"], "client_secret": env["NABS_CLIENT_SECRET"]}
        self.token, self.until, self.lock = None, 0, threading.Lock()

    def open(self, url, data, headers, method):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method), timeout=15) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            if error.code == 429 or error.code >= 500:
                raise Away(f"{error.code}") from error
            text = error.read().decode(errors="replace")
            try:
                return error.code, json.loads(text)
            except ValueError:
                return error.code, {"title": text[:200]}
        except (OSError, ValueError) as error:  # no connection, or half an answer
            raise Away(type(error).__name__) from error

    def ask(self, method, path, body=None):
        """The status and the answer. Every request may be repeated, so a short hiccup is not worth a word."""
        for wait in (0.2, 1, None):
            try:
                return self.once(method, path, body)
            except Away:
                if wait is None:
                    raise
                time.sleep(wait)

    def once(self, method, path, body):
        for last in (False, True):
            with self.lock:
                if time.time() > self.until:
                    status, answer = self.open(self.sign_in, urllib.parse.urlencode(
                        {"grant_type": "client_credentials"} | self.client).encode(), {}, "POST")
                    if status != 200:
                        raise Away("NABS nimmt die Zugangsdaten nicht an")
                    self.token, self.until = answer["access_token"], time.time() + answer["expires_in"] / 2
                token = self.token
            status, answer = self.open(self.url + path, None if body is None else json.dumps(body).encode(), {
                "Authorization": f"Bearer {token}", "Content-Type": "application/json"} | self.scope, method)
            if status != 401 or last:
                return status, answer
            self.until = 0

    def call(self, method, path, body=None):
        status, answer = self.ask(method, path, body)
        if status >= 300:
            raise Refused(f"{status} {self.reason(answer)}")
        return answer

    @staticmethod
    def reason(answer):
        if not isinstance(answer, dict):
            return str(answer)[:200]
        return " ".join(str(answer[key]) for key in ("code", "title", "detail", "report_id") if answer.get(key))[:200]


class Journal:
    """What the shop knows and what it still has to report, in one file."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.executescript("""
            PRAGMA journal_mode = WAL; PRAGMA synchronous = FULL;
            CREATE TABLE IF NOT EXISTS shop (one INTEGER PRIMARY KEY CHECK (one = 1), state TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY, chain TEXT NOT NULL, kind TEXT NOT NULL, event TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open', tries INTEGER NOT NULL DEFAULT 0, note TEXT, sent TEXT);
            CREATE INDEX IF NOT EXISTS open_reports ON reports (id) WHERE status = 'open';
        """)

    def load(self):
        row = self.db.execute("SELECT state FROM shop").fetchone()
        return row and json.loads(row[0])

    def save(self, state, events=(), settled=()):
        """All or nothing: the shop as it is now, its new reports, and what became of older ones (id, status, note)."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT INTO shop VALUES (1, ?) ON CONFLICT DO UPDATE SET state = excluded.state", [json.dumps(state)])
            self.db.executemany("INSERT INTO reports (chain, kind, event, status) VALUES (?, ?, ?, ?)", [
                (chain(event), event["kind"], json.dumps(event), "kept" if event["kind"] in QUIET else "unclear" if event["kind"] == "unclear" else "open") for event in events])
            self.db.executemany("UPDATE reports SET status = ?, note = ?, sent = datetime() WHERE id = ?",
                                [(status, note, report) for report, status, note in settled])
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def waiting(self):
        """The first open report of each chain: [(id, chain, kind, event)]."""
        return self.db.execute("SELECT id, chain, kind, event FROM reports WHERE id IN "
                               "(SELECT min(id) FROM reports WHERE status = 'open' GROUP BY chain) ORDER BY id").fetchall()

    def busy(self):
        """Orders and the like with something still to report."""
        return {name for row in self.db.execute("SELECT DISTINCT chain, json_extract(event, '$.job') FROM reports WHERE status = 'open'")
                for name in row}

    def tried(self, report, note):
        """Counts a refusal; how many there were."""
        return self.db.execute("UPDATE reports SET tries = tries + 1, note = ? WHERE id = ? RETURNING tries", [note, report]).fetchall()[0][0]

    def count(self):
        """Reports by status; `stuck` are those of the open ones that NABS has refused more than twice."""
        stuck = self.db.execute("SELECT count(*) FROM reports WHERE status = 'open' AND tries > 2").fetchone()[0]
        return dict(self.db.execute("SELECT status, count(*) FROM reports GROUP BY status")) | {"stuck": stuck, "short": len(self.short())}

    def short(self, report=None, missing=None):
        """The open reports that wait for raw parts; `report` is one more of them. That is no refusal."""
        if report:
            self.db.execute("UPDATE reports SET tries = 0, note = ? WHERE id = ?", [f"{SHORT} {missing}", report])
        return {row[0] for row in self.db.execute("SELECT id FROM reports WHERE status = 'open' AND note LIKE ?", [f"{SHORT}%"])}

    def refused(self, limit=20):
        """What a person has to look at: refused by NABS, or not clear from what a machine said."""
        return self.db.execute("SELECT kind, event, note FROM reports WHERE status IN ('refused', 'unclear') ORDER BY id DESC LIMIT ?", [limit]).fetchall()

    def settle(self):
        """A person has put right in NABS what it refused or what was not clear. How many reports that were."""
        return self.db.execute("UPDATE reports SET status = 'settled' WHERE status IN ('refused', 'unclear')").rowcount


def chain(event):
    """Reports of one order, machine or delivery go out one after the other; those of different ones side by side."""
    if event["kind"] in ("works", "worked", "stops", "stopped"):  # NABS takes the next work of a machine only after the end of the one before
        return event["machine"]
    return event.get("job") or event.get("key") or event.get("purchase") or event.get("standstill") or event["kind"]


class Connector:
    """Turns what happens in the shop into calls of the published API. Each report can be repeated at any time."""

    def __init__(self, env=os.environ):
        self.nabs = self.reader = Nabs(env)
        if env.get("SHOP_READER_ID"):  # an access that only reads, for the questions of visitors
            self.reader = Nabs(env, {"client_id": env["SHOP_READER_ID"], "client_secret": env["SHOP_READER_SECRET"]})
        self.zone = zoneinfo.ZoneInfo(env.get("SHOP_ZONE", "Europe/Berlin"))
        self.units = {group: [{"id": name_id("machine", group, n), "name": f"{group} {n + 1}"} for n in range(facts[0])]
                      for group, facts in GROUPS.items()}
        self.names = {unit["id"]: unit["name"] for units in self.units.values() for unit in units}
        self.stock_lock = threading.Lock()  # a count of stock is read, then written
        self.customers = self.supplier = self.shelves = None

    def today(self):
        return datetime.datetime.now(self.zone).date()

    # ---- before the first day ----

    def prepare(self):
        """Every step looks first at what is there, so the second time a refusal because of a lost answer is gone."""
        for last in (False, False, True):
            try:
                return self.set_up()
            except Refused:
                if last:
                    raise

    def set_up(self):
        """Machine groups, articles, raw parts and their supplier. From then on, NABS decides on the hours.
        Returns the raw parts in stock, which the check needs later."""
        now = self.nabs.call("GET", "/manufacturing/machine-groups")
        known = {group["name"]: group for group in now["groups"]}
        shifts = {key: now[key] for key in ("shifts",) if key in now}  # who leaves them out deletes them
        ours = [{key: value for key, value in known.get(name, {"id": name_id("group", name), "name": name}).items() if key != "shifts"} | {"machines": count, "hours": [str(hours)] * 5 + ["0", "0"]}
                for name, (count, hours, _) in GROUPS.items()]
        self.nabs.call("PUT", "/manufacturing/machine-groups", {
            "expected_revision": now["revision"], "gap_days": now["gap_days"] if known else GAP_DAYS, **shifts,
            "groups": [group for group in now["groups"] if group["name"] not in GROUPS] + ours})
        supplier = self.nabs.call("GET", "/partners?role=supplier&limit=1")["items"][0]["id"]
        for sku, facts in PARTS.items():
            raw = blank(sku)
            if self.nabs.ask("GET", f"/manufacturing/boms/{sku}/v1.0")[0] == 404:
                self.nabs.ask("POST", "/manufacturing/boms:import", {"sku": sku, "name": facts[0], "components": [
                    {"sku": raw, "name": f"Rohteil {facts[0]}", "quantity": "1", "unit": "EA"}]})
                self.nabs.ask("POST", f"/manufacturing/boms/{sku}/draft/release", {"expected_version": 1})
                self.nabs.call("GET", f"/manufacturing/boms/{sku}/v1.0")  # either may have been done before, only the answer got lost
            article = self.nabs.call("GET", f"/articles:find-by-sku?sku={raw}")
            bought = lambda one: (one.get("commercial") or {}).get("preferred_supplier")
            if not bought(article):
                week = round(facts[1] * (facts[2] + facts[3]) / 2)  # what customers want of it in a week
                self.count(raw, name_id("opening stock", raw), week, "Anfangsbestand")
                status, answer = self.nabs.ask("POST", f"/articles/{article['id']}/set-commercial", {
                    "expected_revision": article["revision"], "kind": "bought_in_part", "minimum_stock": ea(week),
                    "purchase_price": {"amount": f"{facts[4] / 5:g}", "currency": "EUR", "per": ea(1)},
                    "preferred_supplier": {"partner_id": supplier, "lead_time_days": LEAD_DAYS}})
                if status >= 300 and not bought(self.nabs.call("GET", f"/articles:find-by-sku?sku={raw}")):
                    raise Refused(f"{status} {Nabs.reason(answer)}")
        return {blank(sku): self.in_stock(blank(sku)) for sku in PARTS}

    def name_machines(self):
        """The machines of our groups by name, so that each can report. A person may have taken one away or named it otherwise."""
        now = self.nabs.call("GET", "/manufacturing/machine-groups")
        groups, missing = [{key: value for key, value in group.items() if key != "standstills"} for group in now["groups"]], False
        for group in groups:
            units = self.units.get(group["name"], [])[:group["machines"]]
            if {unit["id"] for unit in units} - {unit["id"] for unit in group.get("units", [])}:
                group["units"], missing = units, True
        if missing:
            self.nabs.call("PUT", "/manufacturing/machine-groups", {
                "expected_revision": now["revision"], "gap_days": now["gap_days"], "groups": groups,
                **{key: now[key] for key in ("shifts",) if key in now}})

    def in_stock(self, sku):
        status, answer = self.nabs.ask("GET", f"/inventory/article-stock?sku={sku}")
        return number(answer["warehouses"][0]["in_stock"]) if status == 200 and answer["warehouses"] else 0

    def count(self, sku, command, more, reason):
        """Count this much more or less of an article, once."""
        with self.stock_lock:
            for _ in range(5):
                here = self.in_stock(sku)
                status, answer = self.nabs.ask("POST", "/inventory/stock-corrections", {
                    "command_id": command, "sku": sku, "counted": ea(max(0, here + more)), "expected": ea(here), "reason": reason})
                if status in (200, 201):
                    return
                booked = self.nabs.call("GET", f"/inventory/stock-corrections?sku={sku}")["items"]
                if any(one["correction_id"] == command for one in booked):  # it was booked, only the answer got lost
                    return
        raise Refused(f"{status} {Nabs.reason(answer)}")

    # ---- the office ----

    def ordered(self, event):
        """A customer orders: quotation, issue, acceptance, customer order, assembly order, work steps."""
        key, sku = event["key"], event["sku"]
        path, sales, assembly = f"/sales/quotations/{key}", name_id(key, "sales"), name_id(key, "assembly")
        status, now = self.nabs.ask("GET", path)
        if status == 404:
            if not self.customers:
                self.customers = [one["id"] for one in self.nabs.call("GET", "/partners?role=customer&limit=20")["items"]]
            first = int(key[:8], 16) % len(self.customers)
            customers = self.customers[first:] + self.customers[:first]
            for customer in customers:
                status, now = self.nabs.ask("POST", "/sales/quotations", {"id": key, "offer": {"customer_id": customer, "lines": [
                    {"sku": sku, "quantity": ea(event["quantity"]),
                     "unit_price": {"amount": event["price"], "currency": "EUR", "per": ea(1)}}]}})
                if status in (200, 201):
                    break
                if status != 422:
                    raise Refused(f"{status} {Nabs.reason(now)}")
                self.customers = [one for one in self.customers if one != customer]  # it has no address
        if now["status"] == "draft":
            until = datetime.datetime.now(datetime.timezone.utc) + 14 * DAY
            now = self.nabs.call("POST", path + "/issue", {"expected_revision": now["revision"], "valid_until": until.isoformat()})
        if now["status"] == "issued":
            now = self.nabs.call("POST", path + "/accept", {"expected_revision": now["revision"]})
        status, order = self.nabs.ask("GET", f"/sales/orders/{sales}")
        if status == 404:
            order = self.nabs.call("POST", path + "/conversion", {
                "command_id": name_id(key, "conversion"), "order_id": sales, "expected_revision": now["revision"],
                "delivery_date": max(event["due"], str(self.today()))})
        self.nabs.call("POST", "/manufacturing/assembly-orders", {
            "id": assembly, "sales_order_id": sales, "line_id": order["lines"][0]["id"], "quantity": ea(event["quantity"])})
        self.write_steps(sales, assembly, [], 0)

    def groups(self):
        return {group["name"]: group["id"] for group in self.nabs.call("GET", "/manufacturing/machine-groups")["groups"]}

    def write_steps(self, sales, assembly, before, revision, batch=0, pieces=0):
        """The routing of the part as work steps of the customer order; `batch` counts how often missing pieces were made again."""
        order, groups = self.nabs.call("GET", f"/manufacturing/assembly-orders/{assembly}"), self.groups()
        steps = []
        for n, (where, *times) in enumerate(PARTS[order["sku"]][5]):
            step = {"id": name_id(assembly, batch, n),
                    "title": f"{n * 10 + 10} {where} · {order['assembly_order_number']}"}
            if not batch:
                step["assembly_order_id"] = assembly
            else:  # the pieces of a second batch do not finish the first
                step |= {"title": f"Nachfertigung {pieces} Stück · " + step["title"], "by_hand": True}
            if len(times) == 1:
                step["external_days"] = times[0]
            elif batch:
                step |= {"group_id": groups[where], "hours": f"{max((times[0] + times[1] * pieces) / 60, 0.01):.2f}"}
            else:
                step |= {"group_id": groups[where], "setup_minutes": f"{times[0]:g}", "piece_minutes": f"{times[1]:g}"}
            steps.append(step)
        status, answer = self.nabs.ask("PUT", f"/manufacturing/workload/orders/{sales}/steps", {
            "expected_revision": revision, "steps": before + steps})
        if status == 409 and not batch:  # they are there: only the answer got lost, or a person was faster
            return
        if status >= 300:
            raise Refused(f"{status} {Nabs.reason(answer)}")

    def again(self, event):
        """Steps for the pieces that scrap left missing."""
        [job] = [one for one in self.nabs.call("GET", "/manufacturing/workload?weeks=1")["jobs"] if one["id"] == event["sales"]]
        if any(step["id"] == name_id(event["job"], event["batch"], 0) for step in job["steps"]):
            return
        self.write_steps(event["sales"], event["job"], [step_input(step) for step in job["steps"]], job["revision"],
                         event["batch"], event["quantity"])

    def inquiry(self, event):
        """Somebody asks for a price: a calculation in NABS, so that visitors can ask what this order would do to the others."""
        if event["due"] <= str(self.today()) or self.nabs.ask("GET", f"/sales/quotations/{event['key']}/calculation")[0] == 200:
            return
        money, title = {"currency": "EUR", "per": {"value": "1", "unit": "H"}}, f"{event['quantity']} {PARTS[event['sku']][0]}"
        self.nabs.call("POST", "/sales/calculations", {
            "quotation_id": event["key"], "subject": f"Eilanfrage: {title}", "delivery_date": event["due"], "calculation": {
                "settings": {"material_markup_percent": "0", "reserve_percent": "0", "rounding_step": {"amount": "0.00", "currency": "EUR"}},
                "packages": [{"id": name_id(event["key"], "package"), "title": title, "costs": [
                    {"id": name_id(event["key"], n), "kind": "labour", "title": own[0], "cost_rate": money | {"amount": "60"},
                     "charge_rate": money | {"amount": "89"},
                     "quantity": {"value": f"{(own[1] + own[2] * event['quantity']) / 60:.1f}".removesuffix(".0"), "unit": "H"}}
                    for n, own in enumerate(PARTS[event["sku"]][5]) if len(own) == 3]}]}})

    def reorder(self, event):
        """Buy what falls below its minimum stock, as NABS proposes it. What the supplier says about the day comes back to the shop."""
        if not self.supplier:
            article = self.nabs.call("GET", f"/articles:find-by-sku?sku={blank('WS-SHAFT')}")
            self.supplier = article["commercial"]["preferred_supplier"]["partner_id"]
        status, answer = self.nabs.ask("POST", "/procurement/reorder-purchase-orders", {
            "command_id": event["command"], "supplier_id": self.supplier})
        if status == 409:  # somebody else is buying the same parts now; what is still missing tomorrow is bought tomorrow
            return []
        if status >= 300:
            raise Refused(f"{status} {Nabs.reason(answer)}")
        effects = []
        for draft in answer["purchase_orders"]:
            purchase = draft["purchase_order_id"]
            order = self.nabs.call("POST", f"/procurement/order-purchase-orders/{purchase}/issue", {
                "command_id": name_id(purchase, "issue"), "expected_revision": draft["revision"]})
            effects.append(("deliver", purchase, order["purchase_order_number"], [
                {"line": line["line_id"], "sku": line["sku"], "name": line["name"].removeprefix("Rohteil "), "ordered": number(line["quantity"])} for line in order["lines"] if line.get("sku")]))
        return effects

    def delivered(self, event):
        """The goods of a purchase order arrive."""
        purchase = event["purchase"]
        path = f"/inventory/purchase-orders/{purchase}/receipts"
        now = self.nabs.call("GET", path)  # 404 until Inventory has heard of it
        lines = [{"line_id": line["line_id"], "quantity": line["open"]} for line in now["lines"] if number(line["open"])]
        if lines:
            self.nabs.call("POST", path, {"command_id": name_id(purchase, "receipt"), "received_on": event["at"][:10], "lines": lines})

    # ---- goods in, see yard.py ----

    def set_up_shelves(self):
        """A place for what has just come and a shelf for each raw part, in the warehouse of the company. What is there stays as it is;
        raw parts on no shelf go onto theirs."""
        self.find_shelves(make=True)
        for sku in map(blank, PARTS):
            if loose := number(self.places(sku)["unshelved"]):
                self.nabs.call("POST", "/inventory/shelf-moves", {"command_id": str(uuid.uuid4()), "sku": sku, "quantity": ea(loose), "to_location_id": self.shelves[sku]})

    def find_shelves(self, make=False):
        [stock] = self.nabs.call("GET", f"/inventory/article-stock?sku={blank(next(iter(PARTS)))}")["warehouses"][:1]
        self.warehouse, shelves = stock["warehouse_id"], {}
        path, known, after = f"/inventory/warehouses/{self.warehouse}/locations", {}, ""
        while after is not None:
            page = self.nabs.call("GET", f"{path}?limit=50" + (f"&after={after}" if after else ""))
            known |= {one["code"]: one["id"] for one in page["rows"]}
            after, revision = page["next_after"], page["warehouse_revision"]
        ours = {blank(sku): (f"R-{n:02}", f"Regal {n}: {facts[0]}") for n, (sku, facts) in enumerate(PARTS.items(), 1)}
        for sku, (code, name) in ({None: GATE, "": ("R-00", "Regal 0: Sonstiges")} | ours).items():
            if code not in known and make:
                made = self.nabs.call("POST", path, {"expected_revision": revision, "code": code, "name": name})
                known[code], revision = made["id"], made["warehouse_revision"]
            shelves[sku] = known.get(code)
        self.shelves = shelves

    def places(self, sku):
        """Where NABS says that an article lies in our warehouse."""
        return next(one for one in self.nabs.call("GET", f"/inventory/article-stock?sku={sku}")["warehouses"] if one["warehouse_id"] == self.warehouse)

    def stock(self, sku):
        """What the page shows of a shelf, as NABS has it."""
        held, gate = self.places(blank(sku)), self.shelves[None]
        return {"article": PARTS[sku][0], "sku": blank(sku), "shelf": ", ".join(one["code"] for one in held["shelves"] if one["location_id"] != gate),
                "stock": number(held["in_stock"]), "gate": sum(number(one["quantity"]) for one in held["shelves"] if one["location_id"] == gate), "on_order": number(held["on_order"]),
                "usual": round(PARTS[sku][1] * (PARTS[sku][2] + PARTS[sku][3]))}  # two weeks of it

    def received(self, event):
        """What the people counted, truck by truck. NABS decides whether it takes it."""
        path, command = f"/inventory/purchase-orders/{event['purchase']}/receipts", name_id(event["truck"], "receipt")
        now = self.nabs.call("GET", path)  # 404 until Inventory has heard of it
        if any(one["receipt_id"] == command for one in now["receipts"]):
            return
        open_ = {line["line_id"]: number(line["open"]) for line in now["lines"]}
        for line in event["lines"]:
            if line["quantity"] > open_.get(line["line"], 0):
                raise Refused(f"{line['quantity']} {line['sku']} came, but NABS expects only {open_.get(line['line'], 0)}")
        self.nabs.call("POST", path, {"command_id": command, "received_on": event["at"][:10], "lines": [
            {"line_id": line["line"], "quantity": ea(line["quantity"]), "location_id": self.shelves[None]} for line in event["lines"]]})

    def shelved(self, event):
        """From the gate to the shelf where NABS already has this article, else to its own."""
        gate, held = self.shelves[None], self.places(event["sku"])
        shelf = next((one["location_id"] for one in held["shelves"] if one["location_id"] != gate), self.shelves.get(event["sku"], self.shelves[""]))
        move = {"command_id": name_id(event["truck"], event["line"], "shelf"), "sku": event["sku"], "quantity": ea(event["quantity"]), "from_location_id": gate, "to_location_id": shelf}
        status, answer = self.nabs.ask("POST", "/inventory/shelf-moves", move)
        if status == 409 and str(answer.get("type")).endswith("inventory-shelf-short"):  # production has used some of it meanwhile
            left = next((number(one["quantity"]) for one in held["shelves"] if one["location_id"] == gate), 0)
            if not left:
                return "kept", "used before it was put away"
            status, answer = self.nabs.ask("POST", "/inventory/shelf-moves", move | {"command_id": name_id(event["truck"], event["line"], "rest"), "quantity": ea(left)})
        if status >= 300:
            raise Refused(f"{status} {Nabs.reason(answer)}")

    def announced(self, event):
        """The supplier names a new day for what was missing. NABS has one date for the order and its lines."""
        if event["due"] < str(self.today()):
            return "kept", "the day is over"
        path, command = f"/procurement/order-purchase-orders/{event['purchase']}", name_id(event["truck"], "confirmation")
        now = self.nabs.call("GET", path)
        self.nabs.call("POST", path + "/supplier-confirmation", {"command_id": command, "expected_revision": now["revision"], "delivery_date": event["due"]})

    def shipped(self, event):
        path = f"/inventory/sales-orders/{event['sales']}/shipments"
        now, command = self.nabs.call("GET", path), name_id(event["job"], "shipment")
        if any(one.get("shipment_id") == command for one in now["shipments"]):
            return
        lines = [{"line_id": line["line_id"], "quantity": line["ready"]} for line in now["lines"] if number(line["ready"])]
        if not lines:
            raise Refused("nothing is ready to ship yet")
        self.nabs.call("POST", path, {"command_id": command, "shipped_on": event["at"][:10], "lines": lines})

    # ---- the shop floor ----

    def begun(self, event):
        self.step(event, "begun", {"begun": True, "day": event["at"][:10]})

    def done(self, event):
        self.step(event, "done", {"done": True})

    def step(self, event, what, body):
        self.nabs.call("PUT", f"/manufacturing/workload/orders/{event['sales']}/steps/{event['step']}/{what}", body)

    def pieces(self, event):
        status, answer = self.nabs.ask("POST", f"/manufacturing/assembly-orders/{event['job']}/completions", {
            "command_id": name_id(event["job"], "pieces", event["total"]), "quantity": ea(event["quantity"])})
        if status == 409 and answer.get("code") == "inventory_refused" and answer.get("missing"):
            raise Short(answer.get("detail"))
        if status >= 300:
            raise Refused(f"{status} {Nabs.reason(answer)}")

    def scrap(self, event):
        """NABS has no scrap: the raw parts that are gone leave the stock as a correction."""
        self.count(blank(event["sku"]), name_id(event["step"], "scrap"), -event["quantity"],
                   f"Ausschuss {event['number']}: {event['title']}"[:200])

    def worked(self, event):
        """A machine set up or ran, with what it made."""
        return self.works(event, {"to": utc(self.moment(event["since"]) + event["minutes"] * simulation.MINUTE)} | (
            {"good": event["good"], "scrap": event["scrapped"]} if event["phase"] == "run" else {}))

    def works(self, event, end=None):
        """A machine sets up or runs from now on. The first such report begins the step in NABS."""
        return self.machine(event, {"kind": event["phase"], "step": {"order_id": event["sales"], "step_id": event["step"]}} | (end or {}))

    def stops(self, event):
        """A machine stands from now on."""
        return self.machine(event, {"kind": "standstill", "reason": event["reason"]})

    def stopped(self, event):
        return self.machine(event, {"kind": "standstill", "reason": event["reason"], "to": utc(
            self.moment(event["since"]) + event["minutes"] * simulation.MINUTE)})

    def machine(self, event, facts):
        status, answer = self.nabs.ask("PUT", f"/manufacturing/machine-reports/{report_id(event)}", {
            "machine_id": event["machine"], "from": utc(self.moment(event["since"]))} | facts)
        if status == 404 and answer.get("code") == "no_such_step":  # the office has removed it meanwhile; the journal keeps it
            return "kept", "the step is gone in NABS"
        if status >= 300:
            raise Refused(f"{status} {Nabs.reason(answer)}")

    def moment(self, text):
        """A time of the shop, which has the clock of its place."""
        return simulation.moment(text).replace(tzinfo=self.zone).astimezone(datetime.timezone.utc)

    def runs(self, event):
        """Ends a standstill that an earlier version reported for the whole group."""
        self.nabs.call("PUT", f"/manufacturing/machine-groups/{self.groups()[event['group']]}/standstills/{event['standstill']}",
                       {"machines": 1, "since": event["since"][:10], "ended": event["at"][:10]})

    def send(self, kind, event):
        if kind in ("received", "shelved") and not self.shelves:  # goods in has just been switched off
            self.find_shelves()
        return getattr(self, kind)(event)


def utc(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def report_id(event):
    return name_id("machine report", event.get("step", "standstill"), event["machine"], event["since"])


def belongs(step, job, assembly):
    """Whether a step of a customer order is for this assembly order."""
    return step.get("assembly_order_id", assembly["id"]) == assembly["id"] and (
        "assembly_order_id" in step or len(job["assembly_orders"]) == 1 or assembly["number"] in step["title"])


def step_input(step):
    """A step as NABS shows it, as NABS takes it."""
    return {key: step[key] for key in ("id", "title", "group_id", "hours", "piece_minutes", "setup_minutes", "external_days", "start",
                                       "assembly_order_id", "by_hand") if key in step}


class Factory:
    """The shop, its journal and the connector. One thread owns the shop; others only carry reports to NABS."""

    looker = concurrent.futures.ThreadPoolExecutor(1)

    def __init__(self, path, connector, weeks_back=0, clock=None, machines=None, goods_in=False, **shop):
        self.journal, self.connector = Journal(path), connector
        self.clock = clock or (lambda: datetime.datetime.now(connector.zone).replace(tzinfo=None))
        state = self.journal.load()
        if not state:
            began = datetime.datetime.combine(self.clock().date() - weeks_back * 7 * DAY, datetime.time(simulation.SHIFT_START))
            state = simulation.new(min(began, self.clock().replace(second=0, microsecond=0)), name=str(uuid.uuid4()), **shop)
            state |= {"opening": None, "differences": []}
            self.journal.save(state)
        self.shop, self.links = simulation.Shop(state), None
        self.change_over()
        self.goods_in = goods_in
        if moved := yard.switch(self.shop, goods_in):
            self.save(moved)
        links = Links(self.shop, machines)
        self.save(links.changes)
        self.links = links
        self.pool = concurrent.futures.ThreadPoolExecutor(SENDERS)
        self.sending, self.later = {}, {}  # chain -> (report, future), chain -> (when to try again)
        self.away, self.pulled, self.looking, self.checked = None, 0, None, 0
        self.on_change, self.named = lambda: None, False

    def change_over(self):
        """Machines report to NABS themselves. In a journal of a version before that, their time went there as time of people: it
        stays as it is, and the first moment of the new way is written down once. Changes nothing in a journal of this version."""
        if left := self.journal.db.execute("SELECT count(*) FROM reports WHERE kind IN ('time', 'stands') AND status = 'open'").fetchone()[0]:
            raise SystemExit(f"{left} reports are not in NABS yet, and only the version that wrote them can send them. "
                             "Run it once more with --catch-up; see \"Coming from an earlier version\" in shop/README.md.")
        events, known = self.shop.adopt(), "machines_report_since" in self.shop.state
        self.shop.state.setdefault("machines_report_since", self.shop.state["now"])
        if events or not known:
            self.save(events)

    # ---- reports ----

    def events(self, events):
        """What NABS needs to know about each event is written down with it: the shop goes on, the report may wait for hours."""
        found = []
        for event in events:
            job = self.shop.state["jobs"].get(event.get("job"))
            if job:
                event |= {"sales": job["sales"], "number": job["number"], "sku": job["sku"]}
                step = next((one for one in job["steps"] if one["id"] == event.get("step")), None)
                if step:
                    event["title"] = step["title"]
                if event["kind"] == "pieces":
                    job["reported"] = event["total"] = job.get("reported", 0) + event["quantity"]
            found.append(event)
        return found

    def save(self, events=None, settled=()):
        if self.links and events is not None:  # the shop went on, and the machines may have said something
            events = self.links.gather(events)
        self.journal.save(self.shop.state, self.events(events or ()), settled)
        if settled:
            self.on_change()

    def pump(self):
        """Take in what NABS answered and send what comes next. True while something is on its way."""
        settled = []
        for name, (report, future) in list(self.sending.items()):
            if not future.done():
                continue
            del self.sending[name]
            try:
                effects = future.result()
            except Away as error:
                self.is_away(str(error))
                self.later[name] = time.time() + 5
            except Short as error:
                self.is_away(None)
                if report not in self.journal.short():
                    log("waits for material:", error)
                self.journal.short(report, error)
                self.later[name] = time.time() + (PULL if self.clock() - self.shop.now <= DOWN else 2)
                self.on_change()
            except Exception as error:  # refused, or an answer nobody expected: one report must not stop the shop
                if not isinstance(error, Refused):
                    traceback.print_exception(error)
                tries = self.journal.tried(report, str(error) or type(error).__name__)
                self.later[name] = time.time() + min(60, 0.3 * 2 ** tries)
                if tries >= PATIENCE:
                    settled.append((report, "refused", str(error)))
                    self.later.pop(name)
                    log("refused:", name, error)
            else:
                self.is_away(None)
                for effect in effects if isinstance(effects, list) else ():
                    self.effect(*effect)
                settled.append((report, *effects) if isinstance(effects, tuple) else (report, "sent", None))
        if settled:
            self.save(settled=settled)
        now = time.time()
        for report, name, kind, event in self.journal.waiting():
            if name not in self.sending and self.later.get(name, 0) <= now and len(self.sending) < 4 * SENDERS:
                self.later.pop(name, None)
                self.sending[name] = report, self.pool.submit(self.connector.send, kind, json.loads(event))
        return bool(self.sending)

    def is_done(self):
        """Everything is reported, but for what waits for the next delivery."""
        return not self.sending and {report for report, *_ in self.journal.waiting()} <= self.journal.short()

    def is_away(self, why):
        if bool(why) != bool(self.away):
            log(f"NABS is away ({why}). The shop goes on, the reports wait." if why else "NABS is back.")
            self.away = why and {"since": time.time(), "why": why}
            self.on_change()

    def effect(self, what, purchase, order, lines):
        """The supplier delivers a few days later, sometimes too late."""
        if self.goods_in:
            return yard.on_order(self.shop, purchase, order, lines)
        late = self.shop.chance("supplier", purchase).choice(SUPPLIER_LATE)
        due = self.shop.now + (LEAD_DAYS + late) * DAY
        while not self.shop.office(due.date()):
            due += DAY
        self.shop.state["deliveries"].setdefault(purchase, {"due": simulation.text(due.replace(hour=9, minute=30)), "here": False, "late": late})

    # ---- what NABS says ----

    def look(self):
        """Everything the shop needs from NABS, read in one go by another thread."""
        nabs, known = self.connector.nabs, self.shop.state["jobs"]
        groups, load = nabs.call("GET", "/manufacturing/machine-groups"), nabs.call("GET", "/manufacturing/workload?weeks=1")
        groups["public"] = self.public_holidays((groups.get("holidays") or {}).get("calendar"))
        found = {assembly["id"]: (job, assembly) for job in load["jobs"] if job["kind"] == "order" for assembly in job.get("assembly_orders", [])}
        ask = [key for key, job in list(known.items()) if job["status"] not in ("shipped", "cancelled") and key not in found]
        new = [key for key, (job, assembly) in found.items() if key not in known and assembly["quantity"] > assembly["completed"]
               and job["steps_from"] == "person"]
        parts = [key for key, job in list(known.items()) if job["status"] == "material" and key in found] + new
        orders = dict(zip(ask + new, self.pool.map(lambda key: nabs.call("GET", f"/manufacturing/assembly-orders/{key}"), ask + new)))
        stock = dict(zip(parts, self.pool.map(lambda key: nabs.ask("GET", f"/inventory/assembly-orders/{key}"), parts)))
        ready = {key for key, (status, answer) in stock.items()
                 if status == 200 and not any(number(part["outstanding"]) for part in answer["components"])}
        groups["shelves"] = list(self.pool.map(self.connector.stock, PARTS)) if self.goods_in else None
        return groups, found, orders, ready

    def public_holidays(self, calendar):
        """The public holidays of a country or region. NABS tells those of the next twelve months, so that one is asked each day
        and the days before stay."""
        known, today = self.shop.state.get("public") or {}, str(self.clock().date())
        if not calendar or (known.get("calendar"), known.get("asked")) == (calendar, today):
            return known if calendar else None
        code, _, region = calendar.partition("-")
        country = next(one for one in self.connector.nabs.call("GET", "/manufacturing/holiday-calendars")["countries"] if one["code"] == code)
        before = [day for day in known.get("days", ()) if day < today] if known.get("calendar") == calendar else []
        return {"calendar": calendar, "asked": today,
                "days": before + [one["day"] for one in country["days"] if not one.get("regions") or region in one["regions"]]}

    def take(self, seen, busy):
        """Bring the shop in line with NABS. Orders with reports on their way are compared next time."""
        groups, found, orders, ready = seen
        names = {group["id"]: group["name"] for group in groups["groups"]}
        shifts = {one["id"]: one for one in groups.get("shifts", [])}
        jobs, differences = self.shop.state["jobs"], []
        self.shop.state["public"] = groups.get("public")
        if groups.get("shelves"):
            self.shop.state["yard"]["shelves"] = groups["shelves"]
        closed = self.shop.state["closed"] = sorted({*(groups.get("public") or {}).get("days", ()), *(
            str(day) for one in (groups.get("holidays") or {}).get("closed", ()) for day in days(one["from"], one["through"]))})
        for group in groups["groups"]:
            if group["name"] in GROUPS:
                week = [float(hours) for hours in group["hours"]]
                self.shop.state["hours"][group["name"]] = {"week": week, "exceptions": [
                    {"from": one["from"], "through": one["through"], "hours": float(one["hours"]), "only_closed": all_closed(one, week, closed)}
                    | ({"shifts": spans([shifts[own] for own in one["shifts"]])} if "shifts" in one else {}) for one in group.get("exceptions", [])]}
                if "shifts" in group:
                    self.shop.state["hours"][group["name"]]["shifts"] = [spans([shifts[own] for own in day]) for day in group["shifts"]]
                if group["machines"] != GROUPS[group["name"]][0]:
                    differences.append({"number": group["name"], "what": "Maschinen", "shop": GROUPS[group["name"]][0], "nabs": group["machines"]})
        for key, (job, assembly) in found.items():
            steps = [self.step(step, names) for step in job["steps"] if belongs(step, job, assembly)]
            if key not in jobs:
                order = orders.get(key)
                if order and order["sku"] in PARTS and steps and all(step.get("days") or step.get("group") in GROUPS for step in steps):
                    self.shop.job({"id": key, "sales": job["id"], "number": assembly["number"], "order": job["number"], "sku": order["sku"],
                                   "article": assembly["article"], "quantity": assembly["quantity"], "due": job.get("delivery_date") or "9999-12-31",
                                   "finished": assembly["completed"], "reported": assembly["completed"], "steps": steps,
                                   "moving": assembly["quantity"] - assembly["completed"], "batch": (len(steps) - 1) // len(PARTS[order["sku"]][5])})
            else:
                self.compare(jobs[key], job, assembly, steps, key in busy, differences)
        for key, order in orders.items():
            job = jobs.get(key)
            if not job or key in found or job["status"] in ("shipped", "cancelled"):
                continue
            if order["state"] == "cancelled":
                self.shop.cancel(job)
                log(job["number"], "is cancelled in NABS")
            elif key not in busy and job["finished"] != number(order["completed"]):
                differences.append({"number": job["number"], "what": "Fertige Stücke", "shop": job["finished"],
                                    "nabs": number(order["completed"])})
        for key in ready:
            if key in jobs:
                self.shop.material(jobs[key])
        self.shop.state["differences"] = differences

    @staticmethod
    def step(step, names):
        """A work step of NABS as the shop knows it."""
        if step.get("external_days"):
            facts = {"days": step["external_days"]}
        elif step.get("piece_minutes"):
            facts = {"group": names.get(step["group_id"]), "setup": float(step.get("setup_minutes") or 0), "piece": float(step["piece_minutes"])}
        else:
            facts = {"group": names.get(step.get("group_id")), "hours": float(step.get("hours") or step.get("total_hours") or 0)}
        return facts | {"id": step["id"], "title": step["title"], "start": step.get("start"), "begun": "begun" in step, "done": "done" in step}

    def compare(self, job, order, assembly, steps, busy, differences):
        job["due"] = order.get("delivery_date") or "9999-12-31"
        said = {step["id"]: step for step in steps}
        open_steps = [step for step in job["steps"] if not step["begun"] and not step["done"]]
        for own in open_steps:  # what has not begun is as NABS plans it now
            if own["id"] in said:
                new = said[own["id"]]
                own |= {key: new[key] for key in ("title", "group", "setup", "piece", "days", "start") if key in new}
        if busy or job["status"] in ("shipped", "cancelled"):
            return
        if assembly["quantity"] != job["quantity"] and job["finished"] <= assembly["quantity"]:
            log(job["number"], "now", assembly["quantity"], "pieces instead of", job["quantity"])
            job["quantity"] = assembly["quantity"]
            if not any(own["begun"] for own in job["steps"]):  # later, more pieces are made in a batch of their own
                job["moving"] = job["quantity"] - job["finished"]
        gone = [own for own in open_steps if own["id"] not in said]
        known = {own["id"] for own in job["steps"]}
        new = [step for step in steps if step["id"] not in known and (step.get("days") or step.get("group") in GROUPS)]
        for step in new:
            if "hours" in step:
                pieces = job["quantity"] - job["finished"] if job["status"] == "again" else job["quantity"]
                step |= {"setup": 0, "piece": step.pop("hours") * 60 / max(1, pieces), "pieces": pieces}
        if job["status"] == "again":
            if new:
                self.shop.again(job, job["batch"] + 1, job["quantity"] - job["finished"], new)
        elif gone or new:
            log(job["number"], "has other steps in NABS now")
            job["steps"] = [own for own in job["steps"] if own not in gone]
            self.shop.fresh(new)
            order_of = {step["id"]: n for n, step in enumerate(steps)}
            job["steps"] = sorted(job["steps"] + new, key=lambda own: order_of.get(own["id"], -1))
            if job["status"] == "waiting":
                self.shop.ready(job)

        def differs(what, shop, nabs):
            if shop != nabs:
                differences.append({"number": job["number"], "what": what, "shop": shop, "nabs": nabs})
        differs("Fertige Stücke", job["finished"], assembly["completed"])
        for own in job["steps"]:
            if own["id"] in said:
                differs(own["title"] + ": fertig", own["done"], said[own["id"]]["done"])
                if not own["done"]:
                    differs(own["title"] + ": begonnen", own["begun"], said[own["id"]]["begun"])

    def pull(self, wait=False):
        """Look at NABS every minute; the shop does not wait for it."""
        if self.looking is None and (wait or time.time() - self.pulled >= PULL):
            self.reported = self.journal.busy()
            self.pulled, self.looking = time.time(), self.looker.submit(self.look)
        if self.looking and (wait or self.looking.done()):
            looking, self.looking = self.looking, None
            try:
                seen = looking.result()
            except (Away, Refused) as error:
                self.is_away(str(error))
                self.pulled = time.time() - PULL + 5
                return False
            self.is_away(None)
            self.shop.events = []
            self.take(seen, self.reported | self.journal.busy())
            self.checked = time.time()
            self.save(self.shop.events)
            return True

    # ---- running ----

    def tick(self):
        """One round. True while the shop is behind the clock."""
        if not self.named:
            try:
                if not self.shop.state["opening"]:
                    self.shop.state["opening"] = self.connector.prepare()
                    self.save()
                self.connector.name_machines()
                if self.goods_in:
                    self.connector.set_up_shelves()
            except (Away, Refused) as error:
                if not self.shop.state["opening"] and isinstance(error, Refused):
                    raise
                self.is_away(str(error))
                time.sleep(2)
                return True
            self.named = True
        behind = self.clock() - self.shop.now
        if behind <= DOWN:
            self.pump()
            if behind >= simulation.MINUTE:
                self.save(self.shop.advance(self.shop.now + simulation.MINUTE))
                self.on_change()
            self.pull()
            return False
        # Behind the clock, at the start or after a pause: the shop and NABS go step by step, so that orders keep their sequence.
        while self.pump() or self.away and self.journal.waiting():
            time.sleep(0.01 if not self.away else 0.5)
        if self.pull(wait=True):
            self.save(self.shop.advance(min(self.shop.now + CATCH_UP * simulation.MINUTE, self.clock())))
        else:
            time.sleep(1)
        return True

    def run(self):
        behind = True
        while True:
            now = self.tick()
            if behind and not now:
                log("The shop is at the present minute.")
            behind = now
            if not now:
                time.sleep(0.5)


def spans(shifts):
    """When a machine works on a day with these shifts, in minutes since midnight, as many as NABS plans: time that two shifts
    share counts once, also of the morning with the night before, and every break is taken off. Nobody knows where a break lies:
    here at the end of its shift, before the next one takes over."""
    clock, covered = {}, []
    for shift in shifts:
        start, end = (int(shift[key][:2]) * 60 + int(shift[key][3:]) for key in ("from", "to"))
        minutes = range(start, end + (1440 if end <= start else 0))
        covered.append({minute % 1440 for minute in minutes})
        for minute in minutes:
            clock[minute % 1440] = min(minute, clock.get(minute % 1440, minute))
    for n, shift in enumerate(shifts):
        alone = covered[n].difference(*covered[:n], *covered[n + 1:])
        end = int(shift["to"][:2]) * 60 + int(shift["to"][3:])
        last = sorted(clock, key=lambda minute: (minute not in alone, (end - 1 - minute) % 1440))
        for minute in last[:shift.get("break_minutes", 0)]:
            del clock[minute]
    found = []
    for minute in sorted(clock.values()):
        if found and found[-1][1] == minute:
            found[-1][1] += 1
        else:
            found.append([minute, minute + 1])
    return found


def days(first, last):
    day, last = datetime.date.fromisoformat(first), datetime.date.fromisoformat(last)
    while day <= last:
        yield day
        day += DAY


def all_closed(exception, week, closed):
    """A period only of days on which the group is closed: overtime on a Saturday or a holiday. NABS looks at its first week."""
    return not any(week[day.weekday()] and str(day) not in closed for day in itertools.islice(days(exception["from"], exception["through"]), 7))
