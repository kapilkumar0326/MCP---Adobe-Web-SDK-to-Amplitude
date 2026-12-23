import bisect
import os
import re

from .js_parse import ParseError, parse_object, read_expr, skip_ws
from .models import Call

# matches:  alloy("sendEvent"   (the start of a call; whitespace before "(" is allowed)
CALL_RE = re.compile(r"""\balloy\s*\(\s*(["'])(\w+)\1\s*""")
# matches:  adobeDataLayer.push(   or   window.adobeDataLayer.push(
DL_RE = re.compile(r"""\b(?:window\s*\.\s*)?adobeDataLayer\s*\.\s*push\s*\(\s*""")
DL_COMMAND = "dataLayer.push"
EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".html", ".htm", ".vue"}
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "vendor"}


def _in_comment_line(source, pos):
    """True when the call sits on a line that starts as a // or /* or * comment."""
    line_start = source.rfind("\n", 0, pos) + 1
    return source[line_start:pos].lstrip().startswith(("//", "/*", "*"))


def _line_lookup(source):
    """Return a function mapping a text offset to its 1-based line number (O(log n))."""
    newlines = [i for i, ch in enumerate(source) if ch == "\n"]
    return lambda pos: bisect.bisect_left(newlines, pos) + 1


def _read_first_arg(source, j):
    """Parse the first call argument starting at j: returns (args, raw, end, error)."""
    try:
        j = skip_ws(source, j)
        if j >= len(source):
            raise ParseError("unexpected end of file")
        args = raw = None
        if source[j] == "{":
            args, k = parse_object(source, j)
        else:
            raw, k = read_expr(source, j)
        k = skip_ws(source, k)
        if k < len(source) and source[k] == ")":
            return args, raw, k + 1, None
        return args, raw, None, "could not find the closing ')' of the call"
    except ParseError as exc:
        return None, None, None, str(exc)


def find_calls(source, file):
    line_of = _line_lookup(source)
    calls = []
    for m in CALL_RE.finditer(source):
        if _in_comment_line(source, m.start()):
            continue
        i = m.end()                   # position right after the command name
        args = raw = end = error = None
        if source.startswith(")", i):                       # alloy("name")
            end = i + 1
        elif source.startswith(",", i):                     # alloy("name", ...)
            args, raw, end, error = _read_first_arg(source, i + 1)
        else:
            error = "unexpected text after the command name"
        calls.append(Call(file=file, line=line_of(m.start()), command=m.group(2), args=args,
                          raw_arg=raw, start=m.start(), end=end, error=error))
    return calls


def find_datalayer_pushes(source, file):
    line_of = _line_lookup(source)
    calls = []
    for m in DL_RE.finditer(source):
        if _in_comment_line(source, m.start()):
            continue
        args, raw, end, error = _read_first_arg(source, m.end())
        calls.append(Call(file=file, line=line_of(m.start()), command=DL_COMMAND, args=args,
                          raw_arg=raw, start=m.start(), end=end, error=error))
    return calls


def find_all(source, file):
    """alloy() calls and adobeDataLayer.push() calls, in file order."""
    return sorted(find_calls(source, file) + find_datalayer_pushes(source, file),
                  key=lambda c: c.start)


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
            # newline="" keeps CRLF/LF as-is; surrogateescape keeps odd bytes intact on write-back
            with open(full, encoding="utf-8", errors="surrogateescape", newline="") as fh:
                text = fh.read()
            if "alloy" not in text and "adobeDataLayer" not in text:
                continue
            found = find_all(text, rel)
            if not found:
                continue
            sources[rel] = text
            calls.extend(found)
    return calls, sources
