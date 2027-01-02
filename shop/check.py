"""Compares what the shop did with what NABS holds, order by order: python3 -m shop.check JOURNAL

It reads the journal and the published API and changes nothing. Pause the shop first, or its latest reports count as missing.
"""
import collections
import concurrent.futures
import json
import sqlite3
import sys

from shop.simulation import MINUTE
from shop.connector import Connector, blank, name_id, number, report_id, utc


def events(journal):
    found = collections.defaultdict(list)
    for kind, event, status in journal.execute("SELECT kind, event, status FROM reports ORDER BY id"):
        found[kind].append(json.loads(event) | {"status": status})
    return found


def check(path):
    """The differences as text, and how much was compared."""
    journal = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    state, told, connector = json.loads(journal.execute("SELECT state FROM shop").fetchone()[0]), events(journal), Connector()
    nabs, wrong, counted = connector.nabs, [], collections.Counter()

    def same(what, shop, held):
        counted[what.split(":")[0]] += 1
        if shop != held:
            wrong.append(f"{what}: shop {shop}, NABS {held}")

    for (kind, status), count in collections.Counter((kind, one["status"]) for kind, many in told.items() for one in many).items():
        if status in ("open", "refused"):
            wrong.append(f"{count} reports {kind} are {status}")
    load = {job["id"]: job for job in nabs.call("GET", "/manufacturing/workload?weeks=1")["jobs"]}
    pieces, machines, on_step = collections.Counter(), collections.defaultdict(dict), collections.defaultdict(collections.Counter)
    for one in told["pieces"]:
        pieces[one["job"]] += one["quantity"]
    for one in told["works"] + told["worked"]:  # the end takes the place of the beginning
        if one["status"] == "sent":
            began, end = connector.moment(one["since"]), one.get("minutes")
            machines[one["sales"]][report_id(one)] = [one["machine"], one["phase"], utc(began)] + (
                [None, 0, 0] if end is None else [utc(began + end * MINUTE), one["good"], one["scrapped"]])
            if end is not None:
                on_step[one["job"], one["step"]] += collections.Counter({f"{one['phase']}_minutes": end, "good": one["good"], "scrap": one["scrapped"]})

    stood = collections.defaultdict(dict)
    for one in told["stops"] + told["stopped"]:
        if one["status"] == "sent":
            began, end = connector.moment(one["since"]), one.get("minutes")
            stood[one["machine"]][report_id(one)] = [utc(began), None if end is None else utc(began + end * MINUTE), one["reason"]]

    people, by_step = collections.Counter(), collections.defaultdict(collections.Counter)
    for one in told["time"]:  # of a journal from before machines reported themselves
        if one["status"] == "sent":
            people[one["job"]] += one["minutes"]
            by_step[one["job"]][one["step"]] += one["minutes"]
    in_nabs = {}  # machine reports of our orders, by ID

    def reports(query):
        answer = nabs.call("GET", f"/manufacturing/machine-reports?{query}")
        return answer["items"], answer["truncated"]

    def order(job):
        key, name = job["id"], job["number"]
        held = nabs.call("GET", f"/manufacturing/assembly-orders/{key}")
        same(f"finished pieces: {name}", pieces[key], number(held["completed"]))
        items, more = reports(f"order_id={job['sales']}")
        if more:  # NABS gives the newest 500
            wrong.append(f"machine reports: {name}: more than NABS lists, not all are compared")
        shown = {one["id"] for one in items}
        in_nabs.update({one["id"]: one for one in items})
        same(f"machine reports: {name}", {key: one for key, one in machines[job["sales"]].items() if key in shown or not more}, {
            one["id"]: [one["machine_id"], one["kind"], one["from"], one.get("to"), one.get("good", 0), one.get("scrap", 0)] for one in items})
        spent = nabs.call("GET", f"/workspace/working-time/records/sales_order/{job['sales']}")
        same(f"working time of people: {name}", people[key], spent["minutes"])
        held_steps = {step["id"]: step["minutes"] for step in spent["steps"]}
        for step, minutes in by_step[key].items():
            same(f"working time on a step: {name} {step}", minutes, held_steps.get(step, 0))
        for step in nabs.call("GET", f"/manufacturing/workload/orders/{job['sales']}/steps")["steps"]:
            if (key, step["id"]) in on_step and not step["machine"]["running"]:
                same(f"minutes and pieces of a step: {name} {step['title']}", dict(on_step[key, step["id"]]),
                     {what: count for what, count in step["machine"].items() if what != "running" and (what in on_step[key, step["id"]] or count)})
        if job["sales"] in load and job["steps"]:
            steps = {step["id"]: step for step in load[job["sales"]]["steps"]}
            for own in job["steps"]:
                same(f"step done: {own['title']}", own["done"], "done" in steps.get(own["id"], {}))
                same(f"step begun: {own['title']}", own["begun"] or own["done"], bool({"begun", "done"} & set(steps.get(own["id"], {}))))
        shipments = nabs.call("GET", f"/inventory/sales-orders/{job['sales']}/shipments")["shipments"]
        same(f"shipments: {name}", [job["quantity"]] if job["status"] == "shipped" else [],
             [sum(number(line["quantity"]) for line in one["lines"]) for one in shipments])

    def sold(event):
        sales = name_id(event["key"], "sales")
        held = nabs.call("GET", f"/manufacturing/assembly-orders?sales_order_id={sales}")["items"]
        same(f"orders: {event['key']}", [name_id(event["key"], "assembly")], [one["id"] for one in held])

    def article(sku):
        received = sum(number(line["received"]) for lines in deliveries.values() for line in lines if line["sku"] == sku)
        used = sum(one["quantity"] for kind in ("pieces", "scrap") for one in told[kind] if blank(one["sku"]) == sku)
        same(f"raw parts: {sku}", state["opening"][sku] + received - used, connector.in_stock(sku))

    jobs = {one["job"]: {"id": one["job"], "status": "shipped", "steps": []} | {key: one[key] for key in ("sales", "number", "quantity")}
            for one in told["shipped"]} | state["jobs"]  # shipped long ago: only the journal knows them
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        deliveries = dict(pool.map(lambda purchase: (purchase, nabs.call("GET", f"/inventory/purchase-orders/{purchase}/receipts")["lines"]),
                                   {one["purchase"] for one in told["delivered"] + told["received"]}))
        whole = {one["purchase"] for one in told["delivered"]}  # without goods in: everything that was open
        counts = collections.Counter()
        for one in told["received"]:
            counts.update({(one["purchase"], line["line"]): line["quantity"] for line in one["lines"]} if one["status"] == "sent" else {})
        for purchase, lines in deliveries.items():
            if purchase not in whole:
                same(f"counted goods: {purchase}", {line["line_id"]: counts[purchase, line["line_id"]] for line in lines},
                     {line["line_id"]: number(line["received"]) for line in lines})
        for do, many in ((order, jobs.values()), (sold, told["ordered"]), (article, state["opening"])):
            list(pool.map(do, many))
    def machine(one):
        """Nothing overlaps on this machine, and nobody else reports for it."""
        items, more = reports(f"machine_id={one['id']}")
        held = {report["id"]: [report["from"], report.get("to"), report["reason"]] for report in items if report["kind"] == "standstill"}
        same(f"standstills: {one['name']}", {key: own for key, own in stood[one["id"]].items() if key in held or not more}, held)
        in_nabs.update({report["id"]: report for report in items if report["id"] in stood[one["id"]]})
        both = {report["id"]: report for report in in_nabs.values() if report["machine_id"] == one["id"]} | {report["id"]: report for report in items}
        ours = sorted((report["from"], report.get("to") or "9999") for report in both.values() if report.get("to") != report["from"])
        same(f"overlaps: {one['name']}", 0, sum(begins < before[1] for before, (begins, _) in zip(ours, ours[1:])))
        same(f"reports of others: {one['name']}", 0, len([key for key, report in both.items() if key not in in_nabs and report.get("to") != report["from"]]))

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        list(pool.map(machine, state["machines"]))
    if "yard" in state:
        left = collections.Counter()  # counted, but not on its shelf yet
        for truck in state["yard"]["trucks"]:
            if truck["status"] == "counted":
                left.update({load["sku"]: load["good"] for load in truck["loads"] if not load["stored"]})
        connector.find_shelves()
        for sku in state["opening"]:
            same(f"at the gate, more than the shop left there: {sku}", 0, max(0, connector.stock(sku.replace("-RAW-", "-"))["gate"] - left[sku]))
    if told["complained"]:
        counted["complaint about a truck, only in the journal"] = len(told["complained"])
    for group in nabs.call("GET", "/manufacturing/machine-groups")["groups"]:
        if group["name"] in connector.units:
            same(f"machines of a group: {group['name']}", sorted(unit["id"] for unit in connector.units[group["name"]]),
                 sorted(unit["id"] for unit in group.get("units", [])))
    links = {key: one["reader"]["open"] or {} for key, one in state.get("links", {}).items()}  # of these, NABS knows what they said
    down = {one["id"] for one in state["machines"] if (links[one["id"]].get("kind") == "down" if one["id"] in links else one["down"] and one["down"].get("from"))}
    if told["unclear"]:
        counted["unclear report for a person"] = len(told["unclear"])
    for group in nabs.call("GET", "/manufacturing/workload?weeks=1")["groups"]:
        units = {unit["id"]: (unit.get("now") or {}).get("kind") for unit in group.get("units", [])}
        same(f"standing now: {group['name']}", down & set(units), {unit for unit, kind in units.items() if kind == "standstill"})
        same(f"standstills of the whole group: {group['name']}", 0, len(group.get("standstills", [])))
    for note, count in journal.execute("SELECT note, count(*) FROM reports WHERE status = 'kept' AND note IS NOT NULL GROUP BY note"):
        counted[f"report only in the journal ({note})"] = count
    return wrong, counted


def main():
    wrong, counted = check(sys.argv[1])
    print("compared:", ", ".join(f"{count} × {what}" for what, count in counted.items()))
    print("\n".join(wrong) or "The shop and NABS are the same.")
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
