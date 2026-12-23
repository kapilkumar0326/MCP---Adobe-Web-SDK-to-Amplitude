import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from migrator.cli import run_migration
from migrator.planner import build_plan
from migrator.scanner import find_all, find_datalayer_pushes

PAGE_VIEW = ('window.adobeDataLayer.push({ event: "pageView", page: { pageName: document.title, '
             'pageURL: window.location.href }, user: { loginStatus: "guest" } });')


def plan_for(src):
    return build_plan(find_all(src, "a.js"))


class TestDataLayer(unittest.TestCase):
    def test_finds_push_with_and_without_window(self):
        self.assertEqual(len(find_datalayer_pushes(PAGE_VIEW, "a.js")), 1)
        self.assertEqual(len(find_datalayer_pushes('adobeDataLayer.push({event:"x"});', "a.js")), 1)

    def test_assignment_is_not_a_push(self):
        self.assertEqual(find_datalayer_pushes("window.adobeDataLayer = window.adobeDataLayer || [];", "a.js"), [])

    def test_event_and_properties(self):
        e = plan_for(PAGE_VIEW)["events"][0]
        self.assertEqual(e["event_type"], "adobeDataLayer:pageView")
        self.assertEqual(e["amp_event"], "Page Viewed")
        self.assertEqual(list(e["props"]), ["page_name", "page_url", "login_status"])

    def test_cta_click_name_and_deduped_props(self):
        src = ('adobeDataLayer.push({ event: "ctaClick", clickInfo: { pageUrl: window.location.href }, '
               'page: { pageUrl: window.location.href } });')
        e = plan_for(src)["events"][0]
        self.assertEqual(e["amp_event"], "CTA Clicked")
        self.assertEqual(list(e["props"]), ["page_url"])

    def test_state_update_and_dynamic_event_are_risks(self):
        p = plan_for('adobeDataLayer.push({ page: { name: "x" } });\nadobeDataLayer.push({ event: ev });')
        self.assertEqual(p["events"], [])
        self.assertEqual(len(p["risks"]), 2)

    def test_non_object_push_is_a_risk(self):
        p = plan_for("adobeDataLayer.push(function () {});")
        self.assertEqual(len(p["risks"]), 1)

    def test_end_to_end_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = os.path.join(tmp, "s"), os.path.join(tmp, "o")
            os.makedirs(src)
            with open(os.path.join(src, "c.js"), "w", encoding="utf-8") as fh:
                fh.write("window.adobeDataLayer = window.adobeDataLayer || [];\n" + PAGE_VIEW + "\n"
                         'document.onclick = function () {\n  window.adobeDataLayer.push({\n    event: "ctaClick",\n'
                         '    clickInfo: { ctaName: t.trim()\n      .toLowerCase() }\n  });\n};\n')
            r = run_migration(src, out, log=lambda m: None, renames={})
            self.assertEqual(r["patched"], 2)
            with open(os.path.join(out, "patched", "c.js"), encoding="utf-8") as fh:
                text = fh.read()
        self.assertIn('amplitude.track("Page Viewed", {', text)
        self.assertIn('amplitude.track("CTA Clicked", {', text)
        self.assertIn("cta_name: t.trim() .toLowerCase()", text)
        self.assertNotIn("adobeDataLayer.push", text)
        self.assertIn("window.adobeDataLayer = window.adobeDataLayer || [];", text)


if __name__ == "__main__":
    unittest.main()
