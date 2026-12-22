import argparse
import json
import os

from .codegen import write_outputs
from .planner import build_plan
from .report import build_report
from .scanner import scan_path
from .patcher import patch_all


def main(argv=None):
    parser = argparse.ArgumentParser(prog="migrator",
                                     description="Adobe Web SDK -> Amplitude migration agent")
    parser.add_argument("--src", required=True, help="folder with the website source code")
    parser.add_argument("--out", default="output", help="folder for the generated files")
    parser.add_argument("--use-llm", action="store_true",
                        help="ask Claude to suggest names for low-confidence events")
    args = parser.parse_args(argv)

    print(f"Scanning {args.src} ...")
    calls, sources = scan_path(args.src)
    print(f"  found {len(calls)} alloy() calls in {len(sources)} files")

    plan = build_plan(calls)
    if args.use_llm:
        from .llm import refine_plan
        refine_plan(plan)
    review = sum(1 for e in plan["events"] if e["status"] == "needs_review")
    print(f"  planned {len(plan['events'])} events, {review} need review, {len(plan['risks'])} risks")

    os.makedirs(args.out, exist_ok=True)
    write_outputs(plan, args.out)
    result = patch_all(calls, sources, plan, args.out)
    print(f"  patched {result['patched']} calls, skipped {len(result['skipped'])}")
    for site, reason in result["skipped"]:
        print(f"    skipped {site}: {reason}")
    with open(os.path.join(args.out, "tracking_plan.json"), "w", encoding="utf-8") as fh:
        json.dump(plan, fh, indent=2)
    with open(os.path.join(args.out, "migration_report.md"), "w", encoding="utf-8") as fh:
        fh.write(build_report(plan, len(calls)))
    print(f"Done. Open {os.path.join(args.out, 'migration_report.md')}")