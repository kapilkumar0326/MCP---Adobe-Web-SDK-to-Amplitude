import argparse
import json
import os

from .codegen import write_outputs
from .launch import LaunchError, parse_launch
from .patcher import patch_all
from .planner import apply_renames, build_plan
from .report import build_report
from .scanner import scan_path


class MigrationError(Exception):
    """A problem the user can fix (bad folder, unknown event type, ...)."""


def _inside(child, parent):
    child, parent = os.path.normcase(os.path.abspath(child)), os.path.normcase(os.path.abspath(parent))
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:                       # different drives
        return False


def check_folders(src, out):
    if not os.path.isdir(src):
        raise MigrationError(f"source folder not found: {src}")
    if out and _inside(out, src):
        raise MigrationError("the output folder must be outside the source folder "
                             "(source files are never modified)")


def run_migration(src, out, use_llm=False, renames=None, write=True, log=print,
                  launch_path=None, require_consent=False):
    """Scan, plan, (optionally) write outputs. Returns a dict with everything produced."""
    check_folders(src, out)
    log(f"Scanning {src} ...")
    calls, sources = scan_path(src)
    log(f"  found {len(calls)} Adobe calls (alloy or adobeDataLayer) in {len(sources)} files")

    launch = None
    if launch_path:
        try:
            with open(launch_path, encoding="utf-8", errors="replace") as fh:
                launch = parse_launch(fh.read())
        except (OSError, LaunchError) as exc:
            raise MigrationError(f"Launch file: {exc}")
        log(f"  read Launch library: {len(launch['rules'])} rules, {len(launch['data_elements'])} data elements")
    plan = build_plan(calls, launch=launch, require_consent=require_consent)
    if use_llm:
        from .llm import refine_plan
        refine_plan(plan)
    if renames:
        try:
            apply_renames(plan, renames)
        except ValueError as exc:
            raise MigrationError(str(exc))
    review = sum(1 for e in plan["events"] if e["status"] == "needs_review")
    log(f"  planned {len(plan['events'])} events, {review} need review, {len(plan['risks'])} risks")

    result = {"plan": plan, "n_calls": len(calls), "n_files": len(sources),
              "patched": 0, "skipped": [], "report_path": None}
    if not write:
        return result

    os.makedirs(out, exist_ok=True)
    write_outputs(plan, out)
    patch = patch_all(calls, sources, plan, out)
    result.update(patched=patch["patched"], skipped=patch["skipped"])
    log(f"  patched {patch['patched']} calls, skipped {len(patch['skipped'])}")
    for site, reason in patch["skipped"]:
        log(f"    skipped {site}: {reason}")
    with open(os.path.join(out, "tracking_plan.json"), "w", encoding="utf-8") as fh:
        json.dump(plan, fh, indent=2)
    result["report_path"] = os.path.join(out, "migration_report.md")
    with open(result["report_path"], "w", encoding="utf-8") as fh:
        fh.write(build_report(plan, len(calls), patch["skipped"]))
    log(f"Done. Open {result['report_path']}")
    return result


def parse_renames(items):
    renames = {}
    for item in items or []:
        event_type, sep, name = item.partition("=")
        if not sep or not event_type.strip() or not name.strip():
            raise MigrationError(f'--rename must look like TYPE="Object Action", got: {item}')
        renames[event_type.strip()] = name.strip()
    return renames


def main(argv=None):
    parser = argparse.ArgumentParser(prog="migrator",
                                     description="Adobe Web SDK -> Amplitude migration agent")
    parser.add_argument("--src", required=True, help="folder with the website source code")
    parser.add_argument("--out", default="output", help="folder for the generated files")
    parser.add_argument("--use-llm", action="store_true",
                        help="ask Claude to suggest names for low-confidence events")
    parser.add_argument("--launch", metavar="FILE",
                        help="Adobe Launch library file (launch-*.js); its rules decide the events")
    parser.add_argument("--require-consent", action="store_true",
                        help="start Amplitude opted out until the user agrees")
    parser.add_argument("--rename", action="append", metavar='TYPE="Object Action"',
                        help="approve a name for an Adobe eventType (repeatable)")
    args = parser.parse_args(argv)
    try:
        run_migration(args.src, args.out, use_llm=args.use_llm, renames=parse_renames(args.rename),
                      launch_path=args.launch, require_consent=args.require_consent)
    except MigrationError as exc:
        raise SystemExit(f"error: {exc}")
