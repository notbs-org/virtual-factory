"""Weeks of the workshop while everything goes wrong: python3 -m shop.trouble JOURNAL [SEED] [WEEKS]

The shop is killed (SIGKILL) every few seconds. Between it and NABS stands a gate that sometimes says 503, sometimes lets NABS book
something and loses the answer, and sometimes is gone for seconds. At the end, `shop.check` compares every order.
Only for a company with nothing but test data.
"""
import http.client
import http.server
import os
import random
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse

from shop.check import main as check


class Gate:
    def __init__(self, dice):
        self.away, self.count = False, {"passed": 0, "503": 0, "answer lost": 0, "away": 0}
        gate, target = self, urllib.parse.urlsplit(os.environ["NABS_URL"])
        connect = (lambda: http.client.HTTPSConnection(target.netloc, timeout=30, context=ssl.create_default_context(
            cafile=os.environ.get("SSL_CERT_FILE")))) if target.scheme == "https" else lambda: http.client.HTTPConnection(target.netloc, timeout=30)

        class Handler(http.server.BaseHTTPRequestHandler):
            def handle_request(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
                luck = dice.random()
                fate = "away" if gate.away else "503" if luck < 0.03 else "answer lost" if luck < 0.06 else "passed"
                gate.count[fate] += 1
                if fate == "away":
                    self.close_connection = True
                    return
                status, answer = 503, b"{}"
                if fate != "503":
                    line = connect()
                    line.request(self.command, self.path, body, {name: value for name, value in self.headers.items()
                                                                 if name.lower() not in ("host", "connection")} | {"Host": target.netloc})
                    response = line.getresponse()
                    status, answer = response.status, response.read()
                    line.close()
                if fate == "answer lost":
                    self.close_connection = True
                    return
                self.send_response(status)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            do_GET = do_POST = do_PUT = handle_request

            def log_message(self, *_):
                pass

        class Server(http.server.ThreadingHTTPServer):
            def handle_error(self, *_):  # the shop was killed in the middle of a request
                pass

        server = Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        here = f"http://127.0.0.1:{server.server_port}"
        self.env = {"NABS_URL": here, "NABS_TOKEN_URL": here + urllib.parse.urlsplit(os.environ["NABS_TOKEN_URL"]).path}


def main():
    journal, dice = sys.argv[1], random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
    gate, kills, outages = Gate(dice), 0, 0
    began = time.time()
    while True:
        shop = subprocess.Popen([sys.executable, "-m", "shop", "--journal", journal, "--weeks-back", sys.argv[3] if len(sys.argv) > 3 else "3", "--busy", "1.75", "--most", "1000",
                                 "--port", "0", "--catch-up", *(["--machines", sys.argv[4]] if len(sys.argv) > 4 else [])], env=os.environ | gate.env)
        end = time.time() + dice.uniform(4, 14)
        while shop.poll() is None and time.time() < end:
            if dice.random() < 0.02:
                gate.away, outages = True, outages + 1
                time.sleep(dice.uniform(1, 4))
                gate.away = False
            time.sleep(0.2)
        if shop.poll() is not None:
            break
        shop.kill()
        shop.wait()
        kills += 1
    print(f"{time.time() - began:.0f} seconds, killed {kills} times, NABS away {outages} times; requests:", gate.count, flush=True)
    if shop.returncode:
        sys.exit("the shop ended with an error")
    sys.argv = [sys.argv[0], journal]
    check()


if __name__ == "__main__":
    main()
