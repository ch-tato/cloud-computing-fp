import unittest

from reconcile import reconcile


def line(metric, vm, q):
    return {"metric": metric, "vm": vm, "quantity": q, "tenant": "paas", "unit": "x", "cost": 0.0}


def report(*lines):
    return {"since": "2026-12-21T14:30:00Z", "until": "2026-12-21T16:30:00Z", "lines": list(lines)}


GOOD = report(
    line("vm-hours", "ctr-paas-1", 2.0), line("vm-hours", "ctr-paas-2", 2.0),
    line("container-hours", "ctr:saas-1", 2.0), line("container-hours", "ctr:saas-2", 1.0),
    line("container-hours", "ctr:saas-router", 2.0), line("container-hours", "ctr:saas-db", 2.0),
    line("app-hours", "saas", 7.0),
    line("app-requests", "saas", 1500.0), line("customer-requests", "app-test-1", 20.0),
)


class Reconcile(unittest.TestCase):
    def run_it(self, rep, **kw):
        return reconcile(rep, ["saas"], {"saas-db": "saas"}, **kw)

    def test_levels_add_up(self):
        rows, ok = self.run_it(GOOD)
        self.assertTrue(ok)
        self.assertTrue(any("7.0000 container-hours / 4.0000 VM-hours = 1.75" in r for r in rows))
        self.assertTrue(rows[-1].endswith("the levels add up"))

    def test_app_hours_differ(self):
        rep = report(*[l for l in GOOD["lines"] if l["metric"] != "app-hours"], line("app-hours", "saas", 5.0))
        rows, ok = self.run_it(rep)
        self.assertFalse(ok)
        self.assertTrue(any("DIFFERENT" in r for r in rows))

    def test_customers_above_router(self):
        rep = report(*[l for l in GOOD["lines"] if l["metric"] != "app-requests"], line("app-requests", "saas", 10.0))
        rows, ok = self.run_it(rep)
        self.assertFalse(ok)
        self.assertTrue(any("CUSTOMERS ABOVE ROUTER" in r for r in rows))

    def test_missing_vm_hours_fails(self):
        rep = report(*[l for l in GOOD["lines"] if l["metric"] != "vm-hours"])
        rows, ok = self.run_it(rep)
        self.assertFalse(ok)
        self.assertTrue(any("no vm-hours lines" in r for r in rows))

    def test_polling_estimate(self):
        rows, _ = self.run_it(GOOD, poll_rate=0.2)
        self.assertTrue(any("about 1440 requests of controller polling" in r for r in rows))   # 0.2 * 3600 * 2 h


if __name__ == "__main__":
    unittest.main()
