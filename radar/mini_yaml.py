"""Tiny fallback YAML subset parser (used only when PyYAML is missing).

Supports exactly what config.yaml needs: nested block mappings, block lists
of scalars, inline lists [a, b], quoted/plain scalars and comments.
Not a general YAML parser - on anything it does not understand it raises
MiniYamlError so callers can tell the user to install PyYAML.
"""


class MiniYamlError(ValueError):
    pass


def _parse_scalar(text):
    t = text.strip()
    if not t:
        return ""
    # YAML features we deliberately do not support (anchors, aliases, tags,
    # merge keys) must fail loudly instead of being stored as strings.
    if t[0] in "&*!%" or t.startswith("<<"):
        raise MiniYamlError("unsupported YAML construct: %r" % t[:20])
    if t.startswith("[") and t.endswith("]"):
        inner = t[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(p) for p in _split_inline(inner)]
    if (t[0] == t[-1]) and t[0] in "\"'" and len(t) >= 2:
        return t[1:-1]
    low = t.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~"):
        return None
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        pass
    return t


def _split_inline(text):
    parts, buf, quote = [], "", None
    for ch in text:
        if quote:
            buf += ch
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf += ch
        elif ch == ",":
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    if buf.strip():
        parts.append(buf)
    return parts


def _strip_comment(line):
    out, quote = "", None
    for ch in line:
        if quote:
            out += ch
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            out += ch
        elif ch == "#":
            break
        else:
            out += ch
    return out.rstrip()


def loads(text):
    """Parse the supported YAML subset into Python objects."""
    lines = []
    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line.strip()))
    value, pos = _parse_block(lines, 0, -1)
    if pos != len(lines):
        raise MiniYamlError("unsupported YAML construct near line %d" % (pos + 1))
    return value


def _parse_block(lines, pos, parent_indent):
    if pos >= len(lines):
        return None, pos
    indent, item = lines[pos]
    if indent <= parent_indent:
        return None, pos
    # list?
    if item.startswith("- "):
        result = []
        while pos < len(lines):
            ind, it = lines[pos]
            if ind != indent or not it.startswith("- "):
                break
            result.append(_parse_scalar(it[2:]))
            pos += 1
        if pos < len(lines) and lines[pos][0] >= indent and lines[pos][1].startswith("- "):
            raise MiniYamlError("mixed list indentation near line %d" % (pos + 1))
        return result, pos
    # mapping
    result = {}
    while pos < len(lines):
        ind, it = lines[pos]
        if ind != indent:
            if ind > indent:
                raise MiniYamlError("unexpected indent near line %d" % (pos + 1))
            break
        if ":" not in it:
            raise MiniYamlError("expected 'key: value' near line %d" % (pos + 1))
        key, _, rest = it.partition(":")
        key = _parse_scalar(key)
        rest = rest.strip()
        pos += 1
        if rest:
            result[key] = _parse_scalar(rest)
        else:
            child, npos = _parse_block(lines, pos, indent)
            result[key] = child
            pos = npos
    return result, pos
