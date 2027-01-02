"""The hall as a web page: what the shop does right now, for everybody to see and for nobody to change.

The browser gets the state as server-sent events and may ask the fixed questions of questions.py. It never gets an access to NABS.
"""
import datetime
import http.server
import json
import os
import re
import threading
import time
import zipfile
from pathlib import Path

from shop import yard
from shop.preview import pictures
from shop.questions import Questions
from shop.simulation import text

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "shop/web"
THREE = Path(os.environ.get("SHOP_THREE", "/three"))  # the npm package three 0.188.0
FILES = {
    "/": WEB / "index.html", "/app.js": WEB / "app.js", "/hall.js": WEB / "hall.js", "/yard.js": WEB / "yard.js", "/style.css": WEB / "style.css",
    "/three.module.js": THREE / "build/three.module.js", "/three.core.js": THREE / "build/three.core.js",
    "/loaders/GLTFLoader.js": THREE / "examples/jsm/loaders/GLTFLoader.js",
    "/utils/BufferGeometryUtils.js": THREE / "examples/jsm/utils/BufferGeometryUtils.js",
    "/utils/SkeletonUtils.js": THREE / "examples/jsm/utils/SkeletonUtils.js",
    "/controls/OrbitControls.js": THREE / "examples/jsm/controls/OrbitControls.js",
    "/license.txt": ROOT / "LICENSE", "/three-license.txt": THREE / "LICENSE", "/notices.txt": ROOT / "shop/NOTICES.txt"}
KINDS = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".txt": "text/plain", ".json": "application/json",
         ".glb": "model/gltf-binary"}
VIEWERS = 200
PACE, KEPT = 0.5, 600  # seconds between two pictures of the time lapse, seconds until it is made anew


def models():
    """The scene and the models of tests/hall.oip, so that the hall looks the same in Open Industry Project and here."""
    found = {}
    with zipfile.ZipFile(ROOT / "tests/hall.oip") as hall:
        found["/scene.json"] = hall.read("scene.json")
        for name in hall.namelist():
            if match := re.fullmatch(r"parts/workshop\.(\w+)/assets/\w+\.glb", name):
                found[f"/models/{match[1]}.glb"] = hall.read(name)
    return found


def snapshot(shop, links):
    """What everybody may see. Without `links`, the address of NABS for people, there is no link to an order."""
    state = shop.state
    shop.queues = None
    machines = []
    for one in state["machines"]:
        own, seen = one["work"], {key: one[key] for key in ("id", "name", "group", "status", "since")}
        if one["down"]:
            seen["reason"], seen["down_since"] = one["down"]["reason"], one["down"]["since"]
        if own:
            job, end = state["jobs"][own["job"]], shop.ends(one)
            step = next(step for step in job["steps"] if step["id"] == own["step"])
            seen["work"] = {"number": job["number"], "order": job["order"], "sku": job["sku"], "article": job["article"], "due": job["due"],
                            "step": step["title"].rpartition(" · ")[0], "target": own["pieces"], "good": own["good"], "scrap": own["scrap"],
                            "rework": own["rework"], "times": {
                                kind: {"planned": round(minutes), "real": step["took"][kind] + (own["phase"] if one["status"] == kind else 0)}
                                for kind, minutes in (("setup", step["setup"]), ("run", step["piece"] * own["pieces"]))}, "left": shop.left(one), "ends": end and text(end),
                            "link": links and f"{links}/manufacturing/assembly-orders/{job['id']}"}
        machines.append(seen)
    queues = {group: [{key: state["jobs"][waiting[-1]][key] for key in ("number", "article", "quantity", "due")} for waiting in shop.queue(group)]
              for group in dict.fromkeys(one["group"] for one in state["machines"])}
    kinds = [job["status"] for job in state["jobs"].values()]
    return {
        "now": state["now"], "machines": machines, "totals": state["totals"],
        "queues": {group: {"count": len(waiting), "first": waiting[:6]} for group, waiting in queues.items()},
        "yard": yard.snapshot(shop) if "yard" in state else None,
        "orders": {kind: kinds.count(kind) for kind in ("material", "waiting", "working", "outside", "again", "ready", "shipped")}}


def connection(factory):
    """How the shop and NABS get on. `checked` is when they were last compared, None before the first time."""
    counts, checked = factory.journal.count(), factory.checked
    return {"away": bool(factory.away), "waiting": counts.get("open", 0), "refused": counts.get("refused", 0), "unclear": counts.get("unclear", 0), "stuck": counts["stuck"], "short": counts["short"],
            "checked": checked and text(datetime.datetime.fromtimestamp(checked, factory.connector.zone).replace(tzinfo=None)) or None,
            "differences": len(factory.shop.state["differences"])}


def serialized(state):
    return b"data:" + json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode() + b"\n\n"


class Page:
    """The latest state, serialized once for all viewers."""

    def __init__(self, factory):
        self.factory, self.lock = factory, threading.Condition()
        self.links = os.environ.get("SHOP_LINKS", "").rstrip("/")  # NABS_URL may be an internal address, so it is never shown
        self.questions = Questions(factory.connector.reader, lambda: factory.shop.state)
        self.number, self.event, self.viewers, self.files = 0, b"", 0, models()
        self.made, self.lapse, self.making = -KEPT, [], threading.Lock()
        self.host = os.environ.get("SHOP_HOST")
        self.changed()
        factory.on_change = self.changed

    def changed(self):
        event = serialized(snapshot(self.factory.shop, self.links) | {"nabs": connection(self.factory), "wires": self.factory.links.ways})
        with self.lock:
            self.number, self.event = self.number + 1, event
            self.lock.notify_all()

    def preview(self):
        """The next working day, made once for all viewers from what the journal holds."""
        with self.making:
            if time.monotonic() - self.made > KEPT:
                self.lapse = [serialized(one) for one in pictures(self.factory.journal.load(), lambda shop: snapshot(shop, self.links))]
                self.made = time.monotonic()
            return self.lapse


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, status, kind, data=None):
        self.send_response(status)
        self.send_header("Content-Type", kind + ("; charset=utf-8" if not kind.startswith("model") else ""))
        self.send_header("Cache-Control", "no-store" if not kind.startswith("model") else "max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; script-src 'self' "  # the import map
                         "'sha256-p9ruqrrvUoHk8B1W8x6/urtDxl5eLM2f53RCknrG03c='; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        if data is not None:
            self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if data is not None and self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        page, host = self.server.page, self.headers.get("Host", "")
        if not (host == page.host if page.host else re.fullmatch(r"(localhost|127\.0\.0\.1)(:\d+)?", host)):
            return self.send_error(403)
        if self.path == "/events":
            return self.stream(page, self.events)
        if self.path == "/preview":
            return self.stream(page, self.preview)
        if self.path.startswith("/ask/") and self.path[5:] in Questions.TITLES:
            try:
                return self.answer(200, KINDS[".json"], json.dumps(page.questions.ask(self.path[5:]), ensure_ascii=False).encode())
            except Exception as error:  # NABS is away: the page says so
                print("question:", type(error).__name__, error, flush=True)
                return self.answer(503, KINDS[".json"], b"{}")
        kind = KINDS.get(Path(self.path).suffix or ".html")
        data = page.files.get(self.path)
        if data is None and self.path in FILES and FILES[self.path].is_file():
            data = FILES[self.path].read_bytes()
        if data is None:
            return self.send_error(404)
        self.answer(200, kind, data)

    do_HEAD = do_GET

    def stream(self, page, send):
        if self.command == "HEAD" or page.viewers >= VIEWERS:
            return self.send_error(503)
        self.answer(200, "text/event-stream")
        self.connection.settimeout(10)
        with page.lock:
            page.viewers += 1
        try:
            send(page)
        except OSError:
            pass
        finally:
            with page.lock:
                page.viewers -= 1

    def events(self, page):
        last = -1
        while True:
            with page.lock:
                changed = page.lock.wait_for(lambda: last != page.number, timeout=15)
                last, event = page.number, page.event
            self.wfile.write(event if changed else b": still here\n\n")

    def preview(self, page):
        for event in page.preview():
            self.wfile.write(event)
            time.sleep(PACE)
        self.wfile.write(b"event: end\ndata:\n\n")


def serve(factory, port):
    with http.server.ThreadingHTTPServer((os.environ.get("SHOP_LISTEN", "127.0.0.1"), port), Handler) as server:
        server.page = Page(factory)
        print(f"The hall is at http://127.0.0.1:{port}/", flush=True)
        server.serve_forever()
