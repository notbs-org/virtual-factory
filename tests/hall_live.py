"""The hall reports to NABS while it works: every change of a signal light becomes a report of its machine.

    python3 tests/hall_live.py

NABS gets the job shop of workshop.py with breakdowns, as it stood yesterday evening. Then hall.oip plays the day in Open
Industry Project. Each machine has a list of its work and an access of its own; what it reports follows only from its light:
amber begins the next step, green to amber or dark finishes one, red is a machine that stands. The times are read from the light too.
hall.oip is made for one day; for another one build it again with hall.py. See README.md.
"""
import collections
import datetime
import json
import os
import pathlib
import subprocess
import sys
import uuid
import zipfile

import hall
import workshop

HERE = pathlib.Path(__file__).resolve().parent
MINUTES = hall.HOURS * 60 / hall.SECONDS  # in the shop per second of the hall
DARK, RUN, SETUP, DOWN = 0, 1, 2, 4


class Machine:
    def __init__(self, live, name):
        self.live, self.name, self.light, self.since, self.standstill = live, name, DARK, 0, None
        self.work = collections.deque(sorted(
            ((order, own) for order in live.shop.orders for own in order.operations
             if own.machine == name and any(part.day == hall.DAY for part in own.slices)), key=lambda one: one[1].start))
        self.current = None
        self.office = live.clerk.people[name]
        if self.work and self.work[0][1].start.date() < hall.DAY:
            self.current = self.work.popleft()  # goes on from yesterday; NABS knows that it has begun

    def closed(self, second):
        return second * MINUTES >= workshop.GROUPS[self.name[0]][1] * 60 - 1

    def change(self, second, light):
        before, self.light = self.light, light
        minutes, self.since = round((second - self.since) * MINUTES), second
        ends = light == DARK and self.closed(second)  # the shift, not the work
        if before == DOWN and not ends:
            self.runs_again()
        if before in (RUN, SETUP) and self.current and minutes:
            self.time(minutes, before)
        if before == RUN and light in (SETUP, DARK) and not ends:
            self.finish()
        if light in (RUN, SETUP) and not self.current:
            self.begin()
        if light == DOWN and self.name != self.live.shop.broken:  # that one was reported yesterday
            self.stands()

    def tell(self, second, text):
        self.live.tell(second, self.name, text)

    def step(self, order, own, what, value):
        self.live.count(what, self.office.ask(
            "PUT", f"/manufacturing/workload/orders/{order.sales}/steps/{own.id}/{what}", value))

    def begin(self):
        self.current = order, own = self.work.popleft()
        self.step(order, own, "begun", {"begun": True, "day": str(hall.DAY)})
        self.tell(self.since, f"begins {order.number}")

    def time(self, minutes, light):
        order, own = self.current
        self.live.count("time", self.office.ask("POST", "/workspace/working-time", {
            "id": str(uuid.uuid4()), "day": str(hall.DAY), "minutes": minutes,
            "subject": {"kind": "assembly_order", "id": order.assembly["id"]},
            "note": f"{own.where} {own.machine[1] + 1} · {'Rüsten' if light == SETUP else 'Fertigen'}"}))

    def finish(self):
        (order, own), self.current = self.current, None
        self.step(order, own, "done", {"done": True})
        self.live.finished.add(own)
        self.tell(self.since, f"finishes {order.number}")
        following = order.operations[order.operations.index(own) + 1:]
        if not following:
            self.live.count("pieces", self.office.ask(
                "POST", f"/manufacturing/assembly-orders/{order.assembly['id']}/completions",
                {"command_id": str(uuid.uuid4()), "quantity": {"value": str(order.quantity), "unit": "EA"}}))
            self.tell(self.since, f"{order.number} is finished, {order.quantity} pieces")
        elif following[0].outside:
            self.step(order, following[0], "begun", {"begun": True, "day": str(hall.DAY)})

    def stands(self):
        self.standstill = f"/manufacturing/machine-groups/{self.live.clerk.ids[self.name[0]]}/standstills/{uuid.uuid4()}"
        self.live.count("stands", self.office.ask(
            "PUT", self.standstill, {"since": str(hall.DAY), "reason": f"Maschine {self.name[1] + 1}: Störung"}))
        self.tell(self.since, "stands")

    def runs_again(self):
        if self.standstill:
            self.live.count("runs again", self.office.ask(
                "PUT", self.standstill, {"since": str(hall.DAY), "ended": str(hall.DAY)}))
            self.tell(self.since, "runs again")
            self.standstill = None


class Live:
    def __init__(self):
        self.shop = workshop.Workshop(hall.DAY, 1.75, troubles=True)
        self.clerk = workshop.Clerk(self.shop)
        self.clerk.mistakes = list  # nobody reports wrongly here
        self.answers, self.finished = collections.Counter(), set()

    def count(self, what, answer):
        self.answers[what, answer[0], "" if answer[0] < 300 else str(answer[1])[:160]] += 1

    def tell(self, second, name, text):
        clock = datetime.datetime.combine(hall.DAY, datetime.time(workshop.SHIFT_START)) + datetime.timedelta(minutes=second * MINUTES)
        print(f"{clock:%H:%M} {name[0]} {name[1] + 1}: {text}", flush=True)

    def morning(self):
        """What came back from work outside is there at 6 o'clock."""
        for order in self.shop.orders:
            for own in order.operations:
                if own.outside and own.end.date() == hall.DAY:
                    self.count("done", self.clerk.tick(order, own))
                    self.finished.add(own)
                    if own is order.operations[-1]:
                        self.count("pieces", self.clerk.finish(order, order.quantity)[1])

    def lights(self):
        """Which light belongs to which machine."""
        with zipfile.ZipFile(os.environ.get("HALL", HERE / "hall.oip")) as project:
            parts = json.loads(project.read("scene.json"))["parts"]
        return {part["id"]: part["name"] for part in parts if part.get("packageId") == "workshop.light"}

    def moment(self, second):
        """Called after everything until this second is reported."""

    def play(self, step=1):
        machines = {f"{name} {n + 1} light": Machine(self, (name, n)) for name, n in self.clerk.people}
        lights = {light: machines[name] for light, name in self.lights().items()}
        with subprocess.Popen(["node", HERE / "hall.mjs"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as oip:
            assert oip.stdout.readline()
            self.morning()
            for second in range(step, hall.SECONDS + 1, step):
                print(second - .1 if second == hall.SECONDS else second, file=oip.stdin, flush=True)
                # In the same moment, one machine finishes a step before another begins the next one.
                for at, light, value in sorted(json.loads(oip.stdout.readline()),
                                               key=lambda one: (one[0], not lights[one[1]].current)):
                    lights[light].change(at, value)
                self.moment(second)
            oip.stdin.close()

    def check(self):
        """NABS must now hold what happened in the shop."""
        evening = datetime.datetime.combine(hall.DAY, datetime.time(workshop.SHIFT_START)) + datetime.timedelta(hours=hall.HOURS)
        real = {own for order in self.shop.orders for own in order.operations if own.end.date() == hall.DAY and own.end < evening}
        print(f"\nfinished today: {len(real)} steps in the shop, {len(self.finished)} read from the lights, "
              f"{len(real ^ self.finished)} differ")
        for (what, status, why), count in sorted(self.answers.items()):
            print(f"{count:4} {what}: {status} {why}")
        self.shop.today = hall.DAY + workshop.DAY
        wrong = dict(self.clerk.differences())
        wrong.pop("time", None)  # it is reported when the light changes, so what still runs in the evening is missing
        print("orders with wrong steps or pieces in NABS:", wrong or "none")


if __name__ == "__main__":
    if sys.argv[1:]:
        sys.exit(__doc__)
    live = Live()
    live.clerk.run()
    live.play()
    live.check()
