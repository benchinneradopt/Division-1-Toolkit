"""Snowdrop "juice" text config parser (.juice .rejuice .fruit .mweapon .mattrib .mdict ...).
Keeps line numbers so values can be edited in place."""
import re

HEADER_RX = re.compile(r'^(\S+)(?:\s+("(?:[^"\\]|\\.)*"|[^\s<:]+))?(?:\s*<[^>]*>)?(?:\s*:\s*(\S+))?\s*$')


class Block:
    __slots__ = ("type", "name", "parent", "line", "fields", "children", "end")

    def __init__(self, type_, name, parent, line):
        self.type, self.name, self.parent, self.line = type_, name, parent, line
        self.fields = []      # (key, value, lineno)
        self.children = []
        self.end = None

    def get(self, key, default=None):
        for k, v, _ in self.fields:
            if k == key:
                return v
        return default

    def child(self, type_or_name):
        for c in self.children:
            if c.type == type_or_name or c.name == type_or_name:
                return c
        return None

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


def parse_juice(text):
    """Parse Snowdrop juice text into a root Block. Keeps line numbers for editing."""
    lines = text.splitlines()
    root = Block("root", None, None, -1)
    stack = [root]
    pending = None  # header line waiting for '{'
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//"):
            continue
        if s == "{":
            if pending is None:
                pending = (i, "")
            hi, htext = pending
            m = HEADER_RX.match(htext) if htext else None
            if m:
                name = m.group(2)
                if name and name.startswith('"'):
                    name = name[1:-1]
                b = Block(m.group(1), name, m.group(3), hi)
            else:
                b = Block(htext or "", None, None, hi)
            stack[-1].children.append(b)
            stack.append(b)
            pending = None
            continue
        if s == "}" or s == "};":
            if pending is not None:
                _add_field(stack[-1], pending[1], pending[0])
                pending = None
            if len(stack) > 1:
                stack[-1].end = i
                stack.pop()
            continue
        if pending is not None:
            _add_field(stack[-1], pending[1], pending[0])
            pending = None
        if s.startswith("include "):
            continue
        # A line is a header if the next meaningful line is '{'
        nxt = _next_meaningful(lines, i + 1)
        if nxt == "{":
            pending = (i, s)
        else:
            _add_field(stack[-1], s, i)
    return root


def _next_meaningful(lines, j):
    while j < len(lines):
        t = lines[j].strip()
        if t and not t.startswith("//"):
            return t
        j += 1
    return None


def _add_field(block, s, lineno):
    parts = s.split(None, 1)
    key = parts[0]
    val = parts[1] if len(parts) > 1 else ""
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        val = val[1:-1]
    block.fields.append((key, val, lineno))


def num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def fmt_num(x):
    if float(x).is_integer() and abs(x) >= 1000:
        return "%d.0" % x
    s = ("%.6f" % x).rstrip("0")
    return s + "0" if s.endswith(".") else s


