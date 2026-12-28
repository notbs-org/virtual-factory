"""Split-screen boundaries. No ERP, broker, browser or OIP installation required."""
import http.client
import http.server
import json
import threading
import unittest
from unittest.mock import patch

import bridge
from live.orders import DisplayRun, Example, each, summary
from live.server import Factory, Handler


class Demo(unittest.TestCase):
    def setUp(self):
        self.example = Example("AO-00000003")

    def test_only_confirmed_pieces_change_the_public_material_totals(self):
        order = self.example.order(None)
        for piece in [1, 1, 2, 3, 4, 5, 6]:
            order = self.example.report_piece(order, piece)
        order["created_by"] = "private actor"
        result = summary(self.example, order)
        self.assertNotIn("private actor", json.dumps(result))
        self.assertNotIn("command_id", json.dumps(result))
        self.assertEqual(result["done"], 6)
        self.assertEqual([p["consumed"] for p in result["components"]], ["24", "6", "96"])
        self.assertTrue(all(p["reserved"] == "0" for p in result["components"]))

    def test_operator_changes_the_planned_quantity(self):
        run = DisplayRun(self.example, None, self.example.number, None, lambda **fields: None)
        run.look(first=True)
        changed = dict(run.order, quantity=each(4), open=each(4))
        with patch.object(self.example, "order", return_value=changed):
            with self.assertRaisesRegex(bridge.Stop, "Montagemenge"):
                run.look()

    def test_browser_can_only_start_one_local_example(self):
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.factory = Factory()
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                origin = f"http://127.0.0.1:{server.server_port}"

                def start(site, host=None):
                    conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                    try:
                        headers = {"Origin": site, "X-Factory": "example"}
                        if host:
                            headers["Host"] = host
                        conn.request("POST", "/start", headers=headers)
                        return conn.getresponse().status
                    finally:
                        conn.close()

                with patch.object(Factory, "worker"):
                    self.assertEqual(start("https://example.com"), 403)
                    self.assertEqual(start(origin), 202)
                    self.assertEqual(start(origin), 409)
                    server.factory = Factory("AO-00000003")
                    self.assertEqual(start(origin), 403)
                    self.assertEqual(server.factory.serial, 0)
                    public = "factory.example.org"
                    server.factory = Factory(example_host=public)
                    self.assertEqual(start(origin), 405)
                    self.assertEqual(start("https://" + public, public), 405)
                    self.assertFalse(server.factory.start())
                    self.assertTrue(server.factory.state["watching"])
                    with self.assertRaises(ValueError):
                        Factory("AO-00000003", public)
            finally:
                server.shutdown()
                thread.join()

    def test_only_the_public_example_may_repeat(self):
        for factory in (Factory(), Factory("AO-00000007")):
            with self.assertRaises(ValueError):
                factory.broadcast()
        factory = Factory(example_host="factory.example.org")
        with patch("live.server.produce") as produce:
            factory.worker(factory.prepare())
            number, connected, update, advance = produce.call_args.args
            self.assertFalse(connected)
            update(counted=6)
            self.assertNotEqual(number, advance())
            self.assertEqual(factory.state["counted"], 0)


if __name__ == "__main__":
    unittest.main()
