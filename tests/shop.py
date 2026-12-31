"""A shop floor whose routing is in NABS: the foreman and the lines.

NABS shows how full each machine group is and where each work step is done. It moves nothing by itself.

- The foreman reads that, proposes what helps and writes it to NABS once a person agrees.
- The shop starts each assembly order on the line of its step's machine group, wherever that is now.

The title of a step begins with the number of its assembly order, because NABS does not link the two.
"""

import datetime
import math
import re
import signal
import uuid
from decimal import Decimal

from factory import Bridge, log

LONGEST_DAY = 10  # hours; more is not proposed


def hours(value):
    return f"{Decimal(value).normalize():f}"


def day(text):
    return datetime.date.fromisoformat(text)


class Foreman:
    """Looks after some machine groups. `stand_ins` says which other group can do a group's work."""

    def __init__(self, office, stand_ins, agree):
        self.office, self.stand_ins, self.agree = office, stand_ins, agree
        self.done = []  # what was agreed: (kind, text)

    def groups(self):
        return self.office.call("GET", "/manufacturing/machine-groups")

    def change(self, name, **facts):
        """Machine groups are saved as a whole."""
        now = self.groups()
        groups = [group | facts if group["name"] == name else group for group in now["groups"]]
        self.office.call("PUT", "/manufacturing/machine-groups", {
            "expected_revision": now["revision"], "groups": groups, "gap_days": now["gap_days"],
            **{key: now[key] for key in ("shifts",) if key in now}})

    def other_hours(self, name, first, last, value, reason):
        [group] = [group for group in self.groups()["groups"] if group["name"] == name]
        self.change(name, exceptions=group.get("exceptions", []) + [
            {"from": str(first), "through": str(last), "hours": hours(value), "reason": reason}])

    def look(self):
        """The machine groups by name with their weeks and open steps, as NABS plans them now."""
        load = self.office.call("GET", "/manufacturing/workload?weeks=12")
        saved = {group["name"]: group for group in self.groups()["groups"]}
        found = {}
        for group in load["groups"]:
            if group["name"] not in self.stand_ins:
                continue
            closed = [other for other in saved[group["name"]].get("exceptions", [])
                      if other["from"] <= load["today"] <= other["through"]]
            found[group["name"]] = group | {
                "closed": bool(closed) and Decimal(closed[-1]["hours"]) == 0,
                "steps": [(job, step) for job in load["jobs"] if job["kind"] == "order" for step in job["steps"]
                          if step.get("group_id") == group["id"] and "done" not in step]}
        return load, found

    def left(self, step):
        """The hours that are left, by the finished pieces; NABS counts all until the step is done."""
        order = self.office.call("GET", "/manufacturing/assembly-orders?number=" + number_of(step))["items"][0]
        quantity, done = int(order["quantity"]["value"]), int(order["completed"]["value"])
        return (Decimal(step["hours"]) * (quantity - done) / quantity).quantize(Decimal("0.01")), done

    def move(self, job, step, group):
        self.office.call("PUT", f"/manufacturing/workload/orders/{job['id']}/steps", {
            "expected_revision": job["revision"], "steps": [
                {key: own[key] for key in ("id", "title", "group_id", "hours", "external_days", "start") if key in own}
                | ({"group_id": group["id"], "hours": hours(self.left(step)[0])} if own["id"] == step["id"] else {})
                for own in job["steps"]]})

    def proposal(self):
        """(kind, what to tell the person, what to do), or None if nothing is wrong."""
        load, groups = self.look()
        for name, group in groups.items():  # what stands comes first
            others = [groups[other] for other in self.stand_ins[name] if not groups[other]["closed"]]
            if group["closed"] and others and group["steps"]:
                job, step = group["steps"][0]
                rest, done = self.left(step)
                return ("reroute", f"{name} steht. {step['title']} ({done} Stück fertig, noch {hours(rest)} h) nach "
                        f"{others[0]['name']} umleiten?", lambda: self.move(job, step, others[0]))
        for index, week in enumerate(load["weeks"]):
            for name, group in groups.items():
                full = group["weeks"][index]
                if full.get("percent", 0) <= 100:
                    continue
                told = (f"{name} ist in KW {week['number']} zu {full['percent']} % belegt "
                        f"({hours(full['orders'])} von {hours(full['capacity'])} h).")
                here = [(job, step) for job, step in group["steps"] if week["start"] in step.get("weeks", {})]
                too_much, fitting = Decimal(full["orders"]) - Decimal(full["capacity"]), []
                for other in (groups[other] for other in self.stand_ins[name]):
                    room = Decimal(other["weeks"][index]["capacity"]) - Decimal(other["weeks"][index]["orders"])
                    fitting += [(Decimal(step["hours"]), job, step, other) for job, step in here
                                if not other["closed"] and too_much <= Decimal(step["hours"]) <= room
                                and not self.left(step)[1]]  # what is begun stays where it is
                if fitting:
                    size, job, step, other = min(fitting, key=lambda entry: entry[0])
                    return ("reroute", f"{told} {step['title']} ({hours(size)} h) nach {other['name']} umleiten?",
                            lambda: self.move(job, step, other))
                first = max(day(load["today"]), day(week["start"]))
                last = day(week["start"]) + datetime.timedelta(days=4)
                days = (last - first).days + 1
                wanted = sum(Decimal(step["hours"]) for _, step in here) / group["machines"]
                longer = math.ceil(wanted / days) if days > 0 else LONGEST_DAY + 1
                if longer <= LONGEST_DAY:
                    return ("overtime", f"{told} Ausweichen geht nicht. In dieser Woche {longer} h am Tag arbeiten?",
                            lambda: self.other_hours(name, first, last, longer, "Mehrarbeit"))
                return ("date", f"{told} Weder Ausweichen noch Mehrarbeit reicht. Bitte Liefertermine klären.", None)
        return None

    def solve(self):
        """One proposal after the other. NABS plans anew after each, so the next one rests on its answer."""
        while proposal := self.proposal():
            kind, text, act = proposal
            log("MEISTER:", text)
            if act is None or not self.agree(text):
                return False
            act()
            self.done.append((kind, text))
        return True

    def show(self):
        for name, group in self.look()[1].items():
            busy = [f"KW {week['number']}: {hours(own['orders'])}/{hours(own['capacity'])} h"
                    + (f" = {own['percent']} %" if "percent" in own else "")
                    for week, own in zip(self.look()[0]["weeks"], group["weeks"]) if Decimal(own["orders"])]
            log(f"NABS: {name}{' (steht)' if group['closed'] else ''}:", ", ".join(busy) or "frei")


def number_of(step):
    return re.match(r"AO-\d+", step["title"])[0]


class Shop:
    """The lines. Each belongs to a machine group and makes what NABS has planned there."""

    def __init__(self, office, foreman, lines, places):
        self.office, self.foreman, self.lines, self.places = office, foreman, lines, places
        self.running = {}  # group -> (bridge, assembly order number, job, step)
        self.made_on = {}  # assembly order number -> the lines that worked on it

    def parts_for(self, order):
        parts = self.office.call("GET", f"/inventory/assembly-orders/{order['id']}")["components"]
        return min(int(Decimal(part["reserved"]["value"]) // Decimal(part["per_unit"]["value"])) for part in parts)

    def turn(self):
        """Look once: stop what was moved away, report what is finished, start what can be made. True if all is done."""
        _, groups = self.foreman.look()
        for name, (bridge, number, job, step) in list(self.running.items()):
            if number not in [number_of(own) for _, own in groups[name]["steps"]]:
                log(f"HALLE: {number} wurde von {name} umgeleitet")
                bridge.process.send_signal(signal.SIGINT)
                bridge.wait()
            elif bridge.process.poll() is None:
                continue
            elif bridge.wait() == 0:
                self.office.call("PUT", f"/manufacturing/workload/orders/{job['id']}/steps/{step['id']}/done", {"done": True})
                log(f"HALLE: {number} auf {name} fertig, in NABS erledigt gemeldet")
            elif not any("fehlen Teile" in text for text in bridge.said):
                raise SystemExit(f"{name} stopped for another reason")
            del self.running[name]
        for name, line in self.places.items():
            if name in self.running or groups[name]["closed"]:
                continue
            for job, step in groups[name]["steps"]:
                number = number_of(step)
                order = self.office.call("GET", f"/manufacturing/assembly-orders?number={number}")["items"][0]
                if order["state"] != "open" or number in [own[1] for own in self.running.values()]:
                    continue
                if self.parts_for(order) < min(2, int(order["open"]["value"])):
                    continue  # the parts are still being made; the next order may have some
                self.lines.control(f"/restart?line={line[-1]}")
                log(f"HALLE: {step['title']} startet auf {name}")
                self.made_on.setdefault(number, set()).add(line)
                self.running[name] = Bridge(line, number), number, job, step
                break
        return not self.running and not any(group["steps"] for group in groups.values())


def step(order, group, needed):
    return {"id": str(uuid.uuid4()), "title": f"{order['assembly_order_number']} {order['sku']}",
            "group_id": group["id"], "hours": hours(needed)}


def group(name, a_day):
    return {"id": str(uuid.uuid4()), "name": name, "machines": 1, "hours": [str(a_day)] * 5 + ["0", "0"]}

