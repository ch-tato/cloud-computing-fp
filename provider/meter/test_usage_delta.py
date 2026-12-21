"""Tests for usage_delta.py with fake routers / SaaS endpoints on localhost.
Run:  cd provider/meter && python3 -m unittest -v
"""
import contextlib
import io
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import usage_delta as ud


class FakeApp:
    """One app: a router status page and a /usage page, each guarded by its own token."""

    def __init__(self, router_token="rt", usage_token="ut"):
        self.total = 0
        self.customers = {}
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/__router/status":
                    ok = self.headers.get("X-Router-Token") == router_token
                    body = ("Active connections: 1 \nserver accepts handled requests\n"
                            f" 10 10 {outer.total}\nReading: 0 Writing: 1 Waiting: 0 \n")
                elif self.path == "/usage":
                    ok = self.headers.get("X-Usage-Token") == usage_token
                    body = json.dumps({"app": "saas", "customers": [
                        {"id": k, "requests": v} for k, v in outer.customers.items()]})
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200 if ok else 401)
                self.end_headers()
                self.wfile.write(body.encode() if ok else b"unauthorized")

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "state")
        self.apps = []
        for name, content in (("rt", "rt\n"), ("ut", "ut\n")):
            with open(os.path.join(self.tmp.name, name), "w") as f:
                f.write(content)

    def app(self):
        a = FakeApp()
        self.addCleanup(a.close)
        return a

    def run_cli(self, mode, *extra, token="rt"):
        argv = [mode, "--lab-pc", "127.0.0.1", "--tenant", "tenant-p", "--state-dir", self.state,
                "--token-file", os.path.join(self.tmp.name, token), *extra]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = ud.main(argv)
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else 1
        return code, out.getvalue().splitlines(), err.getvalue()

    def state_file(self, kind):
        with open(os.path.join(self.state, kind + ".json")) as f:
            return json.load(f)


class Units(unittest.TestCase):
    def test_stub_status(self):
        text = "Active connections: 2 \nserver accepts handled requests\n 5 5 123\nReading: 0\n"
        self.assertEqual(ud.parse_stub_status(text), 123)
        with self.assertRaises(ValueError):
            ud.parse_stub_status("garbage")

    def test_usage_format(self):
        self.assertEqual(ud.parse_usage('{"customers":[{"id":"a-1","requests":"7"}]}'), {"a-1": 7})
        with self.assertRaises(ValueError):
            ud.parse_usage('{"nope": 1}')

    def test_compute_delta(self):
        self.assertEqual(ud.compute_delta(None, 500, seeded=False), 0)    # first run: baseline
        self.assertEqual(ud.compute_delta(None, 40, seeded=True), 40)     # new name after start
        self.assertEqual(ud.compute_delta(100, 130, True), 30)
        self.assertEqual(ud.compute_delta(100, 100, True), 0)
        self.assertEqual(ud.compute_delta(100, 7, True), 7)               # counter reset

    def test_label(self):
        self.assertEqual(ud.label("a b"), "a-b")


class RouterMode(Base):
    def test_first_run_then_deltas_then_reset(self):
        a = self.app()
        a.total = 500
        spec = f"saas:{a.port}"
        self.assertEqual(self.run_cli("router", "--app", spec)[1], ["tenant-p saas 0"])
        a.total = 530
        self.assertEqual(self.run_cli("router", "--app", spec)[1], ["tenant-p saas 30"])
        a.total = 530
        self.assertEqual(self.run_cli("router", "--app", spec)[1], ["tenant-p saas 0"])
        a.total = 7
        self.assertEqual(self.run_cli("router", "--app", spec)[1], ["tenant-p saas 7"])

    def test_dry_run_never_writes_state(self):
        a = self.app()
        a.total = 100
        spec = f"saas:{a.port}"
        self.assertEqual(self.run_cli("router", "--app", spec, "--dry-run")[1], ["tenant-p saas 0"])
        self.assertFalse(os.path.exists(os.path.join(self.state, "router.json")))
        self.run_cli("router", "--app", spec)            # real baseline
        a.total = 160
        self.assertEqual(self.run_cli("router", "--app", spec, "--dry-run")[1], ["tenant-p saas 60"])
        self.assertEqual(self.run_cli("router", "--app", spec)[1], ["tenant-p saas 60"])  # still 60: dry run kept it

    def test_failed_app_is_skipped_and_state_kept(self):
        a, b = self.app(), self.app()
        a.total, b.total = 10, 20
        specs = ["--app", f"a:{a.port}", "--app", f"b:{b.port}"]
        self.run_cli("router", *specs)
        a.total = 15
        b.close()
        code, out, err = self.run_cli("router", *specs)
        self.assertEqual((code, out), (0, ["tenant-p a 5"]))
        self.assertIn("b:", err)
        self.assertEqual(self.state_file("router")["b"]["last"], 20)

    def test_everything_failing_is_an_error(self):
        a = self.app()
        port = a.port
        a.close()
        code, out, _ = self.run_cli("router", "--app", f"saas:{port}")
        self.assertEqual((code, out), (1, []))

    def test_wrong_token_is_an_error(self):
        a = self.app()
        code, out, _ = self.run_cli("router", "--app", f"saas:{a.port}", token="ut")
        self.assertEqual((code, out), (1, []))

    def test_port_from_apps_file_and_missing_port_skipped(self):
        a = self.app()
        a.total = 9
        path = os.path.join(self.tmp.name, "apps.json")
        with open(path, "w") as f:
            json.dump({"saas": {"campus_port": a.port}, "web": {"image": "x"}}, f)
        code, out, err = self.run_cli("router", "--apps", path)
        self.assertEqual((code, out), (0, ["tenant-p saas 0"]))
        self.assertIn("web: no campus port", err)

    def test_missing_token_file(self):
        a = self.app()
        code, out, _ = self.run_cli("router", "--app", f"saas:{a.port}", token="nope")
        self.assertNotEqual(code, 0)
        self.assertEqual(out, [])


class SaasMode(Base):
    def test_per_customer_deltas(self):
        a = self.app()
        spec = f"saas:{a.port}"
        a.customers = {"x-1": 10, "y-2": 5}
        self.assertEqual(self.run_cli("saas", "--app", spec, token="ut")[1],
                         ["tenant-p x-1 0", "tenant-p y-2 0"])
        a.customers = {"x-1": 25, "y-2": 5, "z-3": 4}                 # z-3 registered after we started
        self.assertEqual(self.run_cli("saas", "--app", spec, token="ut")[1],
                         ["tenant-p x-1 15", "tenant-p y-2 0", "tenant-p z-3 4"])

    def test_wrong_token_prints_nothing_and_keeps_state(self):
        a = self.app()
        spec = f"saas:{a.port}"
        a.customers = {"x-1": 10}
        self.run_cli("saas", "--app", spec, token="ut")
        a.customers = {"x-1": 99}
        code, out, _ = self.run_cli("saas", "--app", spec, token="rt")
        self.assertEqual((code, out), (1, []))
        self.assertEqual(self.state_file("saas")[f"saas/x-1"]["last"], 10)

    def test_label_has_no_spaces(self):
        a = self.app()
        a.customers = {"big shop-1": 3}
        out = self.run_cli("saas", "--app", f"saas:{a.port}", token="ut")[1]
        self.assertEqual(out, ["tenant-p big-shop-1 0"])

    def test_saas_needs_an_app(self):
        code, _, _ = self.run_cli("saas", token="ut")
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
