import os
import re

from .codegen import generate_init_call, generate_track
from .js_parse import flatten
from .planner import literal_string


def _indent_of(text, pos):
    """The leading spaces of the line that contains position pos."""
    line_start = text.rfind("\n", 0, pos) + 1
    return re.match(r"[ \t]*", text[line_start:]).group(0)


def _replacement(call, plan, events_by_type):
    """Return (new_code, None) if we can patch this call, else (None, reason)."""
    if call.end is None:
        return None, "could not find the end of the call"
    if call.command == "configure":
        return generate_init_call(plan), None
    if call.command != "sendEvent" or call.args is None:
        return None, f"alloy('{call.command}') is not migrated automatically"
    raw = flatten(call.args).get("xdm.eventType")
    event = events_by_type.get(literal_string(raw)) if raw else None
    if event is None:
        return None, "no planned Amplitude event (dynamic event type or personalization)"
    return generate_track(event).rstrip(";"), None   # the original ';' stays in place


def patch_all(calls, sources, plan, out_dir):
    events_by_type = {e["event_type"]: e for e in plan["events"]}
    edits = {}                       # file -> list of (start, end, new_text)
    patched, skipped = 0, []

    for c in calls:
        site = f"{c.file}:{c.line}"
        new, reason = _replacement(c, plan, events_by_type)
        if new is not None and re.match(r"\s*\.", sources[c.file][c.end:]):
            new, reason = None, "followed by .then(...); edit by hand"
        if new is None:
            skipped.append((site, reason))
            continue
        indent = _indent_of(sources[c.file], c.start)
        edits.setdefault(c.file, []).append((c.start, c.end, new.replace("\n", "\n" + indent)))
        patched += 1

    for file, items in edits.items():
        text = sources[file]
        for start, end, new in sorted(items, reverse=True):   # last edit first, so offsets stay valid
            text = text[:start] + new + text[end:]
        dest = os.path.join(out_dir, "patched", file)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(text)

    return {"patched": patched, "skipped": skipped}