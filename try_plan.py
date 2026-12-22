import json
from migrator.scanner import scan_path
from migrator.planner import build_plan

calls, sources = scan_path("sample_site")
plan = build_plan(calls)
print(json.dumps(plan, indent=2))