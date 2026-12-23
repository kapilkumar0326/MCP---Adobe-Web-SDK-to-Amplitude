def build_report(plan, n_calls, skipped=None):
    skipped = skipped or []
    events = plan["events"]
    review = [e for e in events if e["status"] == "needs_review"]

    lines = [
        "# Adobe Web SDK -> Amplitude Migration Report",
        "",
        "## Summary",
        "",
        f"- Adobe calls found (alloy or adobeDataLayer): {n_calls}",
        f"- Amplitude events planned: {len(events)}",
        f"- Events needing human review: {len(review)}",
        f"- Risks needing manual work: {len(plan['risks'])}",
        f"- Calls NOT patched automatically: {len(skipped)}",
        "",
        "## Tracking plan",
        "",
        "| Adobe event | Amplitude event | Confidence | Status | Properties | Found at |",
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
                  "not patched into your code yet. Check this follows 'Object Action' past tense, then "
                  f"re-run with `--rename {e['event_type']}=\"<name>\"`. " + e.get("note", "")
                  for e in review]
    else:
        lines.append("- None")

    lines += ["", "## Risks and manual work", ""]
    lines += [f"- {r}" for r in plan["risks"]] or ["- None"]

    lines += ["", "## Calls not patched automatically", ""]
    lines += [f"- {site}: {reason}" for site, reason in skipped] or ["- None"]

    if plan["consent"]:
        lines += ["", "## Consent", "",
                  "- This site uses Adobe consent, so `amplitude_init.js` starts with `optOut: true`. "
                  "Wire your consent banner to `amplitude.setOptOut(false)` when the user agrees."]

    lines += [
        "",
        "## Setup",
        "",
        "1. `npm install @amplitude/analytics-browser`",
        "2. Replace `YOUR_AMPLITUDE_API_KEY` in `amplitude_init.js` with your key (never commit real keys) "
        "and load it once on every page.",
        "3. Replace each Adobe call with the matching block in `amplitude_calls.js`, "
        "or use the files in `patched/`.",
        "4. Make sure the Amplitude init runs before any patched code on every page "
        "(for data-layer-only sites there is no Adobe `configure` call to replace).",
        "5. Test with a non-production Amplitude project and compare event counts with Adobe. "
        "Remove the Adobe Launch / alloy scripts only after the numbers match.",
        "",
    ]
    return "\n".join(lines)
