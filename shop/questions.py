"""What if? Questions of visitors, answered by NABS with POST /manufacturing/workload:try. Nothing is saved.

The questions are fixed. A visitor chooses one and never sends anything else, and an answer is kept for a minute, so that
many visitors ask NABS no more than one does.
"""
import collections
import datetime
import threading
import time

from tests.workshop import DAY, GROUPS

KEPT, WEEKS = 60, 5  # seconds, weeks of a second shift


def german(day):
    return datetime.date.fromisoformat(day).strftime("%d.%m.") if day else "–"


def working_weeks(today, days):
    """Monday to Friday of each week, so that a closed weekend stays closed: [(from, through)]."""
    found, day, last = [], today, today + days * DAY
    while day <= last:
        if day.weekday() < 5:
            friday = min(day + (4 - day.weekday()) * DAY, last)
            found.append((str(day), str(friday)))
            day = friday
        day += DAY
    return found


class Questions:
    TITLES = {
        "breakdown": "Eine Fräsmaschine fällt eine Woche aus",
        "shift": "Wo hilft eine zweite Schicht am meisten?",
        "rush": "Können wir einen Eilauftrag annehmen?",
        "material": "Das Material kommt eine Woche später",
        "forward": "Einen Auftrag vorziehen",
    }

    def __init__(self, nabs, state):
        self.nabs, self.state = nabs, state  # state() gives the shop as it is
        self.answers, self.lock = {}, threading.Lock()

    def ask(self, name):
        with self.lock:
            asked, answer = self.answers.get(name, (0, None))
            if time.time() - asked > KEPT:
                answer = {"title": self.TITLES[name]} | getattr(self, name)()
                self.answers[name] = time.time(), answer
            return answer

    # ---- NABS ----

    def now(self, quotation=None):
        load = self.nabs.call("GET", "/manufacturing/workload?weeks=12" + (f"&quotation={quotation}" if quotation else ""))
        self.ids = {group["name"]: group["id"] for group in load["groups"]}
        self.today = datetime.date.fromisoformat(load["today"])
        return load

    def attempt(self, quotation=None, **change):
        return self.nabs.call("POST", "/manufacturing/workload:try?weeks=12" + (f"&quotation={quotation}" if quotation else ""), change)

    def hours(self, group, hours, days):
        return [{"group_id": self.ids[group], "from": first, "through": last, "hours": f"{hours:g}"}
                for first, last in working_weeks(self.today, days)]

    def usual(self, group):
        """Hours of one machine on a working day, as NABS has them."""
        return max(self.state()["hours"][group]["week"])

    @staticmethod
    def late(load):
        return {job["id"] for job in load["jobs"] if job["kind"] == "order" and job["late"]}

    def compare(self, before, after):
        """Both numbers of late orders and what changes, the largest change first."""
        old = {job["id"]: job for job in before["jobs"] if job["kind"] == "order"}
        rows = []
        for job in after["jobs"]:
            was = old.get(job["id"])
            if was and was.get("ready") != job.get("ready") and was.get("ready") and job.get("ready"):
                days = (datetime.date.fromisoformat(job["ready"]) - datetime.date.fromisoformat(was["ready"])).days
                rows.append({"number": job.get("number", ""), "due": german(job.get("delivery_date")), "before": german(was["ready"]),
                             "after": german(job["ready"]), "days": days, "late": job["late"], "was_late": was["late"]})
        rows.sort(key=lambda row: (row["late"] == row["was_late"], -abs(row["days"])))
        return {"late_before": len(self.late(before)), "late_after": len(self.late(after)), "changed": len(rows),
                "later": sum(row["days"] > 0 for row in rows), "rows": rows[:12]}

    # ---- the questions ----

    def breakdown(self):
        group, before = "Fräsen 5-Achs", self.now()
        count = GROUPS[group][0]
        found = self.compare(before, self.attempt(hours=self.hours(group, round(self.usual(group) * (count - 1) / count, 1), 6)))
        more = found["late_after"] - found["late_before"]
        return found | {
            "answer": f"{more} Aufträge mehr werden zu spät fertig." if more > 1 else "Ein Auftrag mehr wird zu spät fertig." if more == 1
            else "Kein zusätzlicher Auftrag wird zu spät fertig. Die anderen drei Maschinen fangen es auf.",
            "note": f"Gerechnet: {group} hat eine Woche lang {count - 1} statt {count} Maschinen. NABS kann beim Durchspielen "
                    "nur Stunden ändern, deshalb sind die Stunden der Gruppe entsprechend gekürzt."}

    def shift(self):
        before = self.now()
        names = {group["id"]: group["name"] for group in before["groups"]}
        waits = collections.Counter(names[job["waits_at"]] for job in before["jobs"] if job["kind"] == "order" and job["late"] and job.get("waits_at"))
        places = [name for name, _ in waits.most_common() if name in GROUPS and self.usual(name) <= 16][:4]
        if not places:
            return {"answer": "Zurzeit wartet kein verspäteter Auftrag vor einer Gruppe, die noch eine Schicht frei hat.", "rows": [],
                    "late_before": len(self.late(before)), "late_after": len(self.late(before)), "changed": 0}
        tried = [(self.compare(before, self.attempt(hours=self.hours(name, min(24, self.usual(name) + 8), WEEKS * 7 - 1))), name) for name in places]
        best, name = min(tried, key=lambda one: (one[0]["late_after"], sum(row["days"] for row in one[0]["rows"])))
        return best | {
            "answer": f"{name}: Mit einer weiteren Schicht für {WEEKS} Wochen sind {best['late_after']} statt {best['late_before']} Aufträge zu spät.",
            "options": [{"name": where, "late": one["late_after"], "changed": one["changed"]} for one, where in tried],
            "note": "Verglichen sind die Gruppen, vor denen verspätete Aufträge am längsten warten: acht Stunden mehr am Tag, Montag bis Freitag."}

    def rush(self):
        inquiry = self.state().get("inquiry")
        if not inquiry:
            return {"answer": "Zurzeit liegt keine Anfrage vor.", "rows": []}
        before = self.now(inquiry["id"])
        [asked] = [job for job in before["jobs"] if job["id"] == inquiry["id"]] or [None]
        if not asked:
            return {"answer": "Zurzeit liegt keine Anfrage vor.", "rows": []}
        after = self.attempt(inquiry["id"], moved=[{"id": asked["id"], "step_id": step["id"], "start": str(self.today)}
                                                   for step in asked["steps"] if step.get("group_id")])
        [won] = [job for job in after["jobs"] if job["id"] == inquiry["id"]]
        found = self.compare(before, after)
        more = found["late_after"] - found["late_before"]
        return found | {
            "answer": f"{inquiry['quantity']} Wellen bis {german(inquiry['due'])}: fertig am {german(won['ready'])}, "
                      + ("also zu spät. " if won["late"] else "also rechtzeitig. ")
                      + (f"{more} andere Aufträge kämen dadurch zu spät." if more > 1 else "Ein anderer Auftrag käme dadurch zu spät." if more == 1
                         else "Kein anderer Auftrag kommt dadurch zu spät."),
            "note": "Die Anfrage liegt als Kalkulation in NABS. Gerechnet: Ihre Arbeit beginnt heute und geht vor. "
                    "Rohmaterial und Härten sind darin nicht enthalten."}

    def material(self):
        before = self.now()
        waiting = {job["sales"] for job in self.state()["jobs"].values() if job["status"] == "material"}
        if not waiting:
            return {"answer": "Zurzeit wartet kein Auftrag auf Rohteile.", "rows": [], "late_before": len(self.late(before)),
                    "late_after": len(self.late(before)), "changed": 0}
        moved = []
        for job in before["jobs"]:
            first = next((step for step in job["steps"] if "done" not in step), None)
            if job["id"] in waiting and first:
                moved.append({"id": job["id"], "step_id": first["id"], "start": str(self.today + 10 * DAY)})
        after = self.attempt(moved=moved[:200])
        found, own = self.compare(before, after), self.late(after) & waiting
        return found | {
            "answer": f"{len(waiting)} Aufträge warten auf Rohteile. Kommen diese erst in zehn Tagen, werden {len(own)} davon zu spät fertig.",
            "note": "Gerechnet: Der erste Arbeitsschritt dieser Aufträge beginnt frühestens in zehn Tagen. Übliche Lieferzeit: drei Tage."}

    def forward(self):
        before = self.now()
        late = [job for job in before["jobs"] if job["kind"] == "order" and job["late"] and job.get("waits_at") and job.get("ready")]
        late.sort(key=lambda job: job["ready"])
        if not late:
            return {"answer": "Zurzeit gibt es keinen verspäteten Auftrag, der wartet.", "rows": []}
        chosen = late[len(late) // 2]
        after = self.attempt(moved=[{"id": chosen["id"], "step_id": step["id"], "start": str(self.today)} for step in chosen["steps"]
                                    if step.get("group_id") and "done" not in step and "begun" not in step])
        [now] = [job for job in after["jobs"] if job["id"] == chosen["id"]]
        found = self.compare(before, after)
        worse = found["later"]
        return found | {
            "answer": f"{chosen['number']} ist am {german(now['ready'])} statt am {german(chosen['ready'])} fertig, "
                      + ("aber immer noch zu spät" if now["late"] else "und damit rechtzeitig") + ". "
                      + (f"Dafür werden {worse} andere Aufträge später fertig." if worse > 1 else "Dafür wird ein anderer Auftrag später fertig." if worse else "Kein anderer Auftrag wird dadurch später."),
            "note": "Gerechnet: Alle offenen Schritte dieses Auftrags kommen an jeder Maschine zuerst dran."}
