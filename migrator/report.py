def build_report(plan, n_calls):
    events = plan["events"]
    review = [e for e in events if e["status"] == "needs_review"]

    lines = [
        "# Adobe Web SDK -> Amplitude Migration Report",
        "",
        "## Summary",
        "",
        f"- alloy() calls found: {n_calls}",
        f"- Amplitude events planned: {len(events)}",
        f"- Events needing human review: {len(review)}",
        f"- Risks needing manual work: {len(plan['risks'])}",
        "",
        "## Tracking plan",
        "",
        "| Adobe eventType | Amplitude event | Confidence | Status | Properties | Found at |",
        "|---|---|---|---|---|---|",
    ]
    for e in events:
        lines.append(
            f"| `{e['event_type']}` | {e['amp_event']} | {e['confidence']} | {e['status']} "
            f"| {', '.join(e['props']) or '-'} | {', '.join(e['sites'])} |"
        )

    lines += ["", "## Needs human review", ""]
    if review:
        lines += [f"- `{e['event_type']}` -> **{e['amp_event']}** (confidence {e['confidence']}): "
                  "check this name follows 'Object Action'. " + e.get("note", "") for e in review]
    else:
        lines.append("- None")

    lines += ["", "## Risks and manual work", ""]
    lines += [f"- {r}" for r in plan["risks"]] or ["- None"]

    lines += [
        "",
        "## Setup",
        "",
        "1. `npm install @amplitude/analytics-browser`",
        "2. Put your Amplitude API key into `amplitude_init.js` and load it once on every page.",
        "3. Replace each Adobe call with the matching block in `amplitude_calls.js`.",
        "4. Test with a non-production Amplitude project and compare event counts with Adobe.",
        "",
    ]
    if plan["consent"]:
        lines.insert(-1, "- Consent: this site uses Adobe consent. Wire your consent banner to "
                         "`amplitude.setOptOut(false)` when the user agrees.")
    return "\n".join(lines)