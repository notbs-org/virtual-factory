"""A contract manufacturer with 29 machines and 7 benches, simulated, and what NABS makes of it.

    python3 tests/workshop.py plan      the machines, orders and dates, without NABS
    python3 tests/workshop.py run       the same in NABS: groups, orders, work steps, times and finished pieces
    python3 tests/workshop.py run 1.5   with half as many orders again
    python3 tests/workshop.py run 1.5 troubles   machines also break down, and people report wrongly

The shop has worked for three weeks. Each operation has a setup time once per batch and a time per piece; the real
times scatter, and one milling machine is broken. Everything up to today is reported to NABS. Then the
simulation goes on, one operation after the other on each machine, and its dates are compared with those of NABS.
With `troubles`, wrong reports are looked for in what NABS holds and then corrected; at the end NABS must know the truth.
`run` can be repeated in one installation, but the orders add up. Where the times come from: docs/test-report-2026-12-29-workshop.md.
"""

import collections
import concurrent.futures
import datetime
import heapq
import itertools
import json
import os
import random
import sys
import uuid
import zoneinfo

DAY = datetime.timedelta(days=1)
SHIFT_START = 6  # o'clock
GAP_DAYS = 1  # what NABS leaves between two steps

# Group: (machines, hours a day of one machine, is it a machine or a bench)
GROUPS = {
    "Sägen": (2, 8, True),
    "CNC-Drehen": (5, 15, True),
    "Drehen Stangenlader": (2, 20, True),
    "Dreh-Fräszentrum": (2, 15, True),
    "Fräsen 3-Achs": (5, 15, True),
    "Fräsen 5-Achs": (4, 20, True),
    "Bohrwerk": (1, 8, True),
    "Rundschleifen": (2, 8, True),
    "Flachschleifen": (1, 8, True),
    "Drahterodieren": (2, 22, True),
    "Senkerodieren": (1, 8, True),
    "Laserschneiden": (1, 15, True),
    "Abkanten": (1, 8, True),
    "Schweißen": (2, 8, False),
    "Entgraten": (3, 8, False),
    "Messen": (2, 8, False),
}

# Part: (name, orders a week, smallest and largest batch, price, operations). An operation is (group, setup minutes, minutes per
# piece) or (work outside, working days).
PARTS = {
    "WS-SHAFT": ("Welle 42CrMo4", 4, 50, 400, 48, [("Sägen", 10, 1), ("CNC-Drehen", 60, 6), ("Fräsen 3-Achs", 40, 4),
                 ("Härten", 7), ("Rundschleifen", 45, 5), ("Messen", 15, 0.5)]),
    "WS-FLANGE": ("Flansch S355", 10, 50, 300, 32, [("Sägen", 10, 1.5), ("CNC-Drehen", 45, 6.5), ("Fräsen 3-Achs", 30, 3),
                  ("Entgraten", 5, 1)]),
    "WS-BUSH": ("Gewindebuchse", 3, 500, 5000, 2.4, [("Drehen Stangenlader", 90, 1.2), ("Entgraten", 5, 0.1),
                ("Messen", 15, 0.05)]),
    "WS-BLOCK": ("Hydraulikblock AlMgSi1", 2, 10, 100, 118, [("Sägen", 10, 2), ("Fräsen 5-Achs", 120, 28),
                 ("Entgraten", 10, 8), ("Eloxieren", 5), ("Messen", 30, 3)]),
    "WS-HOUSING": ("Getriebegehäuse GJS-400", 6, 5, 50, 265, [("Fräsen 5-Achs", 150, 55), ("Entgraten", 10, 10),
                   ("Messen", 45, 8)]),
    "WS-PLATE": ("Grundplatte S355", 6, 1, 10, 310, [("Sägen", 10, 6), ("Fräsen 3-Achs", 60, 75),
                 ("Flachschleifen", 30, 25), ("Entgraten", 5, 6)]),
    "WS-DIE": ("Schneidplatte 1.2379", 10, 1, 5, 980, [("Fräsen 3-Achs", 60, 40), ("Härten", 7), ("Flachschleifen", 30, 20),
               ("Drahterodieren", 60, 240), ("Messen", 30, 15)]),
    "WS-MOLD": ("Formeinsatz 1.2343", 4, 1, 4, 1450, [("Fräsen 5-Achs", 120, 150), ("Härten", 7), ("Senkerodieren", 90, 180),
                ("Entgraten", 10, 90), ("Messen", 45, 30)]),
    "WS-HOOD": ("Schutzhaube Blech", 4, 10, 60, 41, [("Laserschneiden", 20, 2), ("Abkanten", 30, 3), ("Schweißen", 20, 8),
                ("Pulverbeschichten", 5)]),
    "WS-BRACKET": ("Halter Blech", 5, 50, 500, 5.2, [("Laserschneiden", 15, 0.6), ("Abkanten", 20, 1)]),
    "WS-VALVE": ("Ventilkörper 1.4404", 4, 20, 200, 64, [("Dreh-Fräszentrum", 120, 14), ("Entgraten", 5, 3), ("Messen", 20, 1)]),
    "WS-FRAME": ("Maschinengestell", 2, 1, 4, 3900, [("Sägen", 20, 45), ("Schweißen", 60, 480), ("Bohrwerk", 120, 300)]),
    "WS-SPINDLE": ("Spindelgehäuse", 2, 2, 20, 490, [("CNC-Drehen", 90, 45), ("Fräsen 5-Achs", 90, 40),
                   ("Rundschleifen", 60, 35), ("Messen", 45, 15)]),
}

# Troubles, our assumptions: hours a machine works between two breakdowns, and the usual and spread of the repair.
BETWEEN_BREAKDOWNS, REPAIR, REPAIR_SPREAD = 150, 180, 1.0

Slice = collections.namedtuple("Slice", "day minutes kind")  # kind: setup, run or down


def working(day):
    return day.weekday() < 5


def later(day, days):
    """This many working days later."""
    while days:
        day += DAY
        days -= working(day)
    return day


class Operation:
    def __init__(self, where, *times, quantity):
        self.where, self.outside, self.id = where, len(times) == 1, str(uuid.uuid4())
        self.days = times[0] if self.outside else 0
        self.setup, self.piece = (0, 0) if self.outside else times
        self.planned = 0 if self.outside else self.setup + self.piece * quantity  # minutes
        self.start = self.end = self.machine = None
        self.slices = []


class Order:
    def __init__(self, sku, quantity, released, due):
        self.sku, self.quantity, self.released, self.due = sku, quantity, released, due
        self.operations = [Operation(*operation, quantity=quantity) for operation in PARTS[sku][5]]

    @property
    def end(self):
        return self.operations[-1].end


class Workshop:
    """Orders wait in front of a group; a free machine takes the one that is due first."""

    def __init__(self, today, busy=1.0, troubles=False, seed=7):
        self.today, self.random = today, random.Random(seed)
        self.fate = random.Random(seed) if troubles else None  # of its own, so that the orders stay the same
        self.broken = ("Fräsen 3-Achs", 4)  # the fifth machine
        self.broken_days = {today + n * DAY for n in range(-1, 8)}
        self.orders = sorted((self.order(sku, today - weeks * 7 * DAY) for weeks in (3, 2, 1)
                              for sku, facts in PARTS.items() for _ in range(round(facts[1] * busy))),
                             key=lambda order: order.released)
        self.work()

    def order(self, sku, week):
        _, _, least, most, _, _ = PARTS[sku]
        step = 50 if most >= 500 else 10 if most >= 50 else 1
        quantity = max(least, round(self.random.triangular(least, most, least + (most - least) / 3) / step) * step)
        released = later(week, self.random.randint(1, 5))
        order = Order(sku, quantity, released, None)
        needed = sum(own.days if own.outside else -(-own.planned // (GROUPS[own.where][1] * 60)) + GAP_DAYS
                     for own in order.operations)
        order.due = max(later(released, int(needed) + self.random.randint(0, 8)), later(self.today, 1))
        return order

    def hours(self, machine, day):
        if not working(day) or (machine == self.broken and day in self.broken_days):
            return 0
        return GROUPS[machine[0]][1]

    def breakdown(self, machine, parts):
        """The work of one operation, perhaps with a breakdown in the middle of it."""
        minutes = sum(part[1] for part in parts)
        if not self.fate or not GROUPS[machine[0]][2] or self.fate.expovariate(1 / BETWEEN_BREAKDOWNS) > minutes / 60:
            return parts
        at, parts = self.fate.uniform(0, minutes), list(parts)
        for n, (kind, own) in enumerate(parts):
            if at <= own:
                repair = REPAIR * self.fate.lognormvariate(0, REPAIR_SPREAD)
                return parts[:n] + [(kind, at), ("down", repair), (kind, own - at)] + parts[n + 1:]
            at -= own
        return parts

    def occupy(self, machine, moment, parts):
        """Work the minutes of `parts` off from this moment on, over nights and weekends; the slices and the end."""
        slices = []
        for kind, left in parts:
            while left > 0:
                day = moment.date()
                opens = datetime.datetime.combine(day, datetime.time(SHIFT_START))
                closes = opens + datetime.timedelta(hours=self.hours(machine, day))
                moment = max(moment, opens)
                room = (closes - moment).total_seconds() / 60
                if room <= 0:
                    moment = opens + DAY
                    continue
                now = min(left, room)
                slices.append(Slice(day, now, kind))
                moment, left = moment + datetime.timedelta(minutes=now), left - now
        return slices, moment

    def work(self):
        count = itertools.count()
        events = [(datetime.datetime.combine(order.released, datetime.time(SHIFT_START)), next(count), order, 0)
                  for order in self.orders]
        heapq.heapify(events)
        free = {name: [(name, n) for n in range(facts[0])] for name, facts in GROUPS.items()}
        waiting = collections.defaultdict(list)
        while events:
            now, _, order, index = heapq.heappop(events)
            if index is None:  # a machine is free again
                free[order[0]].append(order)
                name = order[0]
            elif index == len(order.operations):
                continue
            else:
                own = order.operations[index]
                if own.outside:
                    own.start, back = now, later(now.date(), own.days)
                    own.end = datetime.datetime.combine(back, datetime.time(SHIFT_START))
                    heapq.heappush(events, (own.end, next(count), order, index + 1))
                    continue
                name = own.where
                heapq.heappush(waiting[name], (order.due, next(count), order, index))
            while waiting[name] and free[name]:
                machine = min(free[name], key=lambda one: self.occupy(one, now, [("run", 1)])[1])
                free[name].remove(machine)
                _, _, order, index = heapq.heappop(waiting[name])
                own = order.operations[index]
                own.start, own.machine = now, machine
                own.slices, own.end = self.occupy(machine, now, self.breakdown(machine, [
                    ("setup", own.setup * self.random.lognormvariate(0, 0.25)),
                    ("run", own.piece * order.quantity * max(0.8, self.random.gauss(1.03, 0.08)))]))
                heapq.heappush(events, (own.end, next(count), order, index + 1))
                heapq.heappush(events, (own.end, next(count), machine, None))

    def done(self, own):
        return own.end.date() < self.today

    def past(self, own):
        return [part for part in own.slices if part.day < self.today and part.kind != "down"]

    def standstills(self):
        """Machines that stood for more than a part of one day: since when, and the first day they run again."""
        yield self.broken, min(self.broken_days), later(max(self.broken_days), 1), "Spindelschaden"
        for own in (own for order in self.orders for own in order.operations):
            days = [part.day for part in own.slices if part.kind == "down"]
            if days and days[0] < self.today and days[0] < days[-1]:
                # It runs again in the course of the last day. NABS counts whole days.
                yield own.machine, days[0], days[-1] if days[-1] < self.today else later(days[-1], 1), "Störung"

    def tell(self):
        machines = sum(facts[0] for facts in GROUPS.values() if facts[2])
        print(f"{machines} machines and {sum(facts[0] for facts in GROUPS.values()) - machines} benches in "
              f"{len(GROUPS)} groups, {len(self.orders)} orders, {sum(len(o.operations) for o in self.orders)} operations")
        print(f"\n{'Group':22}{'machines':>9}{'h/day':>7}{'busy':>7}{'setup':>8}   (the last ten working days)")
        for name, (count, a_day, _) in GROUPS.items():
            parts = [part for order in self.orders for own in order.operations if own.where == name
                     for part in self.past(own) if part.day >= self.today - 14 * DAY]
            total = sum(part.minutes for part in parts) / 60
            setup = sum(part.minutes for part in parts if part.kind == "setup") / 60
            print(f"{name:22}{count:9}{a_day:7}{total / (count * a_day * 10):7.0%}{setup / total if total else 0:8.0%}")
        downs = [part.minutes / 60 for order in self.orders for own in order.operations for part in own.slices
                 if part.kind == "down" and part.day < self.today]
        if self.fate:
            print(f"\nbreakdowns until today: {sum(downs):.0f} hours of machines standing")
        ended = [order for order in self.orders if order.end.date() < self.today]
        late = [order for order in self.orders if order.end.date() >= order.due]
        print(f"\n{len(ended)} orders are finished; {len(late)} are not ready the day before delivery")
        waits = collections.Counter()
        for order in late:
            before = datetime.datetime.combine(order.released, datetime.time(SHIFT_START))
            for own in order.operations:
                waits[own.where] += (own.start - before).total_seconds() / 86400
                before = own.end
        if late:
            print("the late ones waited longest for", ", ".join(f"{name} ({days / len(late):.1f} days)"
                                                               for name, days in waits.most_common(3)))


# ---- in NABS ----

class Clerk:
    """Reports the workshop to NABS."""

    def __init__(self, shop):
        from factory import Office, log
        self.shop, self.office, self.log = shop, Office(), log
        path = os.environ.get("WORKSHOP_ACCESSES")  # [{"client_id": …, "client_secret": …}, …], one per machine
        accesses = json.load(open(path)) if path else []
        machines = [(name, n) for name, facts in GROUPS.items() for n in range(facts[0])]
        self.people = {machine: Office(os.environ | {"OFFICE_CLIENT_ID": access["client_id"],
                                                     "OFFICE_CLIENT_SECRET": access["client_secret"]})
                       for machine, access in zip(machines, accesses)}
        self.refused = collections.Counter()
        self.held_back = set()  # what a wrong report takes the place of
        self.guilty = set()  # orders with a mistake

    def each(self, do, items):
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            return list(pool.map(do, items))

    def groups(self):
        now = self.office.call("GET", "/manufacturing/machine-groups")
        kept = [group for group in now["groups"] if group["name"] not in GROUPS]
        self.ids = {name: str(uuid.uuid4()) for name in GROUPS}
        new = [{"id": self.ids[name], "name": name, "machines": count, "hours": [str(a_day)] * 5 + ["0", "0"]}
               for name, (count, a_day, _) in GROUPS.items()]
        self.office.call("PUT", "/manufacturing/machine-groups", {
            "expected_revision": now["revision"], "gap_days": GAP_DAYS, "groups": kept + new})
        for machine, since, runs_again, reason in self.shop.standstills():
            self.office.call("PUT", f"/manufacturing/machine-groups/{self.ids[machine[0]]}/standstills/{uuid.uuid4()}", {
                "since": str(since), "reason": f"Maschine {machine[1] + 1}: {reason}"}
                | {"ended" if runs_again <= self.shop.today else "until": str(runs_again)})

    def articles(self):
        needed = collections.Counter()
        for order in self.shop.orders:
            needed[order.sku] += order.quantity
        for sku, facts in PARTS.items():
            blank = sku.replace("WS-", "WS-RAW-")
            if self.office.ask("GET", f"/manufacturing/boms/{sku}/v1.0")[0] == 404:
                self.office.call("POST", "/manufacturing/boms:import", {"sku": sku, "name": facts[0], "components": [
                    {"sku": blank, "name": f"Rohteil {facts[0]}", "quantity": "1", "unit": "EA"}]})
                self.office.call("POST", f"/manufacturing/boms/{sku}/draft/release", {"expected_version": 1})
            self.office.add(blank, needed[sku])

    def time(self, order, own, day, minutes, kind="run"):
        """Reports working time on the assembly order; the entry, and what NABS says."""
        entry = str(uuid.uuid4())
        return entry, self.people.get(own.machine, self.office).ask("POST", "/workspace/working-time", {
            "id": entry, "day": str(day), "minutes": minutes,
            "subject": {"kind": "assembly_order", "id": order.assembly["id"]},
            "note": f"{own.where} {own.machine[1] + 1} · {'Rüsten' if kind == 'setup' else 'Fertigen'}"})

    def tick(self, order, own, done=True):
        return self.office.ask("PUT", f"/manufacturing/workload/orders/{order.sales}/steps/{own.id}/done", {"done": done})

    def finish(self, order, pieces):
        command = str(uuid.uuid4())
        return command, self.office.ask("POST", f"/manufacturing/assembly-orders/{order.assembly['id']}/completions", {
            "command_id": command, "quantity": {"value": str(pieces), "unit": "EA"}})

    def sell(self, order):
        sales = self.office.sell(order.sku, order.quantity, f"{PARTS[order.sku][4]:g}", order.due)
        order.sales, order.number = sales["id"], sales.get("order_number") or sales["id"]
        order.assembly = self.office.build(sales["id"], sales["lines"][0]["id"], order.quantity)
        steps = [{"id": own.id, "title": f"{(n + 1) * 10} {own.where} · {order.assembly['assembly_order_number']}"}
                 | ({"external_days": own.days} if own.outside else
                    {"group_id": self.ids[own.where], "setup_minutes": f"{own.setup:g}", "piece_minutes": f"{own.piece:g}"})
                 for n, own in enumerate(order.operations)]
        self.office.call("PUT", f"/manufacturing/workload/orders/{order.sales}/steps", {"expected_revision": 0, "steps": steps})

    def report(self, order):
        """Setup and run as working time on the assembly order, begun and finished steps, and at the end the pieces."""
        for own in order.operations:
            for part in self.shop.past(own):
                if round(part.minutes) and (own, part) not in self.held_back:
                    _, (status, answer) = self.time(order, own, part.day, round(part.minutes), part.kind)
                    self.refused[status if status == 201 else (status, str(answer)[:200])] += 1
            if own.start.date() < self.shop.today and (not self.shop.done(own) or own in self.held_back):
                self.office.call("PUT", f"/manufacturing/workload/orders/{order.sales}/steps/{own.id}/begun",
                                 {"begun": True, "day": str(own.start.date())})
            if self.shop.done(own) and own not in self.held_back:
                status, answer = self.tick(order, own)
                assert status == 200, answer
        if order.end.date() < self.shop.today and order not in self.held_back:
            _, (status, answer) = self.finish(order, order.quantity)
            assert status == 201, answer

    def compare(self):
        """The dates of NABS beside those of a shop where a machine does one thing after the other."""
        load = self.office.call("GET", "/manufacturing/workload?weeks=12")
        jobs = {job["id"]: job for job in load["jobs"]}
        found = collections.Counter()
        print(f"\n{'order':14}{'part':13}{'pieces':>7}  {'delivery':12}{'NABS ready':14}{'shop ready':14}")
        for order in sorted(self.shop.orders, key=lambda one: one.due):
            job = jobs.get(order.sales)
            if order.end.date() < self.shop.today:
                found["finished in the shop"] += 1
                found["finished, but NABS calls it late"] += bool(job and job["late"])
                continue
            said, real = bool(job and job["late"]), order.end.date() >= order.due
            found[f"NABS {'late' if said else 'in time'}, shop {'late' if real else 'in time'}"] += 1
            print(f"{(job or {}).get('number', '?'):14}{order.sku:13}{order.quantity:7}  {order.due!s:12}"
                  f"{(job or {}).get('ready', '-') + (' !' if said else ''):14}{order.end.date()!s}{' !' if real else ''}")
        print("\nweeks over 100 % in NABS:", ", ".join(
            f"{group['name']} KW {week['number']} {own['percent']} %" for group in load["groups"] if group["name"] in GROUPS
            for week, own in zip(load["weeks"], group["weeks"]) if own.get("percent", 0) > 100) or "none")
        for text, count in sorted(found.items()):
            print(f"{count:4} {text}")

    def times(self):
        """What NABS can say about planned and real times afterwards."""
        planned = sum(own.planned for order in self.shop.orders for own in order.operations if self.shop.done(own))
        real = {kind: sum(part.minutes for order in self.shop.orders for own in order.operations
                          for part in self.shop.past(own) if part.kind == kind) for kind in ("setup", "run")}
        saved = sum(self.each(lambda order: self.office.call(
            "GET", f"/workspace/working-time/records/assembly_order/{order.assembly['id']}")["minutes"], self.shop.orders))
        print(f"\nshop floor: {real['setup'] / 60:.0f} h setup and {real['run'] / 60:.0f} h run"
              f" (finished steps were planned with {planned / 60:.0f} h); NABS holds {saved / 60:.0f} h")
        for answer, count in self.refused.items():
            print(f"{count:4} time reports answered {answer}")

    # ---- wrong reports ----

    def mistakes(self):
        """(what, how it is reported, how it is corrected), spread over the shop. Each is made once per few dozen reports."""
        dice, shop, found = random.Random(11), self.shop, []
        ended = [order for order in shop.orders if order.end.date() < shop.today]
        is_open = [order for order in shop.orders if order not in ended]
        worked = [(order, own, part) for order in shop.orders for own in order.operations if shop.done(own)
                  for part in shop.past(own) if part.kind == "run" and 10 <= part.minutes]
        dice.shuffle(worked), dice.shuffle(ended), dice.shuffle(is_open)
        ticked = [(order, own) for order in is_open for own in order.operations if shop.done(own)]
        later_on = [(order, own) for order in is_open for own in order.operations if not own.outside and not shop.done(own)]

        def correct(own, entry, **change):
            return self.people.get(own.machine, self.office).ask("POST", f"/workspace/working-time/{entry}/correct", change)

        def add(what, order, hold, do, undo, again=None):
            """`hold` is what is not reported rightly: (operation, slice), an operation or an order."""
            self.held_back |= set(hold)
            missing = {one[0] if isinstance(one, tuple) else one for one in hold}
            orders = {order} | {one for one in shop.orders if one in missing or missing & set(one.operations)}
            self.guilty |= orders
            found.append({"what": what, "orders": orders, "do": do, "undo": undo, "again": again})

        def wrong_time(what, minutes_of, elsewhere=False, twice=False):
            for _ in range(6):
                order, own, part = worked.pop()
                target = dice.choice([one for one in is_open if one is not order]) if elsewhere else order
                right = round(part.minutes)
                add(what, target, () if twice else [(own, part)],
                    lambda o=target, w=own, p=part, m=minutes_of(right): self.time(o, w, p.day, m),
                    lambda entry, o=order, w=own, m=right: correct(w, entry, minutes=0) if twice else correct(
                        w, entry, minutes=m, subject={"kind": "assembly_order", "id": o.assembly["id"]}),
                    lambda o=order, w=own, p=part, m=right: self.time(o, w, p.day, m)[1])

        wrong_time("time, one digit too many", lambda minutes: minutes * 10)
        wrong_time("time in hours instead of minutes", lambda minutes: max(1, round(minutes / 60)))
        wrong_time("time on the order of a neighbour", lambda minutes: minutes, elsewhere=True)
        wrong_time("time reported twice", lambda minutes: minutes, twice=True)
        for _ in range(6):
            order, own = ticked.pop()
            add("finished step not reported", order, [own], lambda: (None, (0, "nobody asks")),
                lambda _, o=order, w=own: self.tick(o, w))
        for _ in range(6):
            order, own = ticked.pop()
            other, wrong = next((o, w) for o, w in later_on if o is not order and w.where == own.where) if any(
                o is not order and w.where == own.where for o, w in later_on) else later_on[0]
            later_on.remove((other, wrong))
            add("step reported on the wrong order", other, [own], lambda o=other, w=wrong: (None, self.tick(o, w)),
                lambda _, o=order, w=own, x=other, y=wrong: max(self.tick(x, y, False), self.tick(o, w), key=lambda a: a[0]))

        def take_back(order, command, pieces):
            return self.office.ask("POST", f"/manufacturing/assembly-orders/{order.assembly['id']}/take-backs", {
                "command_id": str(uuid.uuid4()), "completion_id": command, "reason": "Falsch gemeldet",
                "quantity": {"value": str(pieces), "unit": "EA"}})

        for _ in range(4):
            order = ended.pop()
            add("pieces, one digit too many", order, [order], lambda o=order: self.finish(o, o.quantity * 10),
                lambda _, o=order: self.finish(o, o.quantity)[1])
            order = next(one for one in ended if one.quantity >= 10)
            ended.remove(order)
            add("pieces, one digit too few", order, [order], lambda o=order: self.finish(o, o.quantity // 10),
                lambda _, o=order: self.finish(o, o.quantity - o.quantity // 10)[1])
            order = ended.pop()
            add("pieces reported twice", order, [], lambda o=order: self.finish(o, o.quantity), None)
            order = next(one for one in is_open if not shop.done(one.operations[-2]))
            is_open.remove(order)
            add("pieces of an order still being made", order, [], lambda o=order: self.finish(o, o.quantity),
                lambda command, o=order: take_back(o, command, o.quantity))
        return found

    def go_wrong(self, mistakes):
        for one in mistakes:
            one["key"], (one["status"], answer) = one["do"]()
            one["accepted"] = one["status"] < 300
            if not one["accepted"] and one["status"]:
                one["why"] = (json.loads(answer).get("code") or json.loads(answer).get("title")) if answer[:1] == "{" else answer

    def suspicious(self):
        """What simple rules find in what NABS holds: {order: reasons}, first as it is, then with time that names its step."""
        jobs = {job["id"]: job for job in self.office.call("GET", "/manufacturing/workload?weeks=12")["jobs"]}
        spent, entries = collections.Counter(), collections.Counter()
        for back in range(1, 31):
            day = self.shop.today - back * DAY
            page = self.office.call("GET", f"/workspace/working-time?person=all&from={day}&to={day}")
            assert not page["truncated"]
            for one in page["items"]:
                assembly, note = one["subject"].get("id"), one["note"] or ""
                spent[assembly, note.rpartition(" · ")[0].rpartition(" ")[0]] += one["minutes"]
                entries[assembly, day, note, one["person"]["id"], one["minutes"]] += 1
        twice = {entry[0] for entry, count in entries.items() if count > 1}

        def look(order):
            now, better, job = set(), set(), jobs.get(order.sales)
            steps = {step["id"]: bool(step.get("done")) for step in job["steps"]} if job else {}
            ticks = [steps.get(own.id, False) for own in order.operations]
            assembly = order.assembly["id"]
            made = int(self.office.assembly(order.assembly)["completed"]["value"])
            if any(done and not all(ticks[:n]) for n, done in enumerate(ticks)):
                now.add("a step is done before an earlier one")
            if made and not all(ticks):
                now.add("pieces are finished, steps are not")
            if job and all(ticks) and made < order.quantity:
                now.add("steps are finished, pieces are not")
            if assembly in twice:
                now.add("the same time twice")
            total = sum(spent[assembly, own.where] for own in order.operations)
            planned = sum(own.planned for own, done in zip(order.operations, ticks) if done)
            if all(ticks) and total > 1.5 * planned:
                now.add("much more time on the order than planned")
            if total < planned / 2:
                now.add("much less time on the order than planned")
            for own, done in zip(order.operations, ticks):
                real = spent[assembly, own.where]
                if own.outside or own.planned < 30:
                    continue
                if done and real < own.planned / 2:
                    better.add("much less time on a finished step than planned")
                if real > 1.5 * own.planned:
                    better.add("much more time on a step than planned")
                if not done and real > 0.95 * own.planned:
                    better.add("all the time is used, the step is not finished")
            return now, now | better
        looked = dict(zip(self.shop.orders, self.each(look, self.shop.orders)))
        return [{order: both[n] for order, both in looked.items() if both[n]} for n in (0, 1)]

    def differences(self):
        """Orders on which NABS does not know the truth."""
        jobs = {job["id"]: job for job in self.office.call("GET", "/manufacturing/workload?weeks=12")["jobs"]}

        def look(order):
            spent = self.office.call("GET", f"/workspace/working-time/records/assembly_order/{order.assembly['id']}")["minutes"]
            real = sum(round(part.minutes) for own in order.operations for part in self.shop.past(own))
            made = int(self.office.assembly(order.assembly)["completed"]["value"])
            ended = order.end.date() < self.shop.today
            steps = {step["id"]: bool(step.get("done")) for step in jobs[order.sales]["steps"]} if order.sales in jobs else {}
            return [what for what, same in (
                ("time", spent == real), ("pieces", made == (order.quantity if ended else 0)),
                ("steps", all(steps.get(own.id, True) == self.shop.done(own) for own in order.operations))) if not same]
        return collections.Counter(what for wrong in self.each(look, self.shop.orders) for what in wrong)

    def troubles(self, mistakes):
        self.go_wrong(mistakes)
        found, better = self.suspicious()
        kinds = collections.defaultdict(list)
        for one in mistakes:
            kinds[one["what"]].append(one)
        print(f"\n{'wrong report':40}{'made':>5}{'refused':>9}{'to be noticed':>15}{'… with time per step':>22}")
        for what, own in kinds.items():
            refused = [one for one in own if one["status"] and not one["accepted"]]
            seen, more = ([one for one in own if one not in refused and one["orders"] & set(rules)] for rules in (found, better))
            print(f"{what:40}{len(own):5}{len(refused):9}{len(seen):15}{len(more):22}   {', '.join(sorted({str(one['why']) for one in refused}))}")
        for why in sorted({why for own in better.values() for why in own}):
            orders = [order for order, own in better.items() if why in own]
            print(f"rule “{why}”: {len(orders)} orders, {sum(order not in self.guilty for order in orders)} of them without a mistake")
        print("orders on which NABS is wrong:", dict(self.differences()))
        self.compare()
        failed = collections.Counter()
        for one in mistakes:
            if one["undo"]:
                # A refused time was not saved: it is reported again, unless it was one too many.
                refused = not one["accepted"] and one["again"]
                if refused and one["what"] == "time reported twice":
                    continue
                status, answer = one["again"]() if refused else one["undo"](one["key"])
                if status >= 300:
                    failed[f"{one['what']}: {status} {str(answer)[:160]}"] += 1
        print("\ncorrected; not possible:", dict(failed) or "none")
        print("orders on which NABS is wrong afterwards:", dict(self.differences()) or "none")

    def run(self):
        self.groups()
        self.articles()
        self.log("groups and articles are in NABS")
        self.each(self.sell, self.shop.orders)
        self.log(f"{len(self.shop.orders)} orders with their work steps are in NABS")
        mistakes = self.mistakes() if self.shop.fate else []
        self.each(self.report, self.shop.orders)
        self.log("three weeks of work are reported")
        if mistakes:
            self.troubles(mistakes)
        self.compare()
        self.times()


if __name__ == "__main__":
    if sys.argv[1:2] not in (["plan"], ["run"]) or sys.argv[3:] not in ([], ["troubles"]):
        sys.exit(__doc__)
    # NABS works with the German day.
    today = datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Berlin")).date()
    shop = Workshop(today, *map(float, sys.argv[2:3]), troubles=len(sys.argv) > 3)
    shop.tell()
    if sys.argv[1] == "run":
        Clerk(shop).run()
