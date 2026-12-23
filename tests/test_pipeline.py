import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from migrator.cli import MigrationError, parse_renames, run_migration
from migrator.codegen import generate_init, generate_init_call
from migrator.planner import apply_renames, build_plan
from migrator.report import build_report
from migrator.scanner import find_calls
from migrator.xdm_map import suggest_event_name


def plan_for(src):
    return build_plan(find_calls(src, "a.js"))


class TestSecurityAndInit(unittest.TestCase):
    def test_no_hardcoded_key_in_source(self):
        import re
        for dirpath, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in {".git", "__pycache__", "output"}]
            for name in files:
                if name.endswith((".py", ".js", ".html", ".md", ".json")):
                    with open(os.path.join(dirpath, name), encoding="utf-8") as fh:
                        self.assertIsNone(re.search(r"\b[0-9a-f]{32}\b", fh.read()), name)

    def test_init_uses_placeholder_and_ignores_env(self):
        os.environ["AMPLITUDE_API_KEY"] = "fake-env-key-for-test"
        try:
            out = generate_init({"consent": False})
        finally:
            del os.environ["AMPLITUDE_API_KEY"]
        self.assertIn("YOUR_AMPLITUDE_API_KEY", out)
        self.assertNotIn("fake-env-key-for-test", out)

    def test_init_call_has_no_trailing_semicolon(self):
        self.assertFalse(generate_init_call({"consent": False}).endswith(";"))


class TestConsent(unittest.TestCase):
    def test_default_consent_pending(self):
        p = plan_for('alloy("configure", { defaultConsent: "pending" });')
        self.assertTrue(p["consent"])
        self.assertIn("optOut: true", generate_init_call(p))

    def test_default_consent_in_or_absent(self):
        self.assertFalse(plan_for('alloy("configure", { defaultConsent: "in" });')["consent"])
        self.assertFalse(plan_for('alloy("configure", { orgId: "x" });')["consent"])

    def test_set_consent(self):
        self.assertTrue(plan_for('alloy("setConsent", { consent: [] });')["consent"])


class TestScannerEdges(unittest.TestCase):
    def test_space_before_paren(self):
        self.assertEqual(len(find_calls('alloy ("sendEvent", {});', "a.js")), 1)

    def test_truncated_file_does_not_crash(self):
        c = find_calls('alloy("sendEvent",', "a.js")
        self.assertIsNone(c[0].end)
        self.assertTrue(c[0].error)

    def test_commented_call_ignored(self):
        self.assertEqual(find_calls('// alloy("sendEvent", {});\n', "a.js"), [])

    def test_spread_is_reported_with_reason(self):
        p = plan_for('alloy("sendEvent", {...base, xdm: {eventType: "a.b"}});')
        self.assertEqual(p["events"], [])
        self.assertIn("unsupported key", p["risks"][0])

    def test_variable_payload_is_a_risk(self):
        p = plan_for('alloy("sendEvent", payload);')
        self.assertEqual(len(p["risks"]), 1)
        self.assertIn("payload", p["risks"][0])


class TestNaming(unittest.TestCase):
    def test_words_ending_in_ed_that_are_not_past_tense(self):
        self.assertEqual(suggest_event_name("custom.newsFeed")[1], 0.4)

    def test_array_property_risk(self):
        p = plan_for('alloy("sendEvent", { xdm: { eventType: "commerce.productListAdds", '
                     'productListItems: [{ SKU: a }, { SKU: b }] } });')
        self.assertEqual(p["events"][0]["props"]["product_id"]["expr"], "a")
        self.assertTrue(any("only the first item" in r for r in p["risks"]))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "site")
        self.out = os.path.join(self.tmp.name, "out")
        self.logs = []

    def tearDown(self):
        self.tmp.cleanup()

    def run_it(self, files, **kw):
        for name, text in files.items():
            write(os.path.join(self.src, name), text)
        return run_migration(self.src, self.out, log=self.logs.append, **kw)

    def patched(self, name):
        with open(os.path.join(self.out, "patched", name), encoding="utf-8", newline="") as fh:
            return fh.read()

    def test_needs_review_not_patched_until_renamed(self):
        js = 'function f(id) {\n  alloy("sendEvent", { xdm: { eventType: "promo.interaction" } });\n}\n'
        r = self.run_it({"a.js": js})
        self.assertEqual(r["patched"], 0)
        self.assertIn("needs human approval", r["skipped"][0][1])
        r = self.run_it({}, renames={"promo.interaction": "Promo Clicked"})
        self.assertEqual(r["patched"], 1)
        self.assertIn('amplitude.track("Promo Clicked")', self.patched("a.js"))

    def test_configure_patch_has_single_semicolon_and_loader_note(self):
        self.run_it({"a.html": '<script>\nalloy("configure", { defaultConsent: "pending" });\n</script>'})
        out = self.patched("a.html")
        self.assertIn("});\n", out)
        self.assertNotIn(";;", out)
        self.assertIn("load the Amplitude SDK", out)
        self.assertIn("optOut: true", out)

    def test_non_statement_calls_are_skipped_not_broken(self):
        js = ('const a = () => alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } });\n'
              'function b() { return alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } }); }\n'
              'if (x) alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } });\n'
              'alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } }).then(f);\n')
        r = self.run_it({"a.js": js})
        self.assertEqual(r["patched"], 0)
        self.assertEqual(len(r["skipped"]), 4)

    def test_statement_after_comment_is_patched(self):
        js = ('function f() {\n  // track it\n'
              '  alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } });\n}\n')
        self.assertEqual(self.run_it({"a.js": js})["patched"], 1)

    def test_crlf_preserved(self):
        js = 'function f() {\r\n  alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } });\r\n}\r\n'
        self.run_it({"a.js": js})
        out = self.patched("a.js")
        self.assertNotIn("\r\r", out)
        self.assertEqual(out.count("\n"), out.count("\r\n"))

    def test_report_lists_skipped_and_risks(self):
        r = self.run_it({"a.js": 'alloy("sendEvent", payload);\nalloy("getIdentity");\n'})
        with open(r["report_path"], encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("## Calls not patched automatically", text)
        self.assertIn("getIdentity", text)
        self.assertIn("payload", text)

    def test_source_files_never_modified(self):
        js = 'alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } });\n'
        self.run_it({"a.js": js})
        with open(os.path.join(self.src, "a.js"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), js)

    def test_bad_folders(self):
        with self.assertRaises(MigrationError):
            run_migration(os.path.join(self.tmp.name, "nope"), self.out, log=print)
        write(os.path.join(self.src, "a.js"), "x")
        with self.assertRaises(MigrationError):
            run_migration(self.src, os.path.join(self.src, "out"), log=print)

    def test_unknown_rename(self):
        with self.assertRaises(MigrationError):
            self.run_it({"a.js": 'alloy("sendEvent", { xdm: { eventType: "commerce.purchases" } });'},
                        renames={"nope": "X Y"})

    def test_parse_renames(self):
        self.assertEqual(parse_renames(['a.b=Promo Clicked']), {"a.b": "Promo Clicked"})
        with self.assertRaises(MigrationError):
            parse_renames(["broken"])


class TestMcpServer(unittest.TestCase):
    def rpc(self, *messages):
        data = "".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in messages)
        proc = subprocess.run([sys.executable, os.path.join(ROOT, "mcp_server.py")], input=data,
                              capture_output=True, text=True, timeout=30)
        return [json.loads(line) for line in proc.stdout.splitlines()]

    def test_initialize_list_and_scan(self):
        site = os.path.join(ROOT, "sample_site")
        replies = self.rpc(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "scan_site", "arguments": {"src": site}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "migrate_site", "arguments": {"src": site, "out": site + "/out"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "nope"},
            "{not json")
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4, 5, None])
        self.assertEqual(replies[5]["error"]["code"], -32700)
        self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]}, {"scan_site", "migrate_site"})
        summary = json.loads(replies[2]["result"]["content"][0]["text"])
        self.assertEqual(summary["alloy_calls"], 9)
        self.assertTrue(replies[3]["result"]["isError"])           # output inside source is refused
        self.assertEqual(replies[4]["error"]["code"], -32601)
        self.assertFalse(os.path.exists(site + "/out"))


if __name__ == "__main__":
    unittest.main()
