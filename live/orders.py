"""Use the existing bridge for both a local example and an operator-selected NABS order."""
import os
import time
import uuid

import bridge
from .cell import Cell

PARTS = [
    ("PRT-3190", "Schutzzaun-Element", 4),
    ("PRT-3278", "Induktiver Näherungsschalter", 1),
    ("PRT-3048", "Stellfuß", 16),
]


def each(value):
    return {"value": str(value), "unit": "EA"}


class Example:
    """In-memory fixture. No HTTP, identity provider, database or credentials."""
    def __init__(self, number, topic="oip"):
        self.number = number
        self.topic = topic
        self.commands = {}
        self.ident = str(uuid.uuid4())

    def find(self, number):
        return self.order(None)

    def order(self, _):
        done = len(self.commands)
        return dict(id=self.ident, assembly_order_number=self.number, sku="BG-4004",
                    article_name="Schutzeinrichtung", state="completed" if done == 6 else "open",
                    line_id="example", sales_order_number="SO-00000020",
                    quantity=each(6), completed=each(done), open=each(6-done),
                    components=[dict(sku=sku, name=name) for sku, name, _ in PARTS],
                    completions=list(self.commands.values()))

    def customer_order(self, order):
        return {"status": "confirmed"}, 6, [order]

    def parts(self, order):
        return bridge.pieces(order, "open"), []

    def report_piece(self, order, piece):
        key = bridge.command(order, piece, self.topic)
        self.commands.setdefault(key, dict(command_id=key, quantity=each(1)))
        return self.order(None)

    def stock(self, order):
        done = bridge.pieces(order, "completed")
        return [dict(sku=sku, per_unit=each(n), consumed=each(n*done),
                     reserved=each(n*(6-done))) for sku, _, n in PARTS]


class Connected(bridge.Nabs):
    def stock(self, order):
        return self.call(f"/inventory/assembly-orders/{order['id']}")["components"]


def summary(source, order):
    """Explicit allowlist: never send NABS responses, actor data or access tokens to the browser."""
    names = {p["sku"]: p["name"] for p in order["components"]}
    components = [
        dict(sku=p["sku"], name=names[p["sku"]], unit=p["per_unit"]["unit"],
             per=p["per_unit"]["value"], reserved=p["reserved"]["value"],
             consumed=p["consumed"]["value"]) for p in source.stock(order)
    ]
    return dict(number=order["assembly_order_number"], sales=order["sales_order_number"],
                sku=order["sku"], name=order["article_name"], total=bridge.pieces(order, "quantity"),
                done=bridge.pieces(order, "completed"), components=components)


class DisplayRun(bridge.Run):
    def __init__(self, source, line, number, cell, update):
        super().__init__(source, line, number)
        if self.number != number or self.order["state"] != "open":
            raise bridge.Stop("Kein passender offener Auftrag.")
        self.planned = self.order["quantity"]
        self.cell, self.update = cell, update
        self.started = time.monotonic()

    def hear(self):
        if not self.cell.thread.is_alive() or time.monotonic() - self.cell.last > 8:
            raise bridge.Stop("Die Simulation antwortet nicht mehr. Zähler und Auftrag prüfen.")
        if (isinstance(self.nabs, Example) or getattr(self.nabs, "automatic", False)) and time.monotonic() - self.started > 150:
            raise bridge.Stop("Die Beispielzelle hat den Auftrag nicht rechtzeitig abgeschlossen.")
        return super().hear()

    def look(self, first=False):
        super().look(first)
        self.display()

    def book(self):
        before = self.order["completed"]
        super().book()
        if self.order["completed"] != before:
            self.display()

    def display(self):
        if self.order["quantity"] != self.planned:
            raise bridge.Stop("Die Montagemenge wurde geändert. Zähler und Auftrag prüfen.")
        self.update(order=summary(self.nabs, self.order))


def produce(number, connected, update, next_example=None):
    if connected and next_example:
        raise ValueError("Only in-memory orders can repeat")

    def select(line):
        nonlocal number
        if not number:
            number = next_example()
        source = Connected(os.environ, line) if connected else Example(number, line.booking_topic)
        current, number = number, None
        return current, source

    run_cell(select, update, 60 if next_example else 1)


def run_cell(select, update, batches=60):
    """Only the local scheduler chooses the next job, after the previous run ended."""
    # One cell and one bridge use this topic for the lifetime of the simulator.
    host = "broker"
    topic = "factory/" + uuid.uuid4().hex
    began = 0
    elapsed = 0
    number = None

    def publish(report, frame, seconds):
        nonlocal elapsed
        parsed = bridge.parse_report(report)
        if parsed and number:
            job, good, state = parsed
            offset = bridge.job_of(number, job)
            if job and offset is None:
                return  # the PLC still reports the preceding order until it takes the new one
            elapsed = seconds
            update(frame=frame, seconds=round(seconds-began, 1), counted=(offset or 0)+good, plc=state)

    cell = Cell(host, topic, number, publish)
    cell.thread.start()
    try:
        if not cell.ready.wait(timeout=35):
            raise bridge.Stop("OIP oder MQTT ist nicht bereit.")
        # Reuse the warm cell across lots. Periodically discard the Core replay history.
        for _ in range(batches):
            line = bridge.Line(host, 1883, topic, booking_topic=os.getenv("MQTT_TOPIC", "oip"))
            try:
                chosen, source = select(line)
                cell.number = number = chosen
                run = DisplayRun(source, line, number, cell, update)
                update(phase="running")
                run.make()
            finally:
                line.pause()
                line.leave()
            update(phase="done")
            time.sleep(3)  # let the last carrier leave the counting eye
            number = None
            began = elapsed
    finally:
        cell.close()
