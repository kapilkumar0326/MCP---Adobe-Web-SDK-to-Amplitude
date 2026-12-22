from .js_parse import flatten
from .xdm_map import map_path, suggest_event_name

REVIEW_BELOW = 0.7   # names less certain than this go on the "needs review" list


def literal_string(expr):
    """'"abc"' -> 'abc' when expr is a plain quoted string, otherwise None."""
    expr = expr.strip()
    if len(expr) >= 2 and expr[0] in "\"'" and expr[0] == expr[-1] and expr[0] not in expr[1:-1]:
        return expr[1:-1]
    return None


def build_plan(calls):
    events = {}                      # adobe event type -> plan entry
    risks = []                       # things a human must handle
    plan = {"events": [], "risks": risks, "consent": False,
            "has_configure": False, "user_id_expr": None}

    for c in calls:
        site = f"{c.file}:{c.line}"

        if c.command == "configure":
            plan["has_configure"] = True
        elif c.command == "setConsent":
            plan["consent"] = True
        elif c.command == "sendEvent" and c.args is not None:
            flat = flatten(c.args)

            if "renderDecisions" in c.args or "decisionScopes" in c.args:
                risks.append(f"{site}: Adobe Target personalization has no Amplitude SDK equivalent "
                             "(consider Amplitude Experiment).")
                continue

            raw_type = flat.get("xdm.eventType")
            event_type = literal_string(raw_type) if raw_type else None
            if event_type is None:
                risks.append(f"{site}: eventType is not a fixed string ({raw_type}); "
                             "migrate this call by hand.")
                continue

            if event_type not in events:
                name, conf = suggest_event_name(event_type)
                events[event_type] = {
                    "event_type": event_type,
                    "amp_event": name,
                    "confidence": conf,
                    "status": "needs_review" if conf < REVIEW_BELOW else "auto",
                    "sites": [],
                    "props": {},
                }
            entry = events[event_type]
            entry["sites"].append(site)

            for path, expr in flat.items():
                if path.startswith("xdm.identityMap") and path.endswith("[].id"):
                    plan["user_id_expr"] = expr
                    entry["user_id_expr"] = expr
                    continue
                amp_prop = map_path(path)
                if amp_prop and amp_prop not in entry["props"]:
                    entry["props"][amp_prop] = {"xdm_path": path, "expr": expr}

    plan["events"] = list(events.values())
    return plan