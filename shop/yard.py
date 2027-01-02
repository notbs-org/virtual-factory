"""Goods in: a truck brings raw parts, and people unload, count and put them away.

It plays only what happens at the gate. What was ordered, what is in stock and on which shelf it lies, NABS knows; the people
report what they counted and where they put it. Without `--goods-in` the raw parts of an order are simply there one morning.
The state is in `shop.state["yard"]`, so it goes on after a restart.
"""
from shop import simulation
from tests.workshop import DAY, PARTS

PEOPLE = ("Lager 1", "Lager 2")
OPENS, CLOSES, BREAK = 7 * 60, 15 * 60 + 30, (12 * 60, 12 * 60 + 30)  # minutes since midnight
LEAD_DAYS, LATE = 3, (0, 0, 0, 0, 0, 0, 0, 1, 2, 4)  # days of the supplier
SHORT, BROKEN, WRONG, SURPLUS = .02, .015, .005, .01  # of the lines: too few, some damaged, another article, too many
MINUTES = {"unload": (10, 3), "check": (5, 4), "store": (2, 4)}  # of one person: at all, and for each pallet
AFTER = {"unload": "unloaded", "check": "counted"}
TELLS = ("short", "broken", "wrong", "surplus")


def pallets(sku, pieces):
    """A pallet holds half of the largest batch that customers order of the part, and 100 of anything else the company buys."""
    part = PARTS.get(sku.replace("WS-RAW-", "WS-"))
    return -(-pieces // (max(1, part[3] // 2) if part else 100))


def switch(shop, on):
    """Begin with goods in or end it. What is on its way then comes the other way."""
    shop.events = []
    if on:
        shop.state.setdefault("yard", {"trucks": [], "people": [{"name": name, "task": None, "truck": None, "load": None, "left": 0} for name in PEOPLE],
                                       "totals": dict.fromkeys(("trucks", "pieces", "waited", *TELLS), 0)})
    elif yard := shop.state.pop("yard", None):
        for truck in yard["trucks"]:
            if truck["status"] in ("counted", "stored"):
                for load in truck["loads"]:
                    put_away(shop, truck, load)
            else:  # everything that is still open is simply there, as without goods in
                shop.state["deliveries"][truck["purchase"]] = {"due": max(truck["due"], simulation.text(shop.now)), "here": False, "late": 0}
    return shop.events


def on_order(shop, purchase, number, lines, n=0):
    """The supplier sends a truck for these lines [{line, sku, name, ordered}]. Returns its day."""
    yard, key = shop.state["yard"], simulation.name_id(purchase, "truck", n)
    if any(truck["id"] == key for truck in yard["trucks"]):
        return None
    dice, loads = shop.chance("truck", key), []
    due = shop.now + (LEAD_DAYS + dice.choice(LATE)) * DAY
    while not shop.office(due.date()):
        due += DAY
    due = due.replace(hour=7, minute=0) + dice.randrange(7 * 60) * simulation.MINUTE
    for line in lines:
        luck, much = dice.random(), dice.uniform(.02, .2)
        load = line | dict.fromkeys(TELLS, 0) | {"stored": False}
        some = max(1, round(line["ordered"] * much))
        if luck < SHORT:
            load["short"] = some
        elif luck < SHORT + BROKEN:
            load["broken"] = some
        elif luck < SHORT + BROKEN + WRONG:
            load["wrong"] = line["ordered"]
        elif luck < SHORT + BROKEN + WRONG + SURPLUS:
            load["surplus"] = some
        load["good"] = line["ordered"] - load["short"] - load["broken"] - load["wrong"]
        load["pallets"] = pallets(line["sku"], load["good"] + load["broken"] + load["wrong"] + load["surplus"])
        loads.append(load)
    yard["trucks"].append({"id": key, "n": n, "purchase": purchase, "number": number, "due": simulation.text(due), "status": "expected", "arrived": None, "loads": loads})
    return simulation.text(due)


def at_work(shop):
    now = shop.now.hour * 60 + shop.now.minute
    return OPENS <= now < CLOSES and not BREAK[0] <= now < BREAK[1] and shop.office(shop.now.date())


def minute(shop):
    yard, now = shop.state["yard"], simulation.text(shop.now)
    trucks = {truck["id"]: truck for truck in yard["trucks"]}
    for truck in yard["trucks"]:
        if truck["status"] == "expected" and truck["due"] <= now and shop.office(shop.now.date()):
            truck["status"], truck["arrived"] = "waiting", now
            yard["totals"]["trucks"] += 1
            shop.happens("arrived", purchase=truck["purchase"], truck=truck["id"])
        elif truck["status"] == "waiting" and not any(person["truck"] == truck["id"] for person in yard["people"]):
            yard["totals"]["waited"] += 1
    if not at_work(shop):
        return
    for person in yard["people"]:
        if not person["task"]:
            next_task(yard, person)
        if person["task"]:
            person["left"] -= 1
            if person["left"] <= 0:
                ready(shop, person, trucks[person["truck"]])
                person |= {"task": None, "truck": None, "load": None, "left": 0}
    gone = simulation.text(shop.now - DAY)
    yard["trucks"] = [truck for truck in yard["trucks"] if truck["status"] != "stored" or truck["arrived"] > gone]


def next_task(yard, person):
    """The oldest truck first: it blocks the one dock. Then count, then put away."""
    taken = {(one["task"], one["truck"], one["load"]) for one in yard["people"]}
    for task, status in (("unload", "waiting"), ("check", "unloaded"), ("store", "counted")):
        for truck in sorted(yard["trucks"], key=lambda one: one["arrived"] or "9"):
            for n, load in enumerate(truck["loads"]) if task == "store" else ((None, None),):
                if truck["status"] != status or (task, truck["id"], n) in taken or load and load["stored"]:
                    continue
                if task == "unload" and any(one == "unload" for one, *_ in taken):
                    continue
                many = pallets(load["sku"], load["good"]) if load else sum(one["pallets"] for one in truck["loads"])
                person |= {"task": task, "truck": truck["id"], "load": n, "left": MINUTES[task][0] + MINUTES[task][1] * many}
                return


def ready(shop, person, truck):
    if person["task"] == "store":
        put_away(shop, truck, truck["loads"][person["load"]])
    else:
        truck["status"] = AFTER[person["task"]]
        if person["task"] == "check":
            counted(shop, truck)
    if truck["status"] == "counted" and all(load["stored"] for load in truck["loads"]):
        truck["status"] = "stored"


def counted(shop, truck):
    """Only good pieces of the right article go into the stock of NABS. The supplier sends the rest with another truck."""
    totals, facts = shop.state["yard"]["totals"], {"purchase": truck["purchase"], "truck": truck["id"]}
    for load in truck["loads"]:
        load["stored"] = not load["good"]
        totals["pieces"] += load["good"]
        for what in TELLS:
            totals[what] += load[what]
    if good := [{"line": load["line"], "sku": load["sku"], "quantity": load["good"]} for load in truck["loads"] if load["good"]]:
        shop.happens("received", lines=good, **facts)
    if wrong := [{"sku": load["sku"]} | {what: load[what] for what in TELLS if load[what]} for load in truck["loads"] if any(load[what] for what in TELLS)]:
        shop.happens("complained", lines=wrong, **facts)
    if rest := [{"line": load["line"], "sku": load["sku"], "name": load["name"], "ordered": load["ordered"] - load["good"]} for load in truck["loads"] if load["ordered"] > load["good"]]:
        due = on_order(shop, truck["purchase"], truck["number"], rest, truck["n"] + 1)
        shop.happens("announced", due=due[:10], **facts)


def put_away(shop, truck, load):
    if not load["stored"]:
        load["stored"] = True
        shop.happens("shelved", purchase=truck["purchase"], truck=truck["id"], line=load["line"], sku=load["sku"], quantity=load["good"])


def snapshot(shop):
    """What the page shows of it."""
    yard = shop.state["yard"]
    return {"trucks": [{key: truck[key] for key in ("id", "number", "due", "status", "arrived")} | {
                "pallets": sum(load["pallets"] for load in truck["loads"]),
                "here": sum(pallets(load["sku"], load["good"]) for load in truck["loads"] if not load["stored"]) if truck["status"] == "counted" else None,
                "loads": [{"sku": load["sku"], "article": load["name"], "ordered": load["ordered"]} | (
                    {what: load[what] for what in ("good", *TELLS)} if truck["status"] in ("counted", "stored") else {}) for load in truck["loads"]]}
            for truck in sorted(yard["trucks"], key=lambda one: one["arrived"] or one["due"])],
            "people": [{"name": person["name"], "task": person["task"], "left": person["left"],
                        "number": next((truck["number"] for truck in yard["trucks"] if truck["id"] == person["truck"]), None)} for person in yard["people"]],
            "open": at_work(shop), "totals": yard["totals"], "shelves": yard.get("shelves", [])}
