"""Split screen. A browser can start only synthetic orders."""
import argparse
import http.server
import json
import mimetypes
import os
import re
import threading
import time
from pathlib import Path

import bridge
from .orders import Example, produce, summary

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "live/web"
OIP = Path("/oip")
THREE = Path("/three")
ASSETS = {
    "/brand.svg": ROOT / "brand.svg", "/favicon.svg": ROOT / "favicon.svg",
    "/": WEB / "index.html", "/app.js": WEB / "app.js",
    "/cell.js": WEB / "cell.js", "/style.css": WEB / "style.css",
    "/scene.json": ROOT / "line/scene.json",
    "/three.module.js": THREE / "build/three.module.js",
    "/three.core.js": THREE / "build/three.core.js",
    "/loaders/GLTFLoader.js": THREE / "examples/jsm/loaders/GLTFLoader.js",
    "/utils/BufferGeometryUtils.js": THREE / "examples/jsm/utils/BufferGeometryUtils.js",
    "/utils/SkeletonUtils.js": THREE / "examples/jsm/utils/SkeletonUtils.js",
    "/controls/OrbitControls.js": THREE / "examples/jsm/controls/OrbitControls.js",
    "/robot.glb": OIP / "public/models/SixAxisRobot.glb",
    "/color.webp": OIP / "public/models/sixaxis/BaseColor.webp",
    "/rig.json": OIP / "examples/parts/six-axis-robot/rig.json",
    "/license.txt": ROOT / "LICENSE", "/three-license.txt": THREE / "LICENSE",
    "/oip-license.txt": OIP / "LICENSE", "/oip-notices.txt": OIP / "THIRD_PARTY_NOTICES.md",
}


class Factory:
    def __init__(self, order=None, example_host=None):
        if order and example_host:
            raise ValueError("A connected order requires local mode")
        self.example_host = example_host
        self.lock = threading.Condition()
        self.serial = 0
        self.order = order
        self.sequence = 0
        self.viewers = 0
        example = Example("AO-00000003")
        self.state = dict(connected=bool(order), watching=bool(example_host), phase="idle", counted=0, seconds=0,
                          order=None if order else summary(example, example.order(None)))
        self.update()

    def update(self, **fields):
        with self.lock:
            self.state.update(fields)
            # Serialize once, regardless of how many viewers share the cell.
            data = json.dumps(self.state, separators=(",", ":"), allow_nan=False)
            self.event = b"data:" + data.encode() + b"\n\n"
            self.sequence += 1
            self.lock.notify_all()

    def start(self):
        with self.lock:
            if self.example_host or self.state["phase"] not in ("idle", "done", "stopped"):
                return False
            if self.order and self.serial:
                return False
            number = self.prepare()
            threading.Thread(target=self.worker, args=(number,), daemon=True).start()
            return True

    def prepare(self):
        number = self.order or f"AO-{self.serial+3:08d}"
        self.serial += 1
        example = None if self.order else Example(number)
        self.update(phase="starting", frame=None, seconds=0, counted=0, plc="idle",
                    order=summary(example, example.order(None)) if example else None)
        return number

    def broadcast(self):
        if not self.example_host or self.order:
            raise ValueError("A broadcast needs a public example host")
        while True:
            self.worker(self.prepare())
            if self.state["phase"] == "stopped":
                time.sleep(10)

    def relay(self):
        """One-way snapshots. The only feedback is the presence of SSE viewers."""
        snapshot = Path("/feed/live.json")
        audience = Path("/audience/present")
        last = None
        while True:
            with self.lock:
                viewers = self.viewers
            if viewers:
                audience.touch()
            else:
                audience.unlink(missing_ok=True)
            try:
                stamp = snapshot.stat().st_mtime_ns
                if time.time_ns() - stamp > 12_000_000_000:
                    raise TimeoutError
                if stamp != last:
                    self.update(**json.loads(snapshot.read_bytes()))
                    last = stamp
            except (OSError, ValueError):
                if self.state["phase"] != "stopped":
                    self.update(phase="stopped", link=None)
            time.sleep(0.06 if viewers else 0.4)

    def worker(self, number):
        try:
            produce(number, bool(self.order), self.update, self.prepare if self.example_host else None)
        except Exception as error:
            print("Line stopped:", str(error) if isinstance(error, bridge.Stop) else type(error).__name__)
            self.update(phase="stopped")
        else:
            self.update(phase="done")


class Handler(http.server.BaseHTTPRequestHandler):
    def allowed_origin(self):
        host = self.headers.get("Host", "")
        public = self.server.factory.example_host
        if public:
            return "https://" + public if host == public else None
        if re.fullmatch(r"(localhost|127\.0\.0\.1)(:\d+)?", host):
            return "http://" + host
        return None

    def log_message(self, *_):
        pass

    def headers_for(self, status, mime, length=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' "
                         "'sha256-p9ruqrrvUoHk8B1W8x6/urtDxl5eLM2f53RCknrG03c='; "
                         "frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def do_GET(self):
        if not self.allowed_origin():
            return self.send_error(403)
        if self.path == "/events":
            return self.events()
        path = ASSETS.get(self.path)
        if not path or not path.is_file():
            return self.send_error(404)
        data = path.read_bytes()
        mime = mimetypes.guess_type(self.path)[0] or "application/octet-stream"
        if self.path == "/":
            mime = "text/html; charset=utf-8"
        self.headers_for(200, mime, len(data))
        self.wfile.write(data)

    def events(self):
        self.headers_for(200, "text/event-stream")
        factory = self.server.factory
        last = -1
        self.connection.settimeout(10)
        with factory.lock:
            factory.viewers += 1
        try:
            while True:
                with factory.lock:
                    changed = factory.lock.wait_for(lambda: last != factory.sequence, timeout=5)
                    last, event = factory.sequence, factory.event
                self.wfile.write(event if changed else b": keepalive\n\n")
        except OSError:
            pass
        finally:
            with factory.lock:
                factory.viewers -= 1

    def do_POST(self):
        if self.server.factory.example_host:
            return self.send_error(405)
        origin = self.allowed_origin()
        if (self.path != "/start" or self.server.factory.order or not origin or
                self.headers.get("Origin") != origin or
                self.headers.get("X-Factory") != "example"):
            return self.send_error(403)
        self.headers_for(202 if self.server.factory.start() else 409, "text/plain", 0)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--order", help="Book this assembly order in a synthetic NABS company")
    mode.add_argument("--example-host", help="Serve only the in-memory example behind an HTTPS proxy")
    mode.add_argument("--relay-host", help="Serve read-only worker snapshots behind an HTTPS proxy")
    args = parser.parse_args()
    host = args.relay_host or args.example_host
    if host and not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,}", host):
        parser.error("Expected a DNS name without scheme, path or port")
    if args.order:
        if not re.fullmatch(r"AO-[0-9]{8,}", args.order):
            parser.error("Expected an assembly order number")
        for key in ("NABS_URL", "NABS_TOKEN_URL", "NABS_TENANT", "NABS_ORGANIZATION",
                    "NABS_CLIENT_ID", "NABS_CLIENT_SECRET"):
            if not os.getenv(key) or (key.endswith("URL") and not os.environ[key].startswith("https://")):
                parser.error(f"Check {key}")
    with http.server.ThreadingHTTPServer(("0.0.0.0", 8090), Handler) as server:
        server.factory = Factory(args.order, host)
        if args.order:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            confirm = input(f"Real stock movements! Type {args.order} to start, or Enter to exit: ")
            if confirm != args.order:
                return
            server.factory.start()
            threading.Event().wait()
        else:
            if host:
                target = server.factory.relay if args.relay_host else server.factory.broadcast
                threading.Thread(target=target, daemon=True).start()
            server.serve_forever()


if __name__ == "__main__":
    main()
