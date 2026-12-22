from migrator.scanner import scan_path
from migrator.planner import build_plan
from migrator.codegen import write_outputs

calls, sources = scan_path("sample_site")
plan = build_plan(calls)
write_outputs(plan, "output")
print(open("output/amplitude_init.js").read())
print(open("output/amplitude_calls.js").read())