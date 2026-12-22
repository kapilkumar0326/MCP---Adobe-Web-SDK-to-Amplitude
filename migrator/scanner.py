import os
import re

from .js_parse import ParseError, parse_object, read_expr, skip_ws
from .models import Call

# matches:  alloy("sendEvent"   (the start of a call)
CALL_RE = re.compile(r"""\balloy\(\s*(["'])(\w+)\1\s*""")
EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".html", ".htm", ".vue"}
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "vendor"}


def find_calls(source, file):
    calls = []
    for m in CALL_RE.finditer(source):
        command = m.group(2)          # e.g. "sendEvent"
        i = m.end()                   # position right after the command name
        args = raw = end = error = None
        try:
            if i < len(source) and source[i] == ")":        # alloy("name")
                end = i + 1
            elif i < len(source) and source[i] == ",":      # alloy("name", ...)
                j = skip_ws(source, i + 1)
                if source[j] == "{":
                    args, k = parse_object(source, j)
                else:
                    raw, k = read_expr(source, j)
                k = skip_ws(source, k)
                if k < len(source) and source[k] == ")":
                    end = k + 1
        except ParseError as exc:
            error = str(exc)
        line = source.count("\n", 0, m.start()) + 1
        calls.append(Call(file=file, line=line, command=command, args=args,
                          raw_arg=raw, start=m.start(), end=end, error=error))
    return calls


def scan_path(root):
    """Return (calls, sources). sources maps file path -> file text."""
    calls, sources = [], {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in sorted(filenames):
            if os.path.splitext(name)[1] not in EXTENSIONS or name.endswith(".min.js"):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            with open(full, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            if "alloy" not in text:
                continue
            sources[rel] = text
            calls.extend(find_calls(text, rel))
    return calls, sources