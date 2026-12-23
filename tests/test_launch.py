import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from migrator.cli import MigrationError, run_migration
from migrator.launch import LaunchError, data_element_expr, launch_rules, parse_launch
from migrator.planner import build_plan
from migrator.scanner import find_all

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "launch_sample.js")
PUSHES = ('window.adobeDataLayer.push({ event: "pageView", page: { pageName: document.title, '
          'pageType: "home" } });\n'
          'document.onclick = function (e) {\n  window.adobeDataLayer.push({ event: "ctaClick", '
          'clickInfo: { ctaName: e.target.id, ctaTag: "a" } });\n};\n')


def load():
    with open(FIXTURE, encoding="utf-8") as fh:
        return parse_launch(fh.read())


class TestParseLaunch(unittest.TestCase):
    def test_counts_and_settings(self):
        launch = load()
        self.assertEqual(len(launch["rules"]), 6)
        self.assertEqual(len(launch["data_elements"]), 10)
        self.assertEqual(launch["settings"]["name"], '"alloy"')

    def test_not_a_launch_file(self):
        with self.assertRaises(LaunchError):
            parse_launch("var x = 1;")

    def test_rule_kinds(self):
        rules = {r["rule"]: r for r in launch_rules(load())}
        self.assertEqual(rules["XDM:ctaClick"]["trigger"], "ctaClick")
        self.assertEqual([p["name"] for p in rules["XDM:ctaClick"]["props"]], ["page_name", "cta_name"])
        self.assertEqual(rules["Target"]["kind"], "personalization")
        self.assertIn("contains", rules["Global | pageView again"]["conditions"][0])
        self.assertEqual([p["name"] for p in rules["Product - add"]["props"]], ["product_id", "price_total"])

    def test_data_element_expressions(self):
        launch = load()
        self.assertEqual(data_element_expr(launch, "Item SKU")[0], 'dl("productContext.sku")')
        self.assertEqual(data_element_expr(launch, "Customer Type")[0], "window.adobeDataLayer[0].user.customerType")
        expr, _, note = data_element_expr(launch, "Item Total")
        self.assertIn('dl("productContext.price")', expr)
        self.assertNotIn("_satellite", expr)
        self.assertIn("custom code", note)


class TestPlanWithLaunch(unittest.TestCase):
    def plan(self, **kw):
        return build_plan(find_all(PUSHES, "a.js"), launch=load(), **kw)

    def events(self, plan):
        return {e["event_type"]: e for e in plan["events"]}

    def test_launch_decides_properties(self):
        e = self.events(self.plan())["adobeDataLayer:pageView"]
        self.assertEqual(list(e["props"]), ["page_name"])
        self.assertEqual(e["props"]["page_name"]["expr"], "document.title")
        self.assertEqual(e["not_in_launch"], ["page_type"])

    def test_launch_only_events_are_added(self):
        ev = self.events(self.plan())
        self.assertEqual(ev["adobeDataLayer:formSubmit"]["amp_event"], "Form Submitted")
        self.assertEqual(ev["adobeDataLayer:formSubmit"]["sites"], [])
        self.assertEqual(ev["adobeDataLayer:add-to-cart"]["amp_event"], "Product Added")

    def test_state_values_use_dl_and_keep_pushes(self):
        ev = self.events(self.plan())
        self.assertEqual(ev["adobeDataLayer:ctaClick"]["props"]["page_name"]["expr"], 'dl("page.pageName")')
        self.assertTrue(ev["adobeDataLayer:ctaClick"]["keep_push"])

    def test_risks(self):
        text = "\n".join(self.plan()["risks"])
        self.assertIn("Target", text)
        self.assertIn("a second time", text)
        self.assertIn("sent to Adobe as a page view", text)
        self.assertIn("defaultConsent", text)
        self.assertIn("No user ID source", text)

    def test_require_consent(self):
        self.assertTrue(self.plan(require_consent=True)["consent"])
        self.assertFalse(self.plan()["consent"])

    def test_pushed_but_not_in_launch(self):
        src = 'adobeDataLayer.push({ event: "mystery", a: 1 });'
        p = build_plan(find_all(src, "a.js"), launch=load())
        self.assertTrue(any("no Launch rule sends it" in r for r in p["risks"]))


class TestLaunchEndToEnd(unittest.TestCase):
    def test_cli_with_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = os.path.join(tmp, "s"), os.path.join(tmp, "o")
            os.makedirs(src)
            with open(os.path.join(src, "c.js"), "w", encoding="utf-8") as fh:
                fh.write(PUSHES)
            r = run_migration(src, out, launch_path=FIXTURE, require_consent=True, log=lambda m: None)
            self.assertEqual(r["patched"], 2)
            with open(os.path.join(out, "patched", "c.js"), encoding="utf-8") as fh:
                patched = fh.read()
            self.assertIn("window.adobeDataLayer.push", patched)          # pushes are kept
            self.assertIn('amplitude.track("Page Viewed"', patched)
            self.assertIn('page_name: dl("page.pageName")', patched)
            with open(os.path.join(out, "amplitude_helpers.js"), encoding="utf-8") as fh:
                self.assertIn("function dl(path)", fh.read())
            with open(os.path.join(out, "amplitude_calls.js"), encoding="utf-8") as fh:
                calls = fh.read()
            self.assertIn('amplitude.track("Product Added"', calls)
            self.assertIn("no scanned file pushes it", calls)
            with open(os.path.join(out, "amplitude_init.js"), encoding="utf-8") as fh:
                self.assertIn("optOut: true", fh.read())

    def test_bad_launch_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "x.js")
            with open(bad, "w") as fh:
                fh.write("nothing here")
            os.makedirs(os.path.join(tmp, "s"))
            with self.assertRaises(MigrationError):
                run_migration(os.path.join(tmp, "s"), os.path.join(tmp, "o"), launch_path=bad, log=print)
            with self.assertRaises(MigrationError):
                run_migration(os.path.join(tmp, "s"), os.path.join(tmp, "o"),
                              launch_path=os.path.join(tmp, "missing.js"), log=print)


if __name__ == "__main__":
    unittest.main()
