#!/usr/bin/env python3
"""Make the open pieces of one assembly order on a line and report each good piece to NABS.

    python3 bridge.py AO-00000007

A person starts it with the number of an assembly order. It needs these variables:

    NABS_URL           https://erp.example.com
    NABS_TOKEN_URL     https://erp.example.com/realms/nabs/protocol/openid-connect/token
    NABS_CLIENT_ID, NABS_CLIENT_SECRET     an API access
    NABS_TENANT, NABS_ORGANIZATION         the company
    MQTT_HOST, MQTT_PORT, MQTT_TOPIC       127.0.0.1, 1883 and oip unless set

With --anyway it makes all open pieces although the customer order asks for fewer.

It keeps no state of its own. The job's name on the line holds how many pieces NABS had when the
job began, so after a restart the line's count and NABS say what is left to report. Each piece is
one command whose ID follows from the order, line topic and piece number: sent twice, it is booked once.

The line runs only while this program renews its release. It does so as long as NABS answers, every
piece is booked and nobody changed the order. What it prints is for the people at the line, in German.
"""

import json
import os
import queue
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from decimal import Decimal

import paho.mqtt.client as mqtt

NAMESPACE = uuid.UUID("5f0c1f0e-6f43-4a53-9d0a-7f1f3b8f2c11")
RETRY_SECONDS = 2
OFFER_AGAIN_SECONDS = 5
RENEW_SECONDS = 1  # program.st pauses the line 5 seconds after the last renewal
CHECK_SECONDS = 3
RIGHTS = ("manufacturing.assembly-order.read, manufacturing.assembly-order.complete, "
          "inventory.reservation.read, master-data.article.read, sales.order.read")
CLEAR = ("die Linie leeren (im Simulator Stop, dann Play) und dieses Programm neu starten. "
         "Es fertigt dann, was in NABS noch offen ist.")


def say(text):
    print(text, flush=True)


class Stop(Exception):
    """Nothing more can be done without a person."""


class Refused(Exception):
    """NABS said no; its answer."""

    def __init__(self, answer):
        super().__init__(answer.get("detail") or "ohne Angabe von Gründen")


class Nabs:
    def __init__(self, env, line):
        self.env = env
        self.line = line
        self.token = None

    def _send(self, url, data, headers):
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read())
            except ValueError:
                return error.code, {}
        except urllib.error.URLError as error:
            if isinstance(error.reason, ssl.SSLCertVerificationError):
                raise Stop("Dem Zertifikat von NABS wird nicht vertraut. Bitte SSL_CERT_FILE auf die Datei "
                           "ca.pem der Installation setzen und neu starten.") from error
            raise

    def _login(self):
        status, answer = self._send(self.env["NABS_TOKEN_URL"], urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "client_id": self.env["NABS_CLIENT_ID"],
            "client_secret": self.env["NABS_CLIENT_SECRET"],
        }).encode(), {"Content-Type": "application/x-www-form-urlencoded"})
        if status in (400, 401, 403):
            raise Stop("NABS nimmt die Zugangsdaten nicht an. Bitte NABS_CLIENT_ID und NABS_CLIENT_SECRET "
                       "prüfen und neu starten.")
        if status != 200:
            raise OSError("no sign-in")
        self.token = answer["access_token"]

    def call(self, path, body=None):
        """The answer; waits and pauses the line while NABS is away."""
        renewed = away = False
        while True:
            try:
                if self.token is None:
                    self._login()
                status, answer = self._send(
                    self.env["NABS_URL"].rstrip("/") + "/v1" + path,
                    None if body is None else json.dumps(body).encode(),
                    {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                     "X-Nabs-Tenant": self.env["NABS_TENANT"],
                     "X-Nabs-Organization": self.env["NABS_ORGANIZATION"]})
            except (OSError, ValueError):  # no connection, or half an answer
                status, answer = 503, {}
            if status == 401 and not renewed:
                renewed, self.token = True, None
                continue
            if status == 429 or status >= 500:
                if not away:
                    away = True
                    self.line.pause()
                    say("NABS ist nicht erreichbar. Die Linie pausiert, es geht nichts verloren. Sobald NABS "
                        "wieder da ist, geht es von selbst weiter. Dauert es länger, bitte in der IT melden.")
                time.sleep(RETRY_SECONDS)
                continue
            if away:
                say("NABS ist wieder da.")
            if status in (200, 201):
                return answer
            if status in (401, 403):
                raise Stop(f"Dem Zugang fehlt ein Recht in NABS. Er braucht: {RIGHTS}. "
                           "Bitte in der Administration ergänzen lassen und neu starten.")
            raise Refused(answer)

    def find(self, number):
        items = self.call("/manufacturing/assembly-orders?" + urllib.parse.urlencode({"number": number}))["items"]
        if not items:
            raise Stop(f"Den Montageauftrag {number} gibt es in NABS nicht. Bitte die Nummer prüfen.")
        return items[0]

    def order(self, order):
        return self.call(f"/manufacturing/assembly-orders/{order['id']}")

    def customer_order(self, order):
        """The customer order, the pieces it wants of this order's line, and the line's assembly orders.

        The pieces are None for a part built beforehand: the customer order has no such line.
        """
        sales = self.call(f"/sales/orders/{order['sales_order_id']}")
        wanted = [pieces(line, "quantity") for line in sales["lines"] if line["id"] == order["line_id"]]
        siblings, after = [], None
        while True:
            query = {"sales_order_id": order["sales_order_id"]} | ({"after": after} if after else {})
            page = self.call("/manufacturing/assembly-orders?" + urllib.parse.urlencode(query))
            siblings += [item for item in page["items"] if item["line_id"] == order["line_id"]]
            after = page["next_after"]
            if not after:
                return sales, wanted[0] if wanted else None, siblings

    def parts(self, order):
        """How many more pieces the reserved parts are enough for, and the parts that are short."""
        stock = self.call(f"/inventory/assembly-orders/{order['id']}")["components"]
        enough = min(int(Decimal(part["reserved"]["value"]) // Decimal(part["per_unit"]["value"])) for part in stock)
        return enough, [part for part in stock if Decimal(part["outstanding"]["value"])]

    def report_piece(self, order, piece):
        """Report this piece of the line; the order as it stands afterwards."""
        return self.call(f"/manufacturing/assembly-orders/{order['id']}/completions", {
            "command_id": command(order, piece, self.line.booking_topic),
            "quantity": {"value": "1", "unit": "EA"},
        })


class Line:
    """The line's PLC over MQTT, in the layout Open Industry Project publishes."""

    def __init__(self, host, port, topic, *, booking_topic=None):
        self.topic = topic
        # Live cells isolate MQTT traffic per session, but keep the same identity on retry.
        self.booking_topic = topic if booking_topic is None else booking_topic
        self.ours = False  # it has the job of this run, so this program may release it
        self.renewals = 0
        self.renewed = 0.0
        self.messages = queue.Queue()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self._connected
        self.client.on_connect_fail = lambda *_: self.messages.put(("broker", "gone"))
        self.client.on_disconnect = lambda *_: self.messages.put(("broker", "gone"))
        self.client.on_message = lambda _client, _data, message: self.messages.put(
            (message.topic.rsplit("/", 1)[-1], message.payload.decode(errors="replace")))
        self.client.reconnect_delay_set(1, 5)
        self.client.connect_async(host, port, keepalive=15)
        self.client.loop_start()

    def _connected(self, client, _data, _flags, reason, _properties):
        if reason.is_failure:
            self.messages.put(("broker", "gone"))
            return
        self.messages.put(("broker", "there"))
        client.subscribe([(f"{self.topic}/status", 0), (f"{self.topic}/tags/Report", 0)])

    def offer(self, job):
        self.client.publish(f"{self.topic}/set/Order", job)

    def renew(self):
        """Let the line run on for a few seconds. A lost message only pauses it."""
        if time.monotonic() - self.renewed >= RENEW_SECONDS:
            self.renewed = time.monotonic()
            self.renewals += 1
            self.client.publish(f"{self.topic}/set/Release", self.renewals)

    def pause(self):
        """At once, and never another order's job. If the message is lost, the release runs out."""
        if self.ours:
            self.client.publish(f"{self.topic}/set/Release", 0)

    def settle(self, good):
        """Pause, and how many good pieces the job has once the line stands; None without an answer.

        `good` is what it had if it already stands, else None.
        """
        self.pause()
        until = time.monotonic() + (7 if good is None else 1)
        while time.monotonic() < until:
            try:
                kind, text = self.messages.get(timeout=max(0.01, until - time.monotonic()))
            except queue.Empty:
                break
            report = parse_report(text) if kind == "Report" else None
            if report and report[2] != "running":
                good, until = report[1], min(until, time.monotonic() + 1)
        return good

    def leave(self):
        self.client.disconnect()  # after what is still to be sent
        self.client.loop_stop()


def pieces(order, field):
    return int(order[field]["value"])


def command(order, piece, topic):
    return str(uuid.uuid5(NAMESPACE, f"{order['id']}/{topic}/{piece}"))


def parse_report(text):
    """(job, good pieces, state) of the line's report, or None."""
    found = re.fullmatch(r"(.*);(\d+);(idle|running|held|done)", text)
    return found and (found[1], int(found[2]), found[3])


def job_of(number, text):
    """How many pieces NABS had when the job named `text` began, if it is one of this order."""
    found = re.fullmatch(r"\d+;(.+);(\d+)", text)
    return int(found[2]) if found and found[1] == number else None


def booked_since(order, before, topic):
    """(pieces of the line, pieces somebody else reported) in NABS since it had `before`."""
    ours = {command(order, piece, topic) for piece in range(1, pieces(order, "completed") + 1)}
    line = others = seen = 0
    for completion in order["completions"]:
        count = pieces(completion, "quantity")
        seen += count
        if seen <= before:
            continue
        if completion["command_id"] in ours:
            line += count
        else:
            others += count
    return line, others


class Run:
    """One assembly order on the line."""

    def __init__(self, nabs, line, number, anyway=False):
        self.nabs, self.line, self.anyway = nabs, line, anyway
        self.order = nabs.find(number)
        self.number = self.order["assembly_order_number"]
        self.wanted = None  # what the customer order asked for when this run began
        self.before = None  # what NABS had when the line's job began
        self.good = 0
        self.stands = False
        self.job = None  # what it last offered to the line
        self.enough = 0  # the pieces NABS has parts for
        self.checked = 0.0
        self.broker = self.status = self.told = None
        self.quiet_since = time.monotonic()  # when the broker or the line last changed

    def check_progress(self):
        # A reversal reduces 'completed' but leaves the original command in the ledger.
        if self.order.get("take_backs"):
            self.line.pause()
            raise Stop(f"Für {self.number} wurden Fertigmeldungen zurückgenommen. "
                       "Bitte nachzählen und den Auftrag im Büro abgleichen. Keine automatische Fortsetzung.")
        if self.order["state"] == "completed" and self.line.ours:
            # A piece already at the eye can still be counted while the line stops.
            self.settle()
            say(f"{self.number} ist in NABS fertig. Vor dem nächsten Auftrag die Linie leeren "
                "(im Simulator Stop, dann Play).")
        if self.before is None:
            return
        done, others = self.booked()
        if self.order["state"] == "completed" and self.good > done:
            raise Stop(f"Der Auftrag {self.number} ist in NABS schon voll. "
                       "Weitere Stücke konnten nicht gebucht werden. Bitte nachzählen und im Büro klären.")
        if others:
            self.line.pause()
            raise Stop(f"In NABS wurde{'n' if others > 1 else ''} {others} Stück von Hand oder von einer anderen Linie "
                       "gemeldet, während der Auftrag auf der Linie war. "
                       "Bitte die fertigen Stücke nachzählen. Hat NABS zu wenig, die fehlenden dort melden. "
                       f"Danach {CLEAR}")
        return done

    def look(self, first=False):
        """Read the orders again; stop when a person changed them."""
        self.order = self.nabs.order(self.order)
        self.check_progress()
        if self.order["state"] == "completed":
            return
        sales, wanted, siblings = self.nabs.customer_order(self.order)
        self.checked = time.monotonic()
        name = f"Kundenauftrag {sales.get('order_number') or self.order['sales_order_number']}"
        if sales["status"] == "cancelled" or self.order["state"] == "cancelled":
            raise Stop(f"Der {name} ist storniert. Für {self.number} wird nichts mehr gefertigt. Bitte im Büro "
                       "klären, was mit den gefertigten Stücken geschieht, und die Linie leeren (im Simulator "
                       "Stop, dann Play).")
        planned = [(item["assembly_order_number"],
                    pieces(item, "completed" if item["state"] == "cancelled" else "quantity"))
                   for item in siblings]
        total = sum(count for _, count in planned)
        orders = " und ".join(f"{number} über {count}" for number, count in planned)
        together = f", zusammen {total}" if len(planned) > 1 else ""
        if first:
            self.wanted = wanted
            if wanted is not None and total > wanted and self.order["state"] == "open":
                text = f"Der {name} braucht nur {wanted} Stück, geplant sind mehr: {orders}{together}."
                if not self.anyway:
                    raise Stop(f"{text} Bitte im Büro klären. Sollen trotzdem alle gefertigt werden, mit "
                               "--anyway neu starten.")
                say(f"{text} Es werden trotzdem alle gefertigt, wie beim Start gewünscht.")
        elif wanted != self.wanted:
            raise Stop(f"Der {name} wurde von {self.wanted} auf {wanted or 0} Stück geändert, geplant ist: "
                       f"{orders}{together}. Bitte im Büro klären, wie viele gefertigt werden sollen, "
                       "und dann neu starten.")
        if self.order["state"] == "open":
            self.enough, short = self.nabs.parts(self.order)
            if not self.enough and not first:  # first hear what the line still has to book
                names = {item["sku"]: item["name"] for item in self.order["components"]}
                parts = ", ".join(f"{amount(part['outstanding'])} {names.get(part['sku'], '')} ({part['sku']})"
                                  for part in short)
                raise Stop(f"Für die übrigen {pieces(self.order, 'open')} Stück fehlen Teile: {parts}. Bitte die "
                           "Teile in NABS als Wareneingang buchen und dann neu starten.")

    def booked(self):
        return booked_since(self.order, self.before, self.line.booking_topic)

    def book(self):
        """Report pieces until NABS has all the line made."""
        done = self.check_progress()
        while done < self.good:
            try:
                self.order = self.nabs.report_piece(self.order, self.before + done + 1)
            except Refused as refusal:
                self.line.pause()  # do not run on while re-reading the remaining quantity
                self.look()  # cancelled, changed or without parts says more than the refusal
                raise Stop(f"NABS hat das Stück nicht angenommen: {refusal}. Bitte im Büro klären und dann neu "
                           "starten.") from refusal
            done = self.check_progress()
            say(f"{self.number}: {self.order['completed']['value']} von {self.order['quantity']['value']} Stück")

    def hear(self):
        """The next message of the line, at most a second's wait; the line's report if it is one."""
        try:
            kind, text = self.line.messages.get(timeout=0.5)
        except queue.Empty:
            kind = text = None
        # A broker that ends says first that the line is gone, so wait before blaming the line.
        if self.broker == "there" and self.status != "running" and self.told != "off" and (
                time.monotonic() - self.quiet_since > (5 if self.status is None else 2)):
            self.told = "off"
            say("Die Linie ist aus. Bitte im Simulator Play drücken und die MQTT-Verbindung prüfen.")
        if kind == "broker" and text != self.broker:
            lost, self.broker = self.broker == "there", text
            self.status, self.told, self.quiet_since = None, None, time.monotonic()
            if text == "gone":
                say("Der Broker (Vermittler zwischen Programm und Linie) ist nicht erreichbar."
                    + (" Die Linie pausiert nach wenigen Sekunden von selbst." if lost else "")
                    + " Bitte den Broker starten (docker compose up -d). Danach geht es von selbst weiter.")
        elif kind == "status" and text != self.status:
            self.status, self.quiet_since = text, time.monotonic()
            if text == "running" and self.told != "on":
                self.told = "on"
                say("Die Linie ist verbunden.")
        return parse_report(text) if kind == "Report" else None

    def observe(self, report):
        name, good, state = report
        before = job_of(self.number, name)
        self.line.ours = before is not None and state in ("running", "held")
        if before is not None:
            self.before, self.good, self.stands = before, good, state == "held"
        return before

    def make(self):
        self.look(first=True)
        report = offered = None
        if self.order["state"] == "completed":
            # The bridge may have lost the final reply before it could pause a shortened job.
            until = time.monotonic() + 2
            while report is None and time.monotonic() < until:
                report = self.hear()
            if report is not None and self.observe(report) is not None:
                self.check_progress()
        following = False  # the line has taken the job of this run
        while self.order["state"] == "open":
            report = self.hear() or report
            if report is not None:
                name, _, state = report
                before = self.observe(report)
            if time.monotonic() - self.checked >= CHECK_SECONDS:
                self.look()
                if self.order["state"] == "completed":
                    break
            if report is None:
                continue
            if before is not None:
                self.book()
                if self.line.ours:
                    following, offered = True, None
                    if self.status == "running" and self.order["state"] == "open":
                        self.line.renew()
                    continue
            if self.status != "running" or self.order["state"] != "open":
                continue
            if state in ("running", "held"):
                raise Stop(f"Auf der Linie ist noch ein anderer Auftrag ({name.split(';')[1]}). Bitte erst den zu "
                           "Ende bringen oder die Linie leeren (im Simulator Stop, dann Play).")
            if following and before is None:
                raise Stop("Die Linie wurde neu gestartet und hat ihren Zähler verloren. NABS hat "
                           f"{self.order['completed']['value']} Stück. Bitte nachzählen, fehlende Stücke in NABS "
                           "melden und dann neu starten.")
            # The line is free. Offer the job again if a message was lost; the line takes it once.
            if offered is None or time.monotonic() - offered >= OFFER_AGAIN_SECONDS:
                offered = time.monotonic()
                self.look()  # only as many as there are parts for; after them the line is free again
                if self.order["state"] != "open":
                    continue
                left = pieces(self.order, "open")
                job = f"{min(left, self.enough)};{self.number};{pieces(self.order, 'completed')}"
                if job != self.job and self.enough < left:
                    say(f"Teile sind für {self.enough} von {left} Stück da. Die Linie fertigt erst diese.")
                self.job, self.before = job, None
                self.line.offer(job)
        if self.order["state"] != "completed":
            raise Stop(f"{self.number} ist storniert.")
        say(f"{self.number}: fertig")

    def settle(self):
        good = self.line.settle(self.good if self.stands else None)
        self.line.ours = False  # no more releases or second wait for this job
        if good is None:
            say("Die Linie antwortet nicht. Sie pausiert nach wenigen Sekunden von selbst.")
        else:
            say("Die Linie pausiert.")
            self.good = max(self.good, good)

    def standing(self):
        """Where line and NABS stand once the line has paused."""
        if self.before is None:
            return ""
        if self.line.ours:
            self.settle()
        nabs = self.order["completed"]["value"]
        text = f"Stand: NABS hat {nabs} Stück, die Linie {self.before + self.good}."
        if self.order.get("take_backs"):
            return text
        line, others = self.booked()
        if others:
            text += f" Davon in NABS von Hand oder von einer anderen Linie gemeldet: {others}."
        if self.good > line:
            text += f" Von der Linie noch nicht in NABS gebucht: {self.good - line}."
        return text


def amount(quantity):
    unit = {"EA": "×", "M": "m", "KG": "kg"}.get(quantity["unit"], quantity["unit"])
    return f"{quantity['value'].replace('.', ',')} {unit}"


def main():
    arguments = sys.argv[1:]
    anyway = "--anyway" in arguments
    arguments = [argument for argument in arguments if argument != "--anyway"]
    if len(arguments) != 1 or arguments[0].startswith("-"):
        sys.exit(__doc__)
    names = ("NABS_URL", "NABS_TOKEN_URL", "NABS_CLIENT_ID", "NABS_CLIENT_SECRET", "NABS_TENANT",
             "NABS_ORGANIZATION")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        sys.exit("Bitte setzen: " + ", ".join(missing))
    line = Line(os.environ.get("MQTT_HOST", "127.0.0.1"),
                int(os.environ.get("MQTT_PORT", "1883")), os.environ.get("MQTT_TOPIC", "oip"))
    run = None
    try:
        run = Run(Nabs(os.environ, line), line, arguments[0], anyway)
        run.make()
    except (Stop, Refused, KeyboardInterrupt) as reason:
        text = ("Beendet. Zum Weitermachen mit demselben Auftrag neu starten."
                if isinstance(reason, KeyboardInterrupt) else
                f"NABS hat abgelehnt: {reason}. Bitte im Büro klären." if isinstance(reason, Refused) else
                str(reason))
        sys.exit("\n".join(filter(None, (run and run.standing(), text))))
    finally:
        line.leave()


if __name__ == "__main__":
    main()
