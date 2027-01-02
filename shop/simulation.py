"""The workshop itself: 29 machines and 7 benches that never stop. It knows nothing of NABS.

`advance` works minute by minute and returns what happened. All that the shop knows is in `state`, plain JSON: saved and
loaded again, it goes on with the same minute. Chance depends only on what it is asked for, not on when, so the same work
gives the same result after a restart.
"""
import datetime
import math
import random
import uuid

from shop import yard
from tests.workshop import DAY, GROUPS, PARTS, SHIFT_START, working

SPACE = uuid.UUID("5f0c8f3e-7c57-4c0c-9c0e-2f5a1a3d7b10")
MINUTE = datetime.timedelta(minutes=1)
SCRAP, REWORK = 0.004, 0.006  # of the pieces, in each step
BETWEEN_BREAKDOWNS, REPAIR = 150 * 60, 180  # minutes
CAUSES = ("Werkzeugbruch", "Spindel", "Steuerung", "Hydraulik", "Kühlmittel", "Späneförderer")
ATTENDED = 1 / 3  # of its running time a machine needs a person; a bench and every setup need one all the time
TRUCK = 14  # o'clock


def name_id(*names):
    """The same names always give the same ID, so a repeated report is the same report."""
    return str(uuid.uuid5(SPACE, "/".join(map(str, names))))


def text(moment):
    return moment.isoformat(timespec="minutes")


def moment(value):
    return datetime.datetime.fromisoformat(value)


def new(began, busy=0.85, seed=7, most=150, keep=7, name="shop"):
    """An empty shop at this moment. Customers go elsewhere while `most` orders are open; shipped work is kept for `keep` days.
    `name` keeps the orders of one shop apart from those of another in the same company."""
    machines = [{"id": name_id("machine", group, n), "name": f"{group} {n + 1}", "group": group, "status": "free",
                 "since": text(began), "work": None, "down": None, "minutes": {"setup": 0, "run": 0, "down": 0, "open": 0}}
                for group, (count, _, _) in GROUPS.items() for n in range(count)]
    return {"now": text(began), "name": name, "seed": seed, "busy": busy, "most": most, "keep": keep, "machines": machines, "jobs": {}, "deliveries": {}, "inquiry": None,
            "hours": {group: {"week": [facts[1]] * 5 + [0, 0], "exceptions": []} for group, facts in GROUPS.items()},
            "totals": {"orders": 0, "finished": 0, "shipped": 0, "in_time": 0, "pieces": 0, "scrap": 0, "rework": 0,
                       "person_minutes": 0}}


class Shop:
    def __init__(self, state):
        self.state, self.events = state, []
        self.planned, self.queues = (None, {}), None
        self.watch = None  # called after every minute, see links.py
        self.now = moment(state["now"])

    def chance(self, *what):
        return random.Random("/".join(map(str, (self.state["seed"], *what))))

    def happens(self, kind, **facts):
        self.events.append({"kind": kind, "at": text(self.now), **facts})

    def advance(self, until):
        """Work until this minute; what happened."""
        self.events, self.planned = [], (None, {})  # NABS may have changed the hours
        while self.now + MINUTE <= until:
            self.minute()
            self.now += MINUTE
            self.state["now"] = text(self.now)
            if self.watch:
                self.watch()
        return self.events

    # ---- hours ----

    def closed(self, day):
        """Whether the whole company is closed: a public holiday or its own holidays, as NABS says."""
        return str(day) in self.state.get("closed", ())

    def office(self, day):
        return working(day) and not self.closed(day)

    def after(self, day, days):
        """This many working days later."""
        while days:
            day += DAY
            days -= self.office(day)
        return day

    def shift(self):
        """The day of the office, from 6 to 6 o'clock, and its minutes: customers, purchasing and work outside. Machines have `day()`."""
        since = self.now - datetime.timedelta(hours=SHIFT_START)
        return since.date(), since.hour * 60 + since.minute

    def hours(self, group, day):
        """Hours of one machine on this day, as NABS plans them."""
        return sum(end - start for start, end in self.spans(group, day)) / 60

    def spans(self, group, day):
        """When a group works on this day, in minutes since midnight: in its shifts, or its hours from 6 o'clock on. A night shift
        ends the next day."""
        plan = self.state["hours"][group]
        usual, special = 0 if self.closed(day) else plan["week"][day.weekday()], None
        shifts = ([] if self.closed(day) else plan["shifts"][day.weekday()]) if plan.get("shifts") else None
        for one in plan["exceptions"]:
            if one["from"] <= str(day) <= one["through"] and (usual or one["only_closed"]):
                special, shifts = one["hours"], one.get("shifts")
        if shifts is not None:
            found = []  # a journal written before 2027 may still have shifts that overlap
            for start, end in sorted(shifts):
                if found and start < found[-1][1]:
                    found[-1][1] = max(end, found[-1][1])
                else:
                    found.append([start, end])
            return found
        return [[SHIFT_START * 60, round((SHIFT_START + (usual if special is None else special)) * 60)]]

    def works(self, group):
        """Whether the group works in this minute, also in the night shift of the day before."""
        return self.day(group) is not None

    def day(self, group):
        """The working day the group works on in this minute; None if it does not work. Where a night shift and the next
        morning share time, the new day has begun."""
        today, minute = self.now.date(), self.now.hour * 60 + self.now.minute
        if self.planned[0] != today:
            self.planned = today, {one: [[(start - back * 1440, end - back * 1440) for start, end in self.spans(one, today - back * DAY)]
                                         for back in (0, 1)] for one in GROUPS}
        return next((today - back * DAY for back in (0, 1) if any(start <= minute < end for start, end in self.planned[1][group][back])), None)

    # ---- a minute ----

    def minute(self):
        day, since = self.shift()
        is_open = {group: self.works(group) for group in GROUPS}
        if since == 0:
            self.morning(day)
        self.customers(day, since)
        if self.now.hour == TRUCK and self.now.minute == 0 and self.office(self.now.date()):
            self.ship()
        for purchase, one in list(self.state["deliveries"].items()):
            if one["due"] <= text(self.now) and not one["here"]:
                one["here"] = True
                self.happens("delivered", purchase=purchase)
        if "yard" in self.state:
            yard.minute(self)
        self.queues = None
        for machine in self.state["machines"]:
            self.work(machine, is_open[machine["group"]])

    def customers(self, day, since):
        """Customers order from 8 to 16 o'clock."""
        if not self.office(day) or not 120 <= since < 600:
            return
        if getattr(self, "asked", None) != day:
            self.asked, self.calls = day, {}
            for sku, facts in PARTS.items():
                dice = self.chance("customers", day, sku)
                wanted = facts[1] * self.state["busy"] / 5
                for n in range(int(wanted) + (dice.random() < wanted % 1)):
                    self.calls.setdefault(dice.randrange(120, 600), []).append((sku, n))
        for sku, n in self.calls.get(since, ()):
            if sum(job["status"] not in ("shipped", "cancelled") for job in self.state["jobs"].values()) < self.state["most"]:
                self.order(sku, day, n)

    def order(self, sku, day, n):
        _, _, least, most, price, operations = PARTS[sku]
        dice, step = self.chance("order", day, sku, n), 50 if most >= 500 else 10 if most >= 50 else 1
        quantity = max(least, round(dice.triangular(least, most, least + (most - least) / 3) / step) * step)
        needed = sum(own[1] if len(own) == 2 else -(-(own[1] + own[2] * quantity) // (GROUPS[own[0]][1] * 60)) + 1
                     for own in operations)
        self.state["totals"]["orders"] += 1
        self.happens("ordered", key=name_id(self.state["name"], "order", day, sku, n), sku=sku, quantity=quantity, price=f"{price:g}",
                     due=str(self.after(day, int(needed) + dice.randint(3, 11))))

    def morning(self, day):
        gone = text(self.now - self.state["keep"] * DAY)
        for job in [one for one in self.state["jobs"].values() if one["status"] in ("shipped", "cancelled") and one["since"] < gone]:
            del self.state["jobs"][job["id"]]
        for purchase in [key for key, one in self.state["deliveries"].items() if one["here"] and one["due"] < gone]:
            del self.state["deliveries"][purchase]
        for job in self.state["jobs"].values():
            if job["status"] == "outside" and job["back"] <= str(day):
                self.done(job, None)
        if self.office(day):
            self.happens("reorder", day=str(day), command=name_id(self.state["name"], "reorder", day))
            if str(day - 7 * DAY) >= (self.state.get("inquiry") or {"day": ""})["day"]:
                self.state["inquiry"] = {"day": str(day), "id": name_id(self.state["name"], "inquiry", day), "sku": "WS-SHAFT", "quantity": 150,
                                         "due": str(self.after(day, 20))}
                self.happens("inquiry", key=self.state["inquiry"]["id"], **{
                    fact: self.state["inquiry"][fact] for fact in ("sku", "quantity", "due")})

    def ship(self):
        for job in self.state["jobs"].values():
            if job["status"] == "ready":
                job["status"], job["since"] = "shipped", text(self.now)
                self.state["totals"]["shipped"] += 1
                self.state["totals"]["in_time"] += str(self.now.date()) <= job["due"]
                self.happens("shipped", job=job["id"], quantity=job["finished"])

    # ---- jobs ----

    def step(self, job):
        """The step a job stands at."""
        return next((own for own in job["steps"] if not own["done"]), None)

    def ready(self, job):
        """Bring a job to its next step."""
        own = self.step(job)
        if not own:
            if job["finished"] >= job["quantity"]:
                job["status"], job["since"] = "ready", text(self.now)
                self.state["totals"]["finished"] += 1
            else:  # scrap: the missing pieces are made again, once the office has written the steps for them
                job["status"], job["since"] = "again", text(self.now)
                self.happens("again", job=job["id"], quantity=job["quantity"] - job["finished"], batch=job["batch"] + 1)
        elif own.get("days"):
            late = self.chance("outside", own["id"]).choices((0, 1, 3), (85, 10, 5))[0]
            job["status"], job["since"] = "outside", text(self.now)
            before = next((one["group"] for one in reversed(job["steps"]) if one["done"] and one.get("group")), None)
            job["back"] = str(self.after(before and self.day(before) or self.shift()[0], own["days"] + late))
            own["begun"] = True
            self.happens("begun", job=job["id"], step=own["id"])
        else:
            job["status"], job["since"] = "waiting", text(self.now)

    def job(self, facts):
        """New work: id, sales, number, sku, quantity, due and steps {id, title, group, setup, piece | days, start, begun, done}."""
        self.state["jobs"][facts["id"]] = {"status": "material", "since": text(self.now), "finished": 0, "scrap": 0, "batch": 0,
                                           "moving": facts["quantity"], "machine": None, **facts}
        self.fresh(facts["steps"])

    @staticmethod
    def fresh(steps):
        for step in steps:
            step.update(took={"setup": 0, "run": 0}, good=0, scrap=0, rework=0)

    def again(self, job, batch, pieces, steps):
        """The office wrote the steps for the pieces that are missing after scrap."""
        self.fresh(steps)
        job["batch"], job["moving"] = batch, pieces
        job["steps"] += steps
        self.ready(job)

    def material(self, job):
        """All its raw parts are here."""
        if job["status"] == "material":
            self.ready(job)

    def queue(self, group):
        """What waits in front of a group, in the order of NABS: a step a person put on a day, then what is due first."""
        if self.queues is None:
            self.queues, days = {}, {group: str(self.day(group) or self.shift()[0]) for group in GROUPS}
            for job in self.state["jobs"].values():
                own = self.step(job) if job["status"] == "waiting" else None
                if own and (not own.get("start") or own["start"] <= days[own["group"]]):
                    self.queues.setdefault(own["group"], []).append((not own.get("start"), job["due"], job["number"], job["id"]))
            for waiting in self.queues.values():
                waiting.sort()
        return self.queues.get(group, [])

    def cancel(self, job):
        """NABS says that nobody needs it any more."""
        for machine in self.state["machines"]:
            if machine["work"] and machine["work"]["job"] == job["id"]:
                self.phase_ends(machine, "Auftrag beendet")
                machine["work"] = None
                if not machine["down"]:
                    self.now_is(machine, "free")
        job["status"], job["since"], job["machine"] = "cancelled", text(self.now), None

    # ---- machines ----

    def work(self, machine, is_open):
        own, down = machine["work"], machine["down"]
        if not is_open:
            if down and down.get("from") and not self.state["hours"][machine["group"]].get("shifts"):
                # still broken, but nobody misses it at night; where NABS knows the shifts, it sees that itself
                self.stopped(machine)
            if machine["status"] not in ("closed", "down"):
                self.phase_ends(machine, "Schichtende")
                self.now_is(machine, "closed")
            return
        machine["minutes"]["open"] += 1
        if down:
            if not down.get("from"):
                self.stops(machine)
            down["left"] -= 1
            machine["minutes"]["down"] += 1
            if down["left"] > 0:
                return
            self.stopped(machine)
            machine["down"] = None
        if not own:
            waiting = self.queue(machine["group"])
            if not waiting:
                if machine["status"] != "free":
                    self.now_is(machine, "free")
                return
            own = self.begin(machine, self.state["jobs"][waiting.pop(0)[-1]])
        if own["fails"] is not None and own["spent"] >= own["fails"]:
            return self.fail(machine)
        status = "setup" if own["setup_left"] > 0 else "run"
        if status != machine["status"]:
            if machine["status"] in ("setup", "run"):
                self.phase_ends(machine, None)
            elif own["spent"]:
                self.happens("resumed", machine=machine["id"], job=own["job"], step=own["step"])
            self.now_is(machine, status)
        if not own["phase"]:
            own["from"] = text(self.now)
            self.happens("works", job=own["job"], step=own["step"], machine=machine["id"], phase=status, since=own["from"])
        machine["minutes"][status] += 1
        own["spent"] += 1
        own["phase"] += 1
        if status == "setup":
            own["setup_left"] -= 1
        else:
            self.make(machine, own)

    def adopt(self):
        """Work of a journal from before machines reported to NABS goes on. What was reported as time of a person stays that; the
        phase that is not over yet was not reported at all, so the machine reports it from its beginning. A standstill that was
        reported for the group ends there, and the machine reports the rest itself."""
        self.events = []
        for machine in self.state["machines"]:
            if machine["down"] and "id" in machine["down"]:
                self.happens("runs", group=machine["group"], standstill=machine["down"].pop("id"), since=machine["down"]["since"])
            own = machine["work"]
            if not own or "from" in own:
                continue
            step = next(one for one in self.state["jobs"][own["job"]]["steps"] if one["id"] == own["step"])
            own["told"] = [own["good"], own["scrap"]] if step["took"]["run"] else [0, 0]  # pieces of earlier phases stay unreported
            if own["phase"]:
                own["from"] = text(self.now - own["phase"] * MINUTE)
                self.happens("works", job=own["job"], step=own["step"], machine=machine["id"], phase=machine["status"], since=own["from"])
        return self.events

    def now_is(self, machine, status):
        machine["status"], machine["since"] = status, text(self.now)

    def begin(self, machine, job):
        own, dice = self.step(job), self.chance("work", self.step(job)["id"])
        pieces = max(1, min(own.get("pieces") or job["moving"], job["quantity"]))
        setup = max(1, round(own["setup"] * dice.lognormvariate(0, 0.25)))
        piece = max(0.01, own["piece"]) * max(0.8, dice.gauss(1.03, 0.08))
        fails = dice.expovariate(1 / BETWEEN_BREAKDOWNS) if GROUPS[machine["group"]][2] else math.inf
        machine["work"] = {"job": job["id"], "step": own["id"], "pieces": pieces, "good": 0, "scrap": 0, "rework": 0, "told": [0, 0],
                           "setup_left": setup, "piece": piece, "ready": 0.0, "spent": 0, "phase": 0,
                           "fails": int(fails) if fails < setup + piece * pieces else None}
        job["status"], job["since"], job["machine"] = "working", text(self.now), machine["id"]
        own["begun"] = True
        return machine["work"]

    def make(self, machine, own):
        """One minute of making parts. Each piece may turn out as scrap, or need its time again."""
        own["ready"] += 1 / own["piece"]
        while own["ready"] >= 1 and own["good"] + own["scrap"] < own["pieces"]:
            own["ready"] -= 1
            luck = self.chance("piece", own["step"], own["good"] + own["scrap"], own["rework"]).random()
            if luck < SCRAP and own["pieces"] > 1:
                own["scrap"] += 1
            elif luck < SCRAP + REWORK:
                own["rework"] += 1
                own["ready"] -= 1
                self.state["totals"]["rework"] += 1
            else:
                own["good"] += 1
        if own["good"] + own["scrap"] >= own["pieces"]:
            self.phase_ends(machine, None)
            job = self.state["jobs"][own["job"]]
            machine["work"] = None
            self.now_is(machine, "free")
            self.done(job, own)

    def phase_ends(self, machine, why):
        """The time and the pieces since the last report belong to setup or to run; a reason means that the work is interrupted."""
        own = machine["work"]
        if not own:
            return
        if own["phase"]:
            good, scrap = own["good"] - own["told"][0], own["scrap"] - own["told"][1]
            self.happens("worked", job=own["job"], step=own["step"], machine=machine["id"], phase=machine["status"],
                         since=own.pop("from"), minutes=own["phase"], good=good, scrapped=scrap)
            own["told"] = [own["good"], own["scrap"]]
            alone = machine["status"] == "run" and GROUPS[machine["group"]][2]
            self.state["totals"]["person_minutes"] += own["phase"] * (ATTENDED if alone else 1)
            step = next(one for one in self.state["jobs"][own["job"]]["steps"] if one["id"] == own["step"])
            step["took"][machine["status"]] += own["phase"]
            own["phase"] = 0
        if why:
            self.happens("interrupted", machine=machine["id"], job=own["job"], step=own["step"], reason=why)
            self.hand_over(own)

    def hand_over(self, own):
        """Finished pieces of the last step are reported at the end of a shift, not only when all are made."""
        job = self.state["jobs"][own["job"]]
        if job["steps"][-1]["id"] == own["step"] and own["good"] > own.get("handed", 0):
            self.finish(job, own["good"] - own.get("handed", 0))
            own["handed"] = own["good"]

    def finish(self, job, pieces):
        pieces = min(pieces, job["quantity"] - job["finished"])
        if pieces > 0:
            job["finished"] += pieces
            self.state["totals"]["pieces"] += pieces
            self.happens("pieces", job=job["id"], quantity=pieces)

    def fail(self, machine):
        own = machine["work"]
        dice = self.chance("repair", own["step"])
        self.phase_ends(machine, "Störung")
        own["fails"] = None
        machine["down"] = {"since": text(self.now), "reason": dice.choice(CAUSES), "left": max(5, round(REPAIR * dice.lognormvariate(0, 1)))}
        self.now_is(machine, "down")
        self.stops(machine)

    def stops(self, machine):
        """A broken machine is missed from now on, until it runs again or the shift ends."""
        machine["down"]["from"] = text(self.now)
        self.happens("stops", machine=machine["id"], since=machine["down"]["from"], reason=machine["down"]["reason"])

    def stopped(self, machine):
        since = machine["down"].pop("from")
        self.happens("stopped", machine=machine["id"], since=since, reason=machine["down"]["reason"],
                     minutes=int((self.now - moment(since)) / MINUTE))

    def done(self, job, own):
        """A step is done; `own` is the work of a machine, None for work outside."""
        step = self.step(job)
        step["done"] = True
        if own:
            job["moving"] = own["good"]
            step["good"], step["scrap"], step["rework"] = own["good"], own["scrap"], own["rework"]
            self.hand_over(own)
            if own["scrap"]:
                job["scrap"] += own["scrap"]
                self.state["totals"]["scrap"] += own["scrap"]
                self.happens("scrap", job=job["id"], step=step["id"], quantity=own["scrap"])
        elif job["steps"][-1] is step:
            self.finish(job, job["moving"])
        job["machine"] = None
        self.happens("done", job=job["id"], step=step["id"])
        self.ready(job)

    # ---- for people ----

    def left(self, machine):
        """Minutes of work until the machine is done with its job, without closing time."""
        own = machine["work"]
        if not own:
            return 0
        pieces = own["pieces"] - own["good"] - own["scrap"]
        return round(own["setup_left"] + max(0, pieces - own["ready"]) * own["piece"] + (machine["down"] or {"left": 0})["left"])

    def ends(self, machine):
        """When it will probably be done, with nights and weekends."""
        left, now = self.left(machine), self.now
        for _ in range(60):
            for back in (1, 0):  # the night shift of the day before may still go on
                midnight = datetime.datetime.combine(now.date() - back * DAY, datetime.time())
                for start, end in sorted(self.spans(machine["group"], midnight.date())):
                    begins, closes = max(now, midnight + start * MINUTE), midnight + end * MINUTE
                    if begins < closes:
                        if begins + left * MINUTE <= closes:
                            return begins + left * MINUTE
                        left -= (closes - begins) / MINUTE
                        now = closes
            now = max(now, midnight + DAY)
        return None
