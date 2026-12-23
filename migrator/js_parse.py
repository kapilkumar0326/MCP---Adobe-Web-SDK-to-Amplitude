import re


class ParseError(Exception):
    pass


_IDENT = re.compile(r"[A-Za-z_$][\w$]*")


def skip_ws(s, i):
    n = len(s)
    while i < n:
        if s[i].isspace():
            i += 1
        elif s.startswith("//", i):
            j = s.find("\n", i)
            i = n if j == -1 else j + 1
        elif s.startswith("/*", i):
            j = s.find("*/", i)
            i = n if j == -1 else j + 2
        else:
            break
    return i


def read_string(s, i):
    q, j = s[i], i + 1
    while j < len(s):
        if s[j] == "\\":
            j += 2
            continue
        if s[j] == q:
            return j + 1
        j += 1
    raise ParseError("unterminated string starting at offset %d" % i)


def read_expr(s, i):
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c in "\"'`":
            j = read_string(s, j)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif c == "," and depth == 0:
            break
        j += 1
    return s[i:j].strip(), j


def parse_value(s, i):
    i = skip_ws(s, i)
    if i >= len(s):
        raise ParseError("unexpected end of input")
    if s[i] == "{":
        return parse_object(s, i)
    if s[i] == "[":
        return parse_array(s, i)
    return read_expr(s, i)


def parse_object(s, i):
    i += 1
    out = {}
    while True:
        i = skip_ws(s, i)
        if i >= len(s):
            raise ParseError("unterminated object")
        if s[i] == "}":
            return out, i + 1
        if s[i] in "\"'":
            j = read_string(s, i)
            key, i = s[i + 1:j - 1], j
        else:
            m = _IDENT.match(s, i)
            if not m:
                raise ParseError("unsupported key at offset %d" % i)
            key, i = m.group(0), m.end()
        i = skip_ws(s, i)
        if i < len(s) and s[i] == ":":
            out[key], i = parse_value(s, i + 1)
        else:
            out[key] = key
        i = skip_ws(s, i)
        if i < len(s) and s[i] == ",":
            i += 1


def parse_array(s, i):
    i += 1
    out = []
    while True:
        i = skip_ws(s, i)
        if i >= len(s):
            raise ParseError("unterminated array")
        if s[i] == "]":
            return out, i + 1
        val, i = parse_value(s, i)
        out.append(val)
        i = skip_ws(s, i)
        if i < len(s) and s[i] == ",":
            i += 1


def flatten(obj, prefix=""):
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = prefix + "." + k if prefix else k
            out.update(flatten(v, p))
    elif isinstance(obj, list):
        for item in obj:                       # first item wins, deterministically
            for k, v in flatten(item, prefix + "[]").items():
                out.setdefault(k, v)
    else:
        out[prefix] = obj
    return out


def literal_string(expr):
    """'"abc"' -> 'abc' when expr is a plain quoted string, otherwise None."""
    expr = expr.strip()
    if len(expr) >= 2 and expr[0] in "\"'" and expr[0] == expr[-1] and expr[0] not in expr[1:-1]:
        return expr[1:-1]
    return None
