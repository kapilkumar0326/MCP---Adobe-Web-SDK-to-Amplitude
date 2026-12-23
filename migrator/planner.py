from .js_parse import flatten, literal_string
from .launch import data_element_expr, launch_rules
from .scanner import DL_COMMAND
from .xdm_map import map_path, suggest_datalayer_name, suggest_event_name, to_snake

DL_PREFIX = "adobeDataLayer:"     # plan key for data-layer events, so they never clash with XDM types

REVIEW_BELOW = 0.7   # names less certain than this go on the "needs review" list


def _needs_consent(config):
    """Adobe's defaultConsent is "in" when absent; anything else means wait for consent."""
    expr = flatten(config).get("defaultConsent")
    return expr is not None and literal_string(expr) != "in"


def _unreadable(call):
    if call.error:
        return call.error
    if call.raw_arg:
        return f"the argument is `{call.raw_arg}`, not an object literal"
    return "no arguments"


def call_event_key(call):
    """The plan key of the event a call sends (XDM eventType, or adobeDataLayer:<event>), else None."""
    if call.args is None:
        return None
    flat = flatten(call.args)
    if call.command == DL_COMMAND:
        name = literal_string(flat["event"]) if "event" in flat else None
        return DL_PREFIX + name if name else None
    raw = flat.get("xdm.eventType")
    return literal_string(raw) if raw else None


def _get_entry(events, key, suggestion):
    if key not in events:
        name, conf = suggestion
        events[key] = {"event_type": key, "amp_event": name, "confidence": conf,
                       "status": "needs_review" if conf < REVIEW_BELOW else "auto",
                       "sites": [], "props": {}}
    return events[key]


def _note_array(entry, key, site, array_noted, risks):
    if key not in array_noted and any("[]" in p["xdm_path"] for p in entry["props"].values()):
        array_noted.add(key)
        risks.append(f"{site}: '{key}' reads properties from a list (e.g. productListItems); "
                     "only the first item is captured. Carts with several items need "
                     "a hand-written loop or array properties.")


def _plan_datalayer(c, site, events, risks, array_noted, pushes):
    if c.args is None:
        risks.append(f"{site}: adobeDataLayer.push argument could not be read ({_unreadable(c)}); "
                     "migrate this call by hand.")
        return
    flat = flatten(c.args)
    if "event" not in flat:
        risks.append(f"{site}: adobeDataLayer.push without an 'event' key is a data-layer state update, "
                     "not an event; not migrated (consider Amplitude user/event properties).")
        return
    name = literal_string(flat["event"])
    if name is None:
        risks.append(f"{site}: data-layer event name is not a fixed string ({flat['event']}); "
                     "migrate this call by hand.")
        return
    key = DL_PREFIX + name
    entry = _get_entry(events, key, suggest_datalayer_name(name))
    entry["sites"].append(site)
    seen = pushes.setdefault(key, {})
    for path, expr in flat.items():
        if path == "event":
            continue
        seen.setdefault(path, expr)
        prop = to_snake(path.split(".")[-1].replace("[]", ""))
        if not prop:
            continue
        if prop in entry["props"]:
            if entry["props"][prop]["expr"] == expr:
                continue                              # same value under another group name
            prop = to_snake(path)                     # different value: keep the full path
            if prop in entry["props"]:
                continue
        entry["props"][prop] = {"xdm_path": path, "expr": expr}
    _note_array(entry, key, site, array_noted, risks)


def build_plan(calls, launch=None, require_consent=False):
    events = {}                      # adobe event type -> plan entry
    risks = []                       # things a human must handle
    array_noted = set()
    pushes = {}                      # data-layer event key -> {data layer path: expression at the push}
    plan = {"events": [], "risks": risks, "consent": bool(require_consent)}

    for c in calls:
        site = f"{c.file}:{c.line}"

        if c.command == "configure":
            if c.args is None:
                risks.append(f"{site}: configure options could not be read ({_unreadable(c)}); "
                             "check defaultConsent and set optOut by hand.")
            elif _needs_consent(c.args):
                plan["consent"] = True
        elif c.command == "setConsent":
            plan["consent"] = True
        elif c.command == DL_COMMAND:
            _plan_datalayer(c, site, events, risks, array_noted, pushes)
        elif c.command == "sendEvent":
            if c.args is None:
                risks.append(f"{site}: sendEvent arguments could not be read ({_unreadable(c)}); "
                             "migrate this call by hand.")
                continue
            flat = flatten(c.args)

            if "renderDecisions" in c.args or "decisionScopes" in c.args:
                risks.append(f"{site}: Adobe Target personalization has no Amplitude SDK equivalent "
                             "(consider Amplitude Experiment).")
                continue

            raw_type = flat.get("xdm.eventType")
            event_type = literal_string(raw_type) if raw_type else None
            if event_type is None:
                what = f"eventType is not a fixed string ({raw_type})" if raw_type else "no xdm.eventType found"
                risks.append(f"{site}: {what}; migrate this call by hand.")
                continue

            entry = _get_entry(events, event_type, suggest_event_name(event_type))
            entry["sites"].append(site)

            for path, expr in flat.items():
                if path.startswith("xdm.identityMap") and path.endswith("[].id"):
                    entry["user_id_expr"] = expr
                    continue
                amp_prop = map_path(path)
                if amp_prop and amp_prop not in entry["props"]:
                    entry["props"][amp_prop] = {"xdm_path": path, "expr": expr}

            _note_array(entry, event_type, site, array_noted, risks)

    if launch is not None:
        _apply_launch(plan, events, risks, launch, pushes, require_consent)
    plan["events"] = list(events.values())
    return plan


def _apply_launch(plan, events, risks, launch, pushes, require_consent):
    """Use the Launch rules as the source of truth for what Adobe really receives."""
    rules = launch_rules(launch)
    sent = {}                                   # event key -> first rule that sends it
    for r in rules:
        site = f'Launch rule "{r["rule"]}"'
        if r["kind"] == "personalization":
            risks.append(f"{site}: Adobe Target personalization ({r['detail']}) has no Amplitude SDK "
                         "equivalent (consider Amplitude Experiment).")
            continue
        if r["kind"] != "send_event":
            cond = f" (condition: {'; '.join(r['conditions'])})" if r["conditions"] else ""
            risks.append(f"{site}: not migrated, it sends no tracking event ({r['detail'] or 'no event type'})"
                         f"{cond}. Check whether Amplitude needs an equivalent setting.")
            continue
        key = DL_PREFIX + r["trigger"]
        if key in sent:
            when = "only when " + "; ".join(r["conditions"]) if r["conditions"] else "every time"
            risks.append(f"{site}: sends '{r['trigger']}' to Adobe a second time ({when}); "
                         "not replicated in Amplitude.")
            continue
        sent[key] = r
        entry = _get_entry(events, key, suggest_datalayer_name(r["trigger"]))
        entry["launch_rules"] = [r["rule"]]
        entry["conditions"] = r["conditions"]
        if r["conditions"]:
            risks.append(f"{site}: fires '{r['trigger']}' only when {'; '.join(r['conditions'])}. "
                         "Add the same check before the Amplitude call.")
        if r["type"] in ("web.webpagedetails.pageViews",) and r["trigger"] != "pageView":
            risks.append(f"{site}: '{r['trigger']}' is sent to Adobe as a page view "
                         f"({r['type']}). Amplitude gets '{entry['amp_event']}' instead; confirm this is intended.")
        push_flat = pushes.get(key, {})
        props = {}
        for p in r["props"]:
            if p["literal"] is not None:
                props[p["name"]] = {"xdm_path": p["path"], "expr": p["literal"]}
                continue
            expr, dl_path, note = data_element_expr(launch, p["de"])
            if expr is None:
                risks.append(f"{site}: property {p['name']} skipped: {note}.")
                continue
            if note:
                risks.append(f"{site}: {note}.")
            if dl_path and dl_path in push_flat:
                expr = push_flat[dl_path]               # the value is right there at the push
            props[p["name"]] = {"xdm_path": p["path"], "expr": expr}
        not_sent = sorted(set(entry["props"]) - set(props))
        if entry["sites"] and not_sent:
            entry["not_in_launch"] = not_sent           # in the code push, but never sent to Adobe
        entry["props"] = props
        if not entry["sites"]:
            risks.append(f"{site}: '{r['trigger']}' is not pushed by any scanned file. Put the "
                         f"'{entry['amp_event']}' block from amplitude_calls.js where that event happens.")
        else:
            _note_array(entry, key, site, set(), risks)

    for key, entry in events.items():
        if key.startswith(DL_PREFIX) and key not in sent:
            entry["launch_rules"] = []
            risks.append(f"{entry['sites'][0]}: '{key[len(DL_PREFIX):]}' is pushed in the code but no "
                         "Launch rule sends it to Adobe; kept from the code.")

    # dl(...) reads the data-layer state that every push builds, so the pushes must stay
    if any("dl(" in i["expr"] for e in events.values() for i in e["props"].values()):
        for e in events.values():
            e["keep_push"] = bool(e["sites"])

    settings = launch.get("settings") or {}
    if "defaultConsent" not in settings:
        msg = "Launch does not set defaultConsent, so Adobe collects without waiting for consent."
        risks.append(msg + (" Amplitude starts opted out (consent required)." if require_consent
                            else " Re-run with --require-consent if Amplitude must wait."))
    if not any(e.get("user_id_expr") for e in events.values()):
        risks.append("No user ID source found in the code or Launch rules (no identityMap). Amplitude "
                     "will use an anonymous device ID until you call amplitude.setUserId(<login id>).")
    plan["launch"] = {"rules": len(rules), "sending": len(sent)}


def apply_renames(plan, renames):
    """Human decisions: {adobe_event_type: "Amplitude Name"}. Approved names get patched."""
    by_type = {e["event_type"]: e for e in plan["events"]}
    unknown = sorted(set(renames) - set(by_type))
    if unknown:
        raise ValueError("unknown event type(s) in rename: " + ", ".join(unknown))
    for event_type, name in renames.items():
        entry = by_type[event_type]
        entry["amp_event"] = name.strip()
        entry["confidence"] = 1.0
        entry["status"] = "approved"
        entry["note"] = "name approved by a human"
