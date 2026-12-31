"""What the shop wants to tell NABS and cannot: python3 -m shop.gaps

One request per gap, on an order that it creates. It prints what NABS answers, so that each release can be asked again. The
proposals behind the requests are in docs/workshop-requirements.md. Only for a test company.
"""
import datetime
import json
import sys
import time as clock
import uuid

from shop.connector import Connector, Nabs, Refused, name_id


def sell(connector, event):
    """A customer order, as the shop does it: Inventory may hear of it a moment later."""
    for _ in range(30):
        try:
            return connector.ordered(event)
        except Refused:
            clock.sleep(0.5)
    raise SystemExit("NABS does not take the order")


def main():
    shop = Connector()
    nabs, today = shop.nabs, str(shop.today())
    key = str(uuid.uuid4())
    sell(shop, {"key": key, "sku": "WS-SHAFT", "quantity": 100, "price": "48", "due": str(shop.today() + datetime.timedelta(60))})
    sales, assembly = name_id(key, "sales"), name_id(key, "assembly")

    def job():
        return next(one for one in nabs.call("GET", "/manufacturing/workload?weeks=1")["jobs"] if one["id"] == sales)
    steps, group = job()["steps"], shop.groups()["CNC-Drehen"]
    turning = steps[1]["id"]
    path = f"/manufacturing/workload/orders/{sales}/steps"
    machine, second = name_id("machine", "CNC-Drehen", 0), name_id("machine", "CNC-Drehen", 1)
    shop.name_machines()

    def report(kind, begins, ends=None, **more):
        """What machine 1 of the group did last night, when nobody works."""
        day = str(shop.today() - datetime.timedelta(1))
        return {"machine_id": machine, "kind": kind, "from": f"{day}T{begins}:00Z", "step": {"order_id": sales, "step_id": turning}} | (
            {"to": f"{day}T{ends}:00Z"} if ends else {}) | more
    found = []

    def gap(name, request, fine=lambda status, answer: status < 300):
        status, answer = nabs.ask(*request)
        there = fine(status, answer)
        found.append(there)
        print(f"{'there now' if there else 'missing  '}  {name}\n    {request[0]} {request[1].replace(sales, '{order}').replace(turning, '{step}').replace(group, '{group}')}"
              f" {json.dumps(request[2], ensure_ascii=False)[:230] if len(request) > 2 else ''}\n    -> {status} {Nabs.reason(answer) if status > 299 else ''}")

    gap("P1 a machine reports what it did", ("PUT", f"/manufacturing/machine-reports/{uuid.uuid4()}", report("run", "02:12", "03:25", good=40, scrap=2)))
    gap("P1 a machine reports that it stood", ("PUT", f"/manufacturing/machine-reports/{uuid.uuid4()}", report("standstill", "03:40", "03:55")))
    gap("P1 a step is interrupted", ("PUT", f"{path}/{turning}/interrupted", {"at": f"{today}T10:00:00Z", "reason": "Schichtende"}))
    standstills = f"/manufacturing/machine-groups/{group}/standstills/"
    gap("P1 a standstill from 10:12 to 11:25", ("PUT", standstills + str(uuid.uuid4()), {
        "since": f"{today}T10:12:00Z", "ended": f"{today}T11:25:00Z", "reason": "Werkzeugbruch"}))
    gap("P1 which machine stands", ("PUT", standstills + str(uuid.uuid4()), {"reason": "Werkzeugbruch", "ended": today, "machine_id": second}))
    later = steps[-1]["id"]
    nabs.call("PUT", f"{path}/{later}/done", {"done": True})
    gap("P2 NABS doubts a last step that is done before the others", ("GET", "/workspace/order-checks"),
        fine=lambda status, answer: status == 200 and any(one["order_id"] == sales for one in answer["items"]))
    held = job()
    print("\nWhat a step shows:", sorted({key for step in held["steps"] for key in step}))
    print("What an order shows:", sorted(held))
    gap("P2 rework: a person on the shop floor asks for a batch", ("POST", f"{path}/{turning}/rework", {"pieces": 3, "reason": "Maß"}))
    gap("P2 the queue in front of a group", ("GET", f"/manufacturing/machine-groups/{group}/queue"))
    gap("P2 a trial with one machine less", ("POST", "/manufacturing/workload:try", {
        "standstills": [{"group_id": group, "machines": 1, "since": today, "until": str(shop.today() + datetime.timedelta(7))}]}))
    gap("P3 utilization and OEE", ("GET", f"/manufacturing/machine-groups/{group}/performance?from={today}&through={today}"))
    print(f"\n{found.count(False)} of {len(found)} are missing")
    order = nabs.call("GET", f"/sales/orders/{sales}")
    status, _ = nabs.ask("POST", f"/sales/orders/{sales}/cancellation", {
        "command_id": str(uuid.uuid4()), "expected_revision": order["revision"], "reason": "Prüfung der Schnittstelle"})
    print("the order is cancelled again" if status == 200 else f"cancel the order by hand, please ({status})")
    sys.exit(0)


if __name__ == "__main__":
    main()
