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
    for one in told["works"] + told["time"]:  # the end takes the place of the beginning
        if one["status"] == "sent":
            began, end = connector.moment(one["since"]), one.get("minutes")
            machines[one["sales"]][report_id(one)] = [one["machine"], one["phase"], utc(began)] + (
                [None, 0, 0] if end is None else [utc(began + end * MINUTE), one["good"], one["scrapped"]])
            if end is not None:
                on_step[one["job"], one["step"]] += collections.Counter({f"{one['phase']}_minutes": end, "good": one["good"], "scrap": one["scrapped"]})

    def order(job):
        key, name = job["id"], job["number"]
        held = nabs.call("GET", f"/manufacturing/assembly-orders/{key}")
        same(f"finished pieces: {name}", pieces[key], number(held["completed"]))
        same(f"machine reports: {name}", machines[job["sales"]], {one["id"]: [
            one["machine_id"], one["kind"], one["from"], one.get("to"), one.get("good", 0), one.get("scrap", 0)]
            for one in nabs.call("GET", f"/manufacturing/machine-reports?order_id={job['sales']}")["items"]})
        same(f"working time of people: {name}", 0, nabs.call("GET", f"/workspace/working-time/records/sales_order/{job['sales']}")["minutes"])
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
        received = sum(number(line["received"]) for one in told["delivered"]
                       for line in deliveries[one["purchase"]] if line["sku"] == sku)
        used = sum(one["quantity"] for kind in ("pieces", "scrap") for one in told[kind] if blank(one["sku"]) == sku)
        same(f"raw parts: {sku}", state["opening"][sku] + received - used, connector.in_stock(sku))

    jobs = {one["job"]: {"id": one["job"], "status": "shipped", "steps": []} | {key: one[key] for key in ("sales", "number", "quantity")}
            for one in told["shipped"]} | state["jobs"]  # shipped long ago: only the journal knows them
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        deliveries = dict(pool.map(lambda one: (one["purchase"], nabs.call(
            "GET", f"/inventory/purchase-orders/{one['purchase']}/receipts")["lines"]), told["delivered"]))
        for do, many in ((order, jobs.values()), (sold, told["ordered"]), (article, state["opening"])):
            list(pool.map(do, many))
    down = collections.Counter(one["group"] for one in state["machines"] if one["down"])
    for group in nabs.call("GET", "/manufacturing/workload?weeks=1")["groups"]:
        same(f"standstills: {group['name']}", down[group["name"]], sum(one["machines"] for one in group.get("standstills", [])))
    return wrong, counted


def main():
    wrong, counted = check(sys.argv[1])
    print("compared:", ", ".join(f"{count} × {what}" for what, count in counted.items()))
    print("\n".join(wrong) or "The shop and NABS are the same.")
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
