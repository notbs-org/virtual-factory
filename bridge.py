#!/usr/bin/env python3
"""Make the open pieces of one assembly order on a line and report each good piece to NABS.

    python3 bridge.py AO-00000007

A person starts it with the number of an assembly order. It needs these variables:

    NABS_URL           https://erp.example.com
    NABS_TOKEN_URL     https://erp.example.com/realms/nabs/protocol/openid-connect/token
    NABS_CLIENT_ID, NABS_CLIENT_SECRET     an API access
    NABS_TENANT, NABS_ORGANIZATION         the company
    MQTT_HOST, MQTT_PORT, MQTT_TOPIC       127.0.0.1, 1883 and oip unless set

It keeps no state of its own. The job's name on the line holds how many pieces NABS had when the
job began, so after a restart the line's count and NABS say what is left to report. Each piece is
one command whose ID follows from the order and the piece's number: sent twice, it is booked once.
"""

import json
import os
import queue
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import paho.mqtt.client as mqtt

NAMESPACE = uuid.UUID("5f0c1f0e-6f43-4a53-9d0a-7f1f3b8f2c11")
RETRY_SECONDS = 2
START_AGAIN_SECONDS = 5


class Stop(Exception):
    """Nothing more can be done without a person."""


class Nabs:
    def __init__(self, env):
        self.env = env
        self.token = None

    def _send(self, url, data, headers):
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read())
            except ValueError:
                return error.code, {}

    def _login(self):
        status, answer = self._send(self.env["NABS_TOKEN_URL"], urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "client_id": self.env["NABS_CLIENT_ID"],
            "client_secret": self.env["NABS_CLIENT_SECRET"],
        }).encode(), {"Content-Type": "application/x-www-form-urlencoded"})
        if status in (400, 401, 403):
            raise Stop(f"NABS refused the API access ({status}); check its ID and secret")
        if status != 200:
            raise OSError(f"sign-in answered {status}")
        self.token = answer["access_token"]

    def call(self, path, body=None):
        """The answer; waits while NABS is away, stops when it refuses."""
        renewed = False
        while True:
            try:
                if self.token is None:
                    self._login()
                status, answer = self._send(
                    self.env["NABS_URL"].rstrip("/") + "/v1/manufacturing/assembly-orders" + path,
                    None if body is None else json.dumps(body).encode(),
                    {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                     "X-Nabs-Tenant": self.env["NABS_TENANT"],
                     "X-Nabs-Organization": self.env["NABS_ORGANIZATION"]})
            except (OSError, ValueError) as error:  # no connection, or half an answer
                status, answer = 503, {"detail": str(error)}
            if status in (200, 201):
                return answer
            if status == 401 and not renewed:
                renewed, self.token = True, None
                continue
            if status == 429 or status >= 500:
                print(f"NABS does not answer ({answer.get('detail') or status}), trying again")
                time.sleep(RETRY_SECONDS)
                continue
            missing = ", ".join(f"{part['quantity']['value']} x {part['sku']}"
                                for part in answer.get("missing", []))
            raise Stop(f"NABS refused ({status}): {answer.get('detail') or 'no reason given'}"
                       + (f" Missing: {missing}" if missing else ""))

    def order(self, number):
        items = self.call("?" + urllib.parse.urlencode({"number": number}))["items"]
        if not items:
            raise Stop(f"There is no assembly order {number}")
        return items[0]

    def report_piece(self, order):
        """Report the next piece; the order as it stands afterwards."""
        piece = pieces(order, "completed") + 1
        return self.call(f"/{order['id']}/completions", {
            "command_id": str(uuid.uuid5(NAMESPACE, f"{order['id']}/{piece}")),
            "quantity": {"value": "1", "unit": "EA"},
        })


class Line:
    """The line's PLC over MQTT, in the layout Open Industry Project publishes."""

    def __init__(self, host, port, topic):
        self.topic = topic
        self.messages = queue.Queue()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self._connected
        self.client.on_disconnect = lambda *_: self.messages.put(("status", "unreachable"))
        self.client.on_message = lambda _client, _data, message: self.messages.put(
            (message.topic.rsplit("/", 1)[-1], message.payload.decode(errors="replace")))
        self.client.reconnect_delay_set(1, 5)
        self.client.connect_async(host, port, keepalive=15)
        self.client.loop_start()

    def _connected(self, client, _data, _flags, reason, _properties):
        if reason.is_failure:
            self.messages.put(("status", f"refused by the broker: {reason}"))
            return
        client.subscribe([(f"{self.topic}/status", 0), (f"{self.topic}/tags/Report", 0)])

    def offer(self, job, target):
        # In this order a cut connection never leaves a new job with the last one's target:
        # the line starts nothing under a name it already had.
        for name, value in (("JobId", job), ("Target", target), ("Start", "true")):
            self.client.publish(f"{self.topic}/set/{name}", value)


def pieces(order, field):
    return int(order[field]["value"])


def parse_report(text):
    """(job, good pieces, state) of the line's report, or None."""
    found = re.fullmatch(r"([^;]*);(\d+);(idle|running|done)", text)
    return found and (found[1], int(found[2]), found[3])


def job_of(number, text):
    """How many pieces NABS had when the job named `text` began, if it is one of this order."""
    order, _, before = text.partition(":")
    return int(before) if order == number and before.isdigit() else None


def book(nabs, order, made):
    """Report pieces until NABS has `made` of them."""
    if pieces(order, "completed") > made:
        raise Stop(f"NABS has {pieces(order, 'completed')} finished pieces, the line only {made}: "
                   "somebody reported pieces by hand. Compare both before going on")
    while pieces(order, "completed") < made:
        order = nabs.report_piece(order)
        print(f"{order['assembly_order_number']}: {order['completed']['value']} of "
              f"{order['quantity']['value']}", flush=True)
    return order


def make(nabs, line, number):
    order = nabs.order(number)
    number = order["assembly_order_number"]
    status = report = None
    following = False  # the line has taken the job of this run
    offered = None
    while order["state"] == "open":
        try:
            kind, text = line.messages.get(timeout=1)
        except queue.Empty:
            kind = text = None
        if kind == "status" and text != status:
            status = text
            print(f"Line: {status}", flush=True)
        elif kind == "Report":
            report = parse_report(text)
        if report is None:
            continue
        name, good, state = report
        before = job_of(number, name)
        if before is not None:
            order = book(nabs, order, before + good)
            if state == "running":
                following = True
                continue
            if following and order["state"] == "open":
                raise Stop("The line is done, but the order still has open pieces")
        if status != "running" or order["state"] != "open":
            continue
        if state == "running":
            raise Stop(f"The line is busy with {name}")
        if following:
            raise Stop("The line was restarted and forgot its job. "
                       "Start this program again to make the remaining pieces")
        # The line is free. Offer the job again if a message was lost; the line takes it once.
        if offered is None or time.monotonic() - offered >= START_AGAIN_SECONDS:
            offered = time.monotonic()
            line.offer(f"{number}:{pieces(order, 'completed')}", pieces(order, "open"))
    if order["state"] != "completed":
        raise Stop(f"{number} is {order['state']}")
    print(f"{number}: complete", flush=True)


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    names = ("NABS_URL", "NABS_TOKEN_URL", "NABS_CLIENT_ID", "NABS_CLIENT_SECRET", "NABS_TENANT",
             "NABS_ORGANIZATION")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        sys.exit("Set " + ", ".join(missing))
    try:
        line = Line(os.environ.get("MQTT_HOST", "127.0.0.1"),
                    int(os.environ.get("MQTT_PORT", "1883")), os.environ.get("MQTT_TOPIC", "oip"))
        make(Nabs(os.environ), line, sys.argv[1])
    except Stop as reason:
        sys.exit(str(reason))
    except KeyboardInterrupt:
        sys.exit("Stopped. The line goes on; start again with the same order to follow it")


if __name__ == "__main__":
    main()
