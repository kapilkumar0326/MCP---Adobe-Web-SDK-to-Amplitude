"""Read an Adobe Launch (Tags) library file as text. Nothing in the file is ever executed."""
import re

from .js_parse import ParseError, literal_string, parse_value
from .xdm_map import map_path, to_snake

REF = re.compile(r"%([^%]+)%")
SKIP_LEAF = ("eventType",)


class LaunchError(Exception):
    """The file is not a Launch library, or could not be read."""


def _unq(value):
    if not isinstance(value, str):
        return None
    return literal_string(value) or value


def _module(item):
    path = _unq(item.get("modulePath")) if isinstance(item, dict) else None
    return (path or "").rsplit("/", 1)[-1]


def _section(text, base, pattern):
    m = re.compile(pattern).search(text, base)
    if not m:
        return None
    try:
        return parse_value(text, m.end())[0]
    except ParseError as exc:
        raise LaunchError(f"could not read the Launch file near offset {m.end()}: {exc}")


def parse_launch(text):
    """Return {"data_elements", "rules", "settings"} read from a Launch library's text."""
    base = text.find("_satellite.container=")
    if base < 0:
        raise LaunchError("not a Launch library file (no _satellite.container found)")
    elements = _section(text, base, r"[,{]dataElements:") or {}
    rules = _section(text, base, r",rules:(?=\[)") or []
    instances = _section(text, base, r"settings:(?=\{instances:\[)") or {}
    web_sdk = (instances.get("instances") or [{}])[0] if isinstance(instances, dict) else {}
    return {"data_elements": elements, "rules": rules, "settings": web_sdk}


def _data_element(launch, name):
    de = launch["data_elements"].get(name)
    if not isinstance(de, dict):
        return None
    module, s = _module(de), de.get("settings") or {}
    if module == "datalayerComputedState.js":
        return {"kind": "datalayer", "path": _unq(s.get("path"))}
    if module == "javascriptVariable.js":
        return {"kind": "js", "path": _unq(s.get("path"))}
    if module == "customCode.js":
        return {"kind": "custom", "source": s.get("source")}
    if module == "index.js" and isinstance(s.get("data"), dict):
        return {"kind": "xdm", "data": s["data"]}
    return {"kind": "other"}


def data_element_expr(launch, name, depth=0):
    """(js_expression, datalayer_path_or_None, note). expression None => cannot translate."""
    info = _data_element(launch, name)
    if info is None:
        return None, None, f"data element '{name}' not found"
    if info["kind"] == "datalayer" and info["path"]:
        return f'dl("{info["path"]}")', info["path"], None
    if info["kind"] == "js" and info["path"]:
        return "window." + re.sub(r"\.(\d+)(?=\.|$)", r"[\1]", info["path"]), None, None
    if info["kind"] == "custom" and info.get("source") and depth < 4:
        src = info["source"]
        for ref in set(re.findall(r'_satellite\.getVar\("([^"]+)"\)', src)):
            inner, _, note = data_element_expr(launch, ref, depth + 1)
            if inner is None:
                return None, None, note
            src = src.replace(f'_satellite.getVar("{ref}")', f"({inner})")
        src = src.replace("_satellite.logger.error", "console.error")
        if "_satellite" in src:
            return None, None, f"data element '{name}' uses Launch APIs that cannot be translated"
        return f"({src})()", None, f"data element '{name}' is custom code copied from Launch: review it"
    return None, None, f"data element '{name}' ({info['kind']}) cannot be translated automatically"


def _prop_for_de(launch, de_name):
    info = _data_element(launch, de_name) or {}
    leaf = (info.get("path") or de_name).split(".")[-1]
    return to_snake(leaf)


def _walk_xdm(node, path, out):
    if isinstance(node, dict):
        for key, value in node.items():
            _walk_xdm(value, f"{path}.{key}" if path else key, out)
    elif isinstance(node, list):
        for item in node:
            _walk_xdm(item, path + "[]", out)
    else:
        out.setdefault(path, node)


def xdm_props(launch, xdm_data):
    """The properties an XDM data element sends: [{"name", "de", "literal", "path"}]."""
    leaves = {}
    _walk_xdm(xdm_data, "", leaves)
    props = {}
    for path, raw in leaves.items():
        if path in SKIP_LEAF or path.startswith("sandbox") or (path.startswith("commerce.") and path.endswith(".value")):
            continue
        text = _unq(raw)
        ref = REF.fullmatch(text) if isinstance(text, str) else None
        if path.startswith("_experience"):                  # Adobe Analytics eVars/counters
            if ref and ".eVars." in path:
                name = _prop_for_de(launch, ref.group(1))
                props.setdefault(name, {"name": name, "de": ref.group(1), "literal": None, "path": path})
            continue
        name = map_path("xdm." + path)
        if not name:
            continue
        if ref:
            props.setdefault(name, {"name": name, "de": ref.group(1), "literal": None, "path": path})
        elif text and not REF.search(text) and literal_string(raw):
            props.setdefault(name, {"name": name, "de": None, "literal": raw, "path": path})
    return list(props.values())


def _condition_text(launch, cond):
    s = cond.get("settings") or {}
    if _module(cond) == "valueComparison.js":
        left, right = _unq(s.get("leftOperand")) or "", _unq(s.get("rightOperand")) or ""
        op = _unq((s.get("comparison") or {}).get("operator")) or "equals"
        m = REF.fullmatch(left)
        if m:
            left = _prop_for_de(launch, m.group(1))
        return f'{left} {op} "{right}"'
    if _module(cond) == "customCode.js":
        return "custom code: " + re.sub(r"\s+", " ", str(s.get("source", "")))[:200]
    return f"condition {_module(cond)}"


def launch_rules(launch):
    """One dict per rule: {"rule", "trigger", "type", "props", "conditions", "kind", "detail"}."""
    out = []
    for rule in launch["rules"]:
        if not isinstance(rule, dict):
            continue
        name = _unq(rule.get("name")) or "(unnamed)"
        events = rule.get("events") or []
        trigger = None
        trigger_module = ""
        for ev in events:
            trigger_module = _module(ev)
            s = ev.get("settings") or {}
            if trigger_module == "datalayerPushListener.js" and _unq(s.get("method")) == "specificEvent":
                trigger = _unq(s.get("eventKey"))
        conditions = [_condition_text(launch, c) for c in rule.get("conditions") or [] if isinstance(c, dict)]
        for action in rule.get("actions") or []:
            s = action.get("settings") or {}
            etype = _unq(s.get("type"))
            item = {"rule": name, "trigger": trigger, "trigger_module": trigger_module, "type": etype,
                    "conditions": conditions, "props": [], "kind": "other", "detail": ""}
            xdm_ref = REF.fullmatch(_unq(s.get("xdm")) or "") if isinstance(s.get("xdm"), str) else None
            if etype and etype.startswith("decisioning"):
                item["kind"], item["detail"] = "personalization", etype
            elif etype and trigger:
                item["kind"] = "send_event"
                info = _data_element(launch, xdm_ref.group(1)) if xdm_ref else None
                if info and info["kind"] == "xdm":
                    item["props"] = xdm_props(launch, info["data"])
            else:
                item["detail"] = f"{_module(action)} without an event type"
            out.append(item)
    return out
