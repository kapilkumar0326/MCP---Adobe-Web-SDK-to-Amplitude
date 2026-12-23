import json
import os
import re
import urllib.request

API_URL = "https://api.anthropic.com/v1/messages"


def is_enabled():
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def suggest_names(items):
    """items: [{"event_type", "heuristic_name", "properties"}]
    Returns {event_type: {"amp_event": ..., "reason": ...}}; {} if unavailable."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key or not items:
        return {}
    prompt = (
        "You are helping migrate Adobe Web SDK events to Amplitude.\n"
        "Amplitude event names use 'Object Action' in Title Case, past tense "
        "(for example 'Product Added', 'Newsletter Signed Up').\n"
        "For each Adobe XDM eventType below, propose the best Amplitude event name.\n"
        'Reply with ONLY JSON like {"<event_type>": {"amp_event": "...", "reason": "..."}}.\n\n'
        + json.dumps(items, indent=2)
    )
    body = json.dumps({
        "model": os.environ.get("AGENT_MODEL", "claude-sonnet-5-5"),
        "max_tokens": 1000,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "x-api-key": key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp)
        text = "".join(block.get("text", "") for block in data.get("content", []))
        match = re.search(r"\{.*\}", text, re.S)
        return json.loads(match.group(0)) if match else {}
    except Exception as exc:                      # never let the AI step break the migration
        print(f"  (LLM unavailable: {exc})")
        return {}


def refine_plan(plan):
    """Replace low-confidence names with AI suggestions. They stay 'needs_review'."""
    todo = [{"event_type": e["event_type"], "heuristic_name": e["amp_event"],
             "properties": list(e["props"])}
            for e in plan["events"] if e["status"] == "needs_review"]
    if not todo:
        print("  LLM: nothing to refine")
        return
    if not is_enabled():
        print("  LLM skipped: ANTHROPIC_API_KEY is not set")
        return
    print("  LLM: sending event types and property names (no source code) to the Anthropic API")
    suggestions = suggest_names(todo)
    changed = 0
    for e in plan["events"]:
        s = suggestions.get(e["event_type"])
        if s and s.get("amp_event"):
            e["amp_event"] = s["amp_event"]
            e["note"] = "LLM suggestion: " + s.get("reason", "")
            changed += 1
    print(f"  LLM refined {changed} name(s); they still need human review")