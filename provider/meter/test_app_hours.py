"""Tests for app_hours.py.  Run:  cd provider/meter && python3 -m unittest -v"""
import contextlib
import io
import os
import unittest
from unittest import mock

import app_hours as ah

APPS = ["saas", "saas-staging"]


def c(name, status="running", tenant="paas"):
    return {"name": name, "status": status, "tenant": tenant}


class Classify(unittest.TestCase):
    def test_names(self):
        k = lambda n, g=None: ah.classify(n, APPS, g or {})
        self.assertEqual(k("saas-3"), "saas")
        self.assertEqual(k("saas-router"), "saas")
        self.assertEqual(k("saas-staging-2"), "saas-staging")      # longest app wins
        self.assertEqual(k("saas-staging-router"), "saas-staging")
        self.assertEqual(k("saas-db"), "saas-db")                  # unmatched: own name
        self.assertEqual(k("saas-db", {"saas-db": "saas"}), "saas")
        self.assertEqual(k("saas-staging"), "saas-staging")        # not a replica or router
        self.assertEqual(k("other-1"), "other-1")


class Counting(unittest.TestCase):
    LIST = [c("saas-3"), c("saas-4"), c("saas-router"), c("saas-db"), c("saas-staging-2"),
            c("saas-staging-router"), c("saas-1", "error"), c("saas-2", "creating"),
            c("web", tenant="tenant-x")]

    def test_only_running_are_counted(self):
        r = ah.count_by_app(self.LIST, APPS, {})
        self.assertEqual(r[("paas", "saas")], 3)               # 2 replicas + router; error/creating ignored
        self.assertEqual(r[("paas", "saas-staging")], 2)
        self.assertEqual(r[("paas", "saas-db")], 1)

    def test_group_and_tenant_filter(self):
        r = ah.count_by_app(self.LIST, APPS, {"saas-db": "saas"}, tenant="paas")
        self.assertEqual(r[("paas", "saas")], 4)
        self.assertNotIn(("tenant-x", "web"), r)


class Cli(unittest.TestCase):
    def run_cli(self, *args, token="t"):
        out = io.StringIO()
        env = {"VDC_TOKEN": token} if token else {}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(ah, "fetch", return_value=Counting.LIST), \
                contextlib.redirect_stdout(out):
            code = ah.main(list(args))
        return code, out.getvalue().splitlines()

    def test_output_lines(self):
        code, lines = self.run_cli("--app", "saas", "--app", "saas-staging", "--group", "saas-db=saas")
        self.assertEqual(code, 0)
        self.assertEqual(lines, ["paas saas 4", "paas saas-staging 2", "tenant-x web 1"])

    def test_needs_token(self):
        with self.assertRaises(SystemExit):
            self.run_cli("--app", "saas", token=None)

    def test_bad_group(self):
        with self.assertRaises(SystemExit):
            self.run_cli("--app", "saas", "--group", "oops")


if __name__ == "__main__":
    unittest.main()
