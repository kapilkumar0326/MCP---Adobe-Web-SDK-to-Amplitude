from .js_parse import flatten
from .scanner import DL_COMMAND
from .xdm_map import map_path, suggest_datalayer_name, suggest_event_name, to_snake

DL_PREFIX = "adobeDataLayer:"     # plan key for data-layer events, so they never clash with XDM types

REVIEW_BELOW = 0.7   # names less certain than this go on the "needs review" list


def literal_string(expr):
    """'"abc"' -> 'abc' when expr is a plain quoted string, otherwise None."""
    expr = expr.strip()
    if len(expr) >= 2 and expr[0] in "\"'" and expr[0] == expr[-1] and expr[0] not in expr[1:-1]:
        return expr[1:-1]
    return None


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


def _plan_datalayer(c, site, events, risks, array_noted):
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
    for path, expr in flat.items():
        if path == "event":
            continue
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


def build_plan(calls):
    events = {}                      # adobe event type -> plan entry
    risks = []                       # things a human must handle
    array_noted = set()
    plan = {"events": [], "risks": risks, "consent": False,
            "has_configure": False, "user_id_expr": None}

    for c in calls:
        site = f"{c.file}:{c.line}"

        if c.command == "configure":
            plan["has_configure"] = True
            if c.args is None:
                risks.append(f"{site}: configure options could not be read ({_unreadable(c)}); "
                             "check defaultConsent and set optOut by hand.")
            elif _needs_consent(c.args):
                plan["consent"] = True
        elif c.command == "setConsent":
            plan["consent"] = True
        elif c.command == DL_COMMAND:
            _plan_datalayer(c, site, events, risks, array_noted)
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
                    plan["user_id_expr"] = expr
                    entry["user_id_expr"] = expr
                    continue
                amp_prop = map_path(path)
                if amp_prop and amp_prop not in entry["props"]:
                    entry["props"][amp_prop] = {"xdm_path": path, "expr": expr}

            _note_array(entry, event_type, site, array_noted, risks)

    plan["events"] = list(events.values())
    return plan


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
