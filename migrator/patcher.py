import os
import re

from .codegen import generate_init_call, generate_track
from .planner import call_event_key
from .scanner import DL_COMMAND

LOOKBEHIND = 4000     # characters of code before a call that we inspect
LOADER_NOTE = ("// TODO: load the Amplitude SDK before this line "
               "(npm import, or a <script> tag) - see amplitude_init.js\n")


def _indent_of(text, pos):
    """The leading spaces of the line that contains position pos."""
    line_start = text.rfind("\n", 0, pos) + 1
    return re.match(r"[ \t]*", text[line_start:]).group(0)


def _prev_significant(text, pos):
    """Text before pos with trailing whitespace and whole-line comments removed."""
    s = text[max(0, pos - LOOKBEHIND):pos]       # a window, not the whole file
    while True:
        s = s.rstrip()
        if s.endswith("*/"):
            k = s.rfind("/*")
            if k == -1:
                return s
            s = s[:k]
            continue
        last_nl = s.rfind("\n")
        if s[last_nl + 1:].lstrip().startswith("//"):
            s = s[:last_nl + 1] if last_nl != -1 else ""
            continue
        return s


def _standalone_problem(text, start, end):
    """Why the call cannot be swapped for statements, or None if it is a plain statement."""
    before = _prev_significant(text, start)
    if before:
        last = before[-1]
        ok = last in ";{}" or (last == ">" and not before.endswith("=>"))
        if not ok:
            return ("not a standalone statement (for example `if (x) alloy(...)`, `return`, `await`, "
                    "`=>`); edit by hand")
    after = text[end:end + 200].lstrip(" \t")
    if after.startswith("."):
        return "followed by .then(...)/.catch(...); edit by hand"
    if after and after[0] not in ";\r\n}<":
        return "used inside a larger expression; edit by hand"
    return None


def _label(call):
    return "adobeDataLayer.push" if call.command == DL_COMMAND else f"alloy('{call.command}')"


def _replacement(call, plan, events_by_type, source):
    """Return (new_code, None) if we can patch this call, else (None, reason)."""
    if call.end is None:
        return None, call.error or "could not find the end of the call"
    if call.command == "configure":
        return LOADER_NOTE + generate_init_call(plan), None
    if call.command == "setConsent":
        return None, ("alloy('setConsent') is not migrated automatically: call "
                      "amplitude.setOptOut(false) when the user agrees")
    if call.command not in ("sendEvent", DL_COMMAND) or call.args is None:
        return None, f"{_label(call)} is not migrated automatically"
    key = call_event_key(call)
    event = events_by_type.get(key) if key else None
    if event is None:
        return None, "no planned Amplitude event (dynamic event type, personalization or state update)"
    if event["status"] == "needs_review":
        return None, (f'event name "{event["amp_event"]}" needs human approval; re-run with '
                      f'--rename {event["event_type"]}="Object Action"')
    code = generate_track(event).rstrip(";")           # the original ';' stays in place
    if event.get("keep_push") and call.command == DL_COMMAND:
        return source[call.start:call.end] + ";\n" + code, None    # keep the data layer alive too
    return code, None


def patch_all(calls, sources, plan, out_dir):
    events_by_type = {e["event_type"]: e for e in plan["events"]}
    edits = {}                       # file -> list of (start, end, new_text)
    patched, skipped = 0, []

    for c in calls:
        site = f"{c.file}:{c.line}"
        text = sources[c.file]
        new, reason = _replacement(c, plan, events_by_type, text)
        if new is not None:
            problem = _standalone_problem(text, c.start, c.end)
            if problem:
                new, reason = None, problem
        if new is None:
            skipped.append((site, reason))
            continue
        nl = "\r\n" if "\r\n" in text else "\n"
        indent = _indent_of(text, c.start)
        edits.setdefault(c.file, []).append((c.start, c.end, new.replace("\n", nl + indent)))
        patched += 1

    for file, items in edits.items():
        text = sources[file]
        for start, end, new in sorted(items, reverse=True):   # last edit first, so offsets stay valid
            text = text[:start] + new + text[end:]
        dest = os.path.join(out_dir, "patched", file)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
            fh.write(text)

    return {"patched": patched, "skipped": skipped}
