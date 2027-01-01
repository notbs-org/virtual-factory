"""People change the plan in NABS, and the shop has to follow: python3 -m shop.changes JOURNAL

Needs a shop that has caught up (`python3 -m shop --catch-up …`) and is not running. It changes orders for good, so use a test company.
"""
import datetime
import json
import sys
import time
import uuid

from shop.connector import Connector, Factory, ea, name_id, step_input
from shop.gaps import sell
from tests.workshop import DAY


def main():
    factory = Factory(sys.argv[1], Connector())
    factory.clock = lambda: factory.shop.now  # time stands still while people change things
    nabs, state, failed = factory.connector.nabs, factory.shop.state, []

    def follow():
        while factory.pump() or factory.journal.waiting():
            time.sleep(0.02)
        assert factory.pull(wait=True)
        while factory.pump() or factory.journal.waiting():
            time.sleep(0.02)

    def expect(what, fine, seen=""):
        print("ok  " if fine else "FAIL", what, seen if not fine else "")
        failed.extend([] if fine else [what])

    def load(job):
        return next(one for one in nabs.call("GET", "/manufacturing/workload?weeks=1")["jobs"] if one["id"] == job["sales"])

    def differences(job):
        return [one["what"] for one in state["differences"] if one["number"] == job["number"]]

    def save(job, change):
        now = load(job)
        nabs.call("PUT", f"/manufacturing/workload/orders/{job['sales']}/steps", {
            "expected_revision": now["revision"], "steps": change([step_input(step) for step in now["steps"]])})

    follow()
    expect("shop and NABS are the same before", not state["differences"], state["differences"][:3])
    waiting = [job for job in state["jobs"].values() if job["status"] == "waiting" and not any(own["begun"] for own in job["steps"])]
    waiting = [job for job in waiting if len(job["steps"]) > 2 and "group" in job["steps"][0]]
    today, far = datetime.date.today(), str(datetime.date.today() + 60 * DAY)
    first, held, fewer, dropped, planned, taken = waiting[-6:]

    save(first, lambda steps: [steps[0] | {"start": str(today)}] + steps[1:])
    save(held, lambda steps: [steps[0] | {"start": far}] + steps[1:])
    follow()
    factory.shop.queues = None
    expect("an order set to today is first in line", factory.shop.queue(first["steps"][0]["group"])[0][-1] == first["id"])
    expect("an order set to a later day waits until then", all(one[-1] != held["id"] for one in factory.shop.queue(held["steps"][0]["group"])))

    extra = str(uuid.uuid4())
    group = nabs.call("GET", "/manufacturing/machine-groups")
    ids = {one["name"]: one["id"] for one in group["groups"]}
    save(planned, lambda steps: steps[:1] + [{"id": extra, "title": f"15 Messen · {planned['number']}", "group_id": ids["Messen"], "hours": "1",
                                             "assembly_order_id": planned["id"]}] + steps[2:])
    gone = planned["steps"][1]["id"]
    follow()
    steps = [own["id"] for own in planned["steps"]]
    expect("a new step comes in at its place and a removed one is gone", steps[1] == extra and gone not in steps, planned["steps"])

    groups = [{key: value for key, value in one.items() if key != "standstills"} for one in group["groups"]]
    for one in groups:
        if one["name"] == "Rundschleifen":
            one["exceptions"] = one.get("exceptions", []) + [{"from": str(today), "through": str(today + 13 * DAY), "hours": "16", "reason": "Test"}]
    nabs.call("PUT", "/manufacturing/machine-groups", {"expected_revision": group["revision"], "gap_days": group["gap_days"], "groups": groups,
                                                       **{key: group[key] for key in ("shifts",) if key in group}})
    follow()
    day = next(today + n * DAY for n in range(14) if factory.shop.office(today + n * DAY))  # other hours for two weeks leave a holiday closed
    expect("a second shift saved in NABS is worked", factory.shop.hours("Rundschleifen", day) == 16, (str(day), factory.shop.state["closed"][:3]))

    order = nabs.call("GET", f"/sales/orders/{fewer['sales']}")
    now = max(1, fewer["quantity"] // 2)
    status, answer = nabs.ask("POST", f"/sales/orders/{fewer['sales']}/change", {
        "command_id": str(uuid.uuid4()), "expected_revision": order["revision"], "lines": [{"id": order["lines"][0]["id"], "quantity": ea(now)}]})
    if status < 300:  # the assembly order follows, or the office lowers it
        time.sleep(3)
        nabs.ask("PUT", f"/manufacturing/assembly-orders/{fewer['id']}/quantity", {"quantity": ea(now)})
    follow()
    expect("the customer wants fewer pieces", status < 300 and fewer["quantity"] == now and fewer["moving"] == now, (status, answer if status > 299 else fewer["quantity"]))

    order = nabs.call("GET", f"/sales/orders/{dropped['sales']}")
    status, answer = nabs.ask("POST", f"/sales/orders/{dropped['sales']}/cancellation", {
        "command_id": str(uuid.uuid4()), "expected_revision": order["revision"], "reason": "Test"})
    time.sleep(3)
    follow()
    expect("a cancelled customer order stops", dropped["status"] == "cancelled", (status, answer, dropped["status"]))

    own = taken["steps"][0]
    nabs.call("PUT", f"/manufacturing/workload/orders/{taken['sales']}/steps/{own['id']}/done", {"done": True})
    follow()
    expect("a step a person reports wrongly is shown as a difference", bool(differences(taken)), state["differences"][:3])
    nabs.call("PUT", f"/manufacturing/workload/orders/{taken['sales']}/steps/{own['id']}/done", {"done": False})
    follow()
    expect("and is gone once it is taken back", not differences(taken), differences(taken))

    key, before = str(uuid.uuid4()), len(state["jobs"])
    sell(factory.connector, {"key": key, "sku": "WS-FLANGE", "quantity": 60, "price": "32", "due": str(today + 30 * DAY)})
    follow()
    new = state["jobs"].get(name_id(key, "assembly"))
    expect("an order that the office enters comes to the shop", bool(new) and len(state["jobs"]) == before + 1 and new["quantity"] == 60)

    print(json.dumps({"checked": 10, "failed": failed}))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
