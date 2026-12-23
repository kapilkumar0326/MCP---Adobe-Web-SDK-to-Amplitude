import json
import os
import re

# The real key is never written by this tool. Put it in your own config at deploy time.
PLACEHOLDER_KEY = "YOUR_AMPLITUDE_API_KEY"


def generate_init_call(plan):
    """Just the amplitude.init(...) statement (no import line, no trailing ';')."""
    options = [
        "  // Page views are tracked explicitly below (migrated from Adobe),",
        "  // so automatic page-view tracking is off to avoid double counting.",
        "  defaultTracking: { pageViews: false, sessions: true }",
    ]
    if plan["consent"]:
        options.insert(0, "  optOut: true,   // Adobe used consent; start opted out until the user agrees")
    lines = ['amplitude.init("%s", undefined, {' % PLACEHOLDER_KEY, *options, "})"]
    return "\n".join(lines)


def generate_init(plan):
    """The full setup file: import + init."""
    return ('import * as amplitude from "@amplitude/analytics-browser";\n\n'
            "// Replace the placeholder with your Amplitude API key (do not commit real keys).\n"
            + generate_init_call(plan) + ";\n")


def _one_line(expr):
    """Collapse line breaks inside an expression (skipped for template literals)."""
    return expr if "`" in expr else re.sub(r"\s*\n\s*", " ", expr)


def generate_track(event):
    """The amplitude.track(...) code for one planned event."""
    code = ""
    if event.get("user_id_expr"):
        code += f"amplitude.setUserId({_one_line(event['user_id_expr'])});\n"
    name = json.dumps(event["amp_event"])
    if event["props"]:
        props = ",\n".join(f"  {p}: {_one_line(info['expr'])}" for p, info in event["props"].items())
        code += f"amplitude.track({name}, {{\n{props}\n}});"
    else:
        code += f"amplitude.track({name});"
    return code


def write_outputs(plan, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "amplitude_init.js"), "w", encoding="utf-8") as fh:
        fh.write(generate_init(plan))

    chunks = []
    for e in plan["events"]:
        header = f'// Replaces Adobe eventType "{e["event_type"]}" at: {", ".join(e["sites"])}'
        if e["status"] == "needs_review":
            header += "\n// REVIEW: low-confidence event name - not patched into your code until approved"
        chunks.append(header + "\n" + generate_track(e))
    with open(os.path.join(out_dir, "amplitude_calls.js"), "w", encoding="utf-8") as fh:
        fh.write("\n\n".join(chunks) + "\n")
