def _found_at(e):
    rules = ", ".join(e.get("launch_rules") or [])
    return f"Launch rule: {rules} (not pushed in scanned code)" if rules else "-"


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
            f"| {', '.join(e['props']) or '-'} | {', '.join(e['sites']) or _found_at(e)} |"
        )

    if plan.get("launch"):
        extra = [(e["event_type"], e["not_in_launch"]) for e in events if e.get("not_in_launch")]
        lines += ["", "## Adobe Launch", "",
                  f"- Rules read: {plan['launch']['rules']}; rules that send a tracking event: "
                  f"{plan['launch']['sending']}",
                  "- Event names and properties follow what the Launch rules send to Adobe."]
        lines += [f"- `{t}`: the code also pushes {', '.join(props)}, but Launch never sends them to Adobe, "
                  "so they are not in the Amplitude event." for t, props in extra]
        lines += [f"- `{e['event_type']}`: the original data layer push is kept, because some values are read "
                  "from the data-layer state with `dl(...)` (load `amplitude_helpers.js`)."
                  for e in events if e.get("keep_push")]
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
                  "- Consent is required, so `amplitude_init.js` starts with `optOut: true`. "
                  "Wire your consent banner to `amplitude.setOptOut(false)` when the user agrees."]

    lines += [
        "",
        "## Setup",
        "",
        "1. `npm install @amplitude/analytics-browser`",
        "2. Replace `YOUR_AMPLITUDE_API_KEY` in `amplitude_init.js` with your key (never commit real keys) "
        "and load it once on every page.",
        "3. If `amplitude_helpers.js` exists, load it before any code that uses `dl(...)`.",
        "4. Replace each Adobe call with the matching block in `amplitude_calls.js`, "
        "or use the files in `patched/`.",
        "5. Make sure the Amplitude init runs before any patched code on every page "
        "(for data-layer-only sites there is no Adobe `configure` call to replace).",
        "6. Test with a non-production Amplitude project and compare event counts with Adobe. "
        "Remove the Adobe Launch / alloy scripts only after the numbers match.",
        "",
    ]
    return "\n".join(lines)
