"""Minimal MCP server (stdio, standard library only) for the Adobe -> Amplitude migrator.

Tools:
  scan_site     read-only: scan a folder and return the tracking plan summary
  migrate_site  write the migration outputs (never touches the source folder)
Protocol messages are one JSON object per line on stdin/stdout; logs go to stderr.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from migrator.cli import MigrationError, run_migration  # noqa: E402

SERVER_INFO = {"name": "adobe-to-amplitude", "version": "0.1.0"}

_SRC = {"type": "string", "description": "Folder containing the website source code"}
_RENAMES = {"type": "object", "additionalProperties": {"type": "string"},
            "description": 'Approved names, e.g. {"promo.interaction": "Promo Clicked"}'}

_LAUNCH = {"type": "string", "description": "Optional path to the Adobe Launch library file (launch-*.js)"}
_CONSENT = {"type": "boolean", "description": "Start Amplitude opted out until the user agrees"}

TOOLS = [
    {"name": "scan_site",
     "description": "Scan a folder for Adobe Web SDK alloy() calls and return the proposed Amplitude "
                    "tracking plan, events needing review, and risks. Writes nothing.",
     "inputSchema": {"type": "object", "properties": {"src": _SRC, "renames": _RENAMES, "launch": _LAUNCH,
                                                    "require_consent": _CONSENT},
                     "required": ["src"]}},
    {"name": "migrate_site",
     "description": "Run the migration and write the report, plan, generated code and patched copies "
                    "into `out` (must be outside `src`). Events needing review are not patched until "
                    "approved through `renames`.",
     "inputSchema": {"type": "object",
                     "properties": {"src": _SRC, "out": {"type": "string", "description": "Output folder"},
                                    "renames": _RENAMES, "launch": _LAUNCH, "require_consent": _CONSENT},
                     "required": ["src", "out"]}},
]


def _summary(result):
    plan = result["plan"]
    return {
        "alloy_calls": result["n_calls"],
        "files_with_alloy": result["n_files"],
        "events": [{"adobe_event_type": e["event_type"], "amplitude_event": e["amp_event"],
                    "status": e["status"], "confidence": e["confidence"],
                    "properties": list(e["props"]), "found_at": e["sites"]} for e in plan["events"]],
        "needs_review": [e["event_type"] for e in plan["events"] if e["status"] == "needs_review"],
        "risks": plan["risks"],
        "consent_required": plan["consent"],
        "patched_calls": result["patched"],
        "not_patched": [{"at": s, "reason": r} for s, r in result["skipped"]],
        "report": result["report_path"],
    }


def call_tool(name, args):
    log = lambda msg: print(msg, file=sys.stderr)       # noqa: E731  (stdout is the protocol)
    renames = args.get("renames") or {}
    extra = {"launch_path": args.get("launch"), "require_consent": bool(args.get("require_consent"))}
    if name == "scan_site":
        result = run_migration(args["src"], None, renames=renames, write=False, log=log, **extra)
    elif name == "migrate_site":
        result = run_migration(args["src"], args["out"], renames=renames, log=log, **extra)
    else:
        raise MigrationError(f"unknown tool: {name}")
    return json.dumps(_summary(result), indent=2)


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:                                      # notification: no reply
        return None
    if method == "initialize":
        version = (msg.get("params") or {}).get("protocolVersion", "2024-11-05")
        return {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        params = msg.get("params") or {}
        try:
            text, is_error = call_tool(params.get("name"), params.get("arguments") or {}), False
        except (MigrationError, KeyError) as exc:
            text, is_error = f"error: {exc}", True
        return {"content": [{"type": "text", "text": text}], "isError": is_error}
    raise LookupError(method)


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:                                # JSON-RPC parse error
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                         "error": {"code": -32700, "message": "parse error"}}) + "\n")
            sys.stdout.flush()
            continue
        try:
            result = handle(msg)
            reply = None if result is None else {"jsonrpc": "2.0", "id": msg["id"], "result": result}
        except LookupError:
            reply = {"jsonrpc": "2.0", "id": msg.get("id"),
                     "error": {"code": -32601, "message": f"method not found: {msg.get('method')}"}}
        except Exception as exc:                          # keep the server alive
            reply = {"jsonrpc": "2.0", "id": msg.get("id"),
                     "error": {"code": -32603, "message": f"internal error: {exc}"}}
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
