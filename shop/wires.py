"""The protocols between the machines and us, both ends of each: OPC UA (asyncua), MQTT (paho-mqtt) and REST (HTTP and JSON).

`show` is the machine's end: what it shows from now on, or a message; None for a broken connection. `ask` and `listen` are our
end: one look at one machine, and everything that arrived. `listen` gives None if it cannot tell whether everything arrived.
"""
import asyncio
import datetime
import http.client
import http.server
import json
import logging
import queue
import threading
import urllib.parse

from shop.simulation import moment

WAIT = 5  # seconds


def address(facts, protocol, port):
    host, _, own = str(facts.get(protocol, "")).partition(":")
    return host or "127.0.0.1", int(own or port)


def slug(name):
    return name.lower().replace(" ", "-").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")


class Rest:
    """Looks: the machine has a small web server. Events: the machine calls ours."""

    def __init__(self, facts, _, links):
        self.links, self.shown, self.inbox, self.failed = links, {}, queue.SimpleQueue(), False
        self.paths = {f"/machines/{slug(link.name)}": key for key, link in links.items()}
        self.path = {key: path for path, key in self.paths.items()}
        wire = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True

            def log_message(self, *_):
                pass

            def answer(self, status, body=b"{}"):
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):  # the machine's end
                key = wire.paths.get(self.path)
                if not key or wire.links[key].mode == "event":
                    return self.answer(404)
                shown = wire.shown.get(key)
                self.answer(503 if shown is None else 200, json.dumps(shown or {}).encode())

            def do_POST(self):  # our end
                body, key = self.rfile.read(int(self.headers.get("Content-Length", 0))), wire.paths.get(self.path)
                if not key or wire.links[key].mode == "poll":
                    return self.answer(404)
                try:
                    wire.inbox.put((key, wire.links[key].decode(json.loads(body)) if body != b"null" else None))
                except ValueError as error:
                    return self.answer(400, json.dumps({"error": str(error)}).encode())
                self.answer(200)

        host, port = address(facts, "rest", 8096)
        self.server = http.server.ThreadingHTTPServer((host, port), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.http = http.client.HTTPConnection(host, self.server.server_port, timeout=WAIT)

    def request(self, method, key, body=None):
        for last in (False, True):
            try:
                self.http.request(method, self.path[key], body, {"Content-Type": "application/json"})
                answer = self.http.getresponse()
                return answer.status, answer.read()
            except (OSError, http.client.HTTPException):
                self.http.close()
                if last:
                    raise

    def show(self, key, view):
        shown = view and self.links[key].encode(view)
        if self.links[key].mode == "poll":
            self.shown[key] = shown
        else:
            try:
                status, answer = self.request("POST", key, json.dumps(shown).encode())
                if status != 200:
                    logging.warning("a message nobody understands: %s", answer.decode())
            except (OSError, http.client.HTTPException):
                self.failed = True

    def ask(self, key):
        try:
            status, body = self.request("GET", key)
            return self.links[key].decode(json.loads(body)) if status == 200 else None
        except (OSError, ValueError, http.client.HTTPException):
            return None

    def listen(self):
        if self.failed:
            self.failed = False
            return None
        found = []
        while not self.inbox.empty():
            found.append(self.inbox.get())
        return found

    def stop(self):
        self.http.close()
        self.server.shutdown()
        self.server.server_close()


class Mqtt:
    """The machines publish to a broker, each on a topic of its own; with `poll`, they do so every so many minutes."""

    def __init__(self, facts, shop, links):
        import paho.mqtt.client as mqtt
        self.links, self.inbox, self.calls = links, queue.SimpleQueue(), 0
        self.base = f"shop/{shop[:8]}"
        self.topics = {f"{self.base}/{slug(link.name)}": key for key, link in links.items()}
        self.topic = {key: topic for topic, key in self.topics.items()}
        self.ready, self.heard, self.last = threading.Event(), threading.Condition(), 0
        self.ours, self.theirs = (mqtt.Client(mqtt.CallbackAPIVersion.VERSION2) for _ in range(2))
        self.ours.on_connect = lambda client, *_: client.subscribe(f"{self.base}/#", qos=1)
        self.ours.on_subscribe = lambda *_: self.ready.set()
        self.ours.on_disconnect = lambda *_: self.ready.clear()
        self.ours.on_message = self.arrived
        host, port = address(facts, "mqtt", 1883)
        for client in (self.ours, self.theirs):
            client.reconnect_delay_set(1, 5)
            client.connect_async(host, port, keepalive=30)
            client.loop_start()
        if not self.ready.wait(WAIT):
            logging.warning("no MQTT broker at %s:%s; the machines wait for it", host, port)

    def arrived(self, _, __, message):
        if message.topic == f"{self.base}/heartbeat":
            with self.heard:
                self.last = int(message.payload)
                self.heard.notify_all()
        elif key := self.topics.get(message.topic):
            try:
                said = json.loads(message.payload)
                self.inbox.put((key, None if said is None else self.links[key].decode(said)))
            except ValueError as error:
                logging.warning("a message nobody understands: %s", error)

    def show(self, key, view):
        if self.ready.is_set() and self.theirs.is_connected():  # otherwise the machine keeps it, and `listen` says so
            self.theirs.publish(self.topic[key], json.dumps(view and self.links[key].encode(view)), qos=1)

    def ask(self, key):
        others, last = [], None
        for one in self.listen() or ():
            if one[0] == key:
                last = one[1]
            else:
                others.append(one)
        for one in others:
            self.inbox.put(one)
        return last

    def listen(self):
        if not (self.ready.is_set() and self.theirs.is_connected()):
            return None
        self.calls += 1
        self.theirs.publish(f"{self.base}/heartbeat", str(self.calls), qos=1)
        with self.heard:
            if not self.heard.wait_for(lambda: self.last >= self.calls, WAIT):
                return None
        found = []
        while not self.inbox.empty():
            found.append(self.inbox.get())
        return found

    def stop(self):
        for client in (self.ours, self.theirs):
            client.disconnect()
            client.loop_stop()


class OpcUa:
    """One server with an object for each machine, as a gateway in a hall has it, and one client: it subscribes to the machines
    that tell events and reads the others. Each signal is a node, and the signals of one moment share its time."""

    def kind(self, own):
        return self.ua.VariantType.Int64 if own in ("good", "scrap") else self.ua.VariantType.String

    def __init__(self, facts, _, links):
        self.links, self.changes, self.calls, self.last, self.newest = links, [], 0, 0, {}
        logging.getLogger("asyncua").setLevel(logging.ERROR)
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.do(self.start(*address(facts, "opcua", 4840)))

    def do(self, work, wait=30):
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(wait)

    async def start(self, host, port):
        from asyncua import Client, Server, ua
        self.ua = ua
        self.server = Server()
        await self.server.init()
        self.server.set_endpoint(f"opc.tcp://{host}:{port}/workshop")
        self.server.set_server_name("Virtual Factory workshop")
        self.server.set_security_policy([ua.SecurityPolicyType.NoSecurity])
        space = await self.server.register_namespace("https://github.com/notbs-org/virtual-factory")
        self.nodes, self.owner = {}, {}
        for key, link in self.links.items():
            machine = await self.server.nodes.objects.add_object_with_id(ua.NodeId(link.name, space), ua.QualifiedName(link.name, space))
            for own, name in link.names.items():
                node = await machine.add_variable_with_id(ua.NodeId(f"{link.name}/{name}", space), ua.QualifiedName(name, space),
                                                          ua.Variant(0 if own in ("good", "scrap") else "", self.kind(own)))
                self.nodes[key, own], self.owner[node.nodeid] = node.nodeid, (key, name)
        beat = await self.server.nodes.objects.add_variable_with_id(ua.NodeId("heartbeat", space), ua.QualifiedName("heartbeat", space), ua.Variant(0, ua.VariantType.Int64))
        self.beat = beat.nodeid
        await self.server.start()
        self.client = Client(f"opc.tcp://{host}:{port}/workshop", timeout=WAIT)
        await self.client.connect()
        self.subscription = None

    async def subscribe(self):
        self.subscription = await self.client.create_subscription(20, self)
        nodes = [self.client.get_node(node) for (key, _), node in self.nodes.items() if self.links[key].mode == "event"]
        await self.subscription.subscribe_data_change_many([*nodes, self.client.get_node(self.beat)], queuesize=100000)

    def datachange_notification(self, node, value, data):
        if node.nodeid == self.beat:
            self.last = value
        else:
            self.changes.append((*self.owner[node.nodeid], data.monitored_item.Value))

    async def write(self, key, view):
        ua, native = self.ua, view and self.links[key].encode(view)
        when = (moment(view["at"]) if view else datetime.datetime(2000, 1, 1)).replace(tzinfo=datetime.timezone.utc)
        for own, name in self.links[key].names.items():
            value = ua.DataValue(ua.Variant(native[name], self.kind(own)), SourceTimestamp=when) if view else ua.DataValue(
                StatusCode=ua.StatusCode(ua.StatusCodes.BadNoCommunication), SourceTimestamp=when)
            await self.server.write_attribute_value(self.nodes[key, own], value)

    def show(self, key, view):
        self.do(self.write(key, view))

    def decode(self, key, values):
        """`values` by name. None if the connection to the machine is broken."""
        if any(not value.StatusCode.is_good() for value in values.values()):
            return None
        return self.links[key].decode({name: value.Value.Value for name, value in values.items()})

    async def read(self, key):
        names = self.links[key].names
        nodes = [self.client.get_node(self.nodes[key, own]) for own in names]
        return dict(zip(names.values(), await self.client.read_attributes(nodes, self.ua.AttributeIds.Value)))

    def ask(self, key):
        try:
            return self.decode(key, self.do(self.read(key)))
        except (OSError, ValueError, TimeoutError, self.ua.UaError):
            return None

    async def drain(self):
        if not self.subscription:
            await self.subscribe()
        self.calls += 1
        await self.server.write_attribute_value(self.beat, self.ua.DataValue(self.ua.Variant(self.calls, self.ua.VariantType.Int64)))
        for _ in range(WAIT * 200):
            if self.last >= self.calls:
                break
            await asyncio.sleep(0.005)
        else:
            return None
        await asyncio.sleep(0)  # the rest of the same notification
        found, self.changes = self.changes, []
        return found

    def listen(self):
        """The signals of one moment are put together again; each signal arrives by itself."""
        changes = self.do(self.drain())
        if changes is None:
            return None
        moments = {}
        for key, name, value in changes:
            if value.StatusCode.is_good():
                if value.SourceTimestamp < self.newest.get((key, name), value.SourceTimestamp):
                    continue  # said again because nobody could tell whether it arrived
                self.newest[key, name] = value.SourceTimestamp
            moments.setdefault((key, value.SourceTimestamp, value.StatusCode.is_good()), {})[name] = value
        found = []
        for (key, when, good), values in sorted(moments.items(), key=lambda one: (one[0][0], not one[0][2], one[0][1])):  # a connection that broke, broke last
            said = self.decode(key, values)
            found.append((key, said and said | {"at": when.isoformat(timespec="minutes")[:16]}))
        return found

    def stop(self):
        async def end():
            await self.client.disconnect()
            await self.server.stop()
        self.do(end())
        self.loop.call_soon_threadsafe(self.loop.stop)


KINDS = {"opcua": OpcUa, "mqtt": Mqtt, "rest": Rest}
