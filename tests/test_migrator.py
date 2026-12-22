import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)   # lets the tests import the migrator package

from migrator.codegen import generate_track
from migrator.js_parse import flatten, parse_object
from migrator.planner import build_plan
from migrator.scanner import find_calls
from migrator.xdm_map import map_path, suggest_event_name


class TestParser(unittest.TestCase):
    def test_nested_object(self):
        obj, _ = parse_object("{ a: { b: x }, c: [ { d: y } ] }", 0)
        self.assertEqual(flatten(obj), {"a.b": "x", "c[].d": "y"})

    def test_ternary_kept_whole(self):
        obj, _ = parse_object('{ v: ok ? "in" : "out" }', 0)
        self.assertEqual(obj["v"], 'ok ? "in" : "out"')

    def test_comma_inside_call_does_not_split(self):
        obj, _ = parse_object("{ v: f(a, b), w: 1 }", 0)
        self.assertEqual(obj["v"], "f(a, b)")
        self.assertEqual(obj["w"], "1")


class TestMapping(unittest.TestCase):
    def test_known_event(self):
        self.assertEqual(suggest_event_name("commerce.purchases"), ("Order Completed", 0.95))

    def test_custom_event_becomes_past_tense(self):
        self.assertEqual(suggest_event_name("custom.newsletterSignup")[0], "Newsletter Signed Up")

    def test_property_paths(self):
        self.assertEqual(map_path("data.signupSource"), "signup_source")
        self.assertIsNone(map_path("xdm.eventType"))


class TestScanner(unittest.TestCase):
    def test_finds_call_and_line(self):
        src = '\n alloy("sendEvent", { xdm: { eventType: "x.y" } });'
        calls = find_calls(src, "a.js")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].command, "sendEvent")
        self.assertEqual(calls[0].line, 2)


class TestPlanner(unittest.TestCase):
    def plan_for(self, src):
        return build_plan(find_calls(src, "a.js"))

    def test_dynamic_event_type_is_flagged(self):
        plan = self.plan_for('alloy("sendEvent", { xdm: { eventType: name } });')
        self.assertEqual(plan["events"], [])
        self.assertEqual(len(plan["risks"]), 1)

    def test_low_confidence_needs_review(self):
        plan = self.plan_for('alloy("sendEvent", { xdm: { eventType: "promo.interaction" } });')
        self.assertEqual(plan["events"][0]["status"], "needs_review")

    def test_same_event_twice_is_one_entry_with_two_sites(self):
        src = ('alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } });\n'
               'alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } });')
        plan = self.plan_for(src)
        self.assertEqual(len(plan["events"]), 1)
        self.assertEqual(len(plan["events"][0]["sites"]), 2)


class TestCodegen(unittest.TestCase):
    def test_track_call(self):
        event = {"amp_event": "Product Added", "props": {"product_id": {"expr": "p.sku"}}}
        self.assertEqual(generate_track(event),
                         'amplitude.track("Product Added", {\n  product_id: p.sku\n});')


if __name__ == "__main__":
    unittest.main()