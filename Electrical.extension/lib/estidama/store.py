# -*- coding: utf-8 -*-
"""Tables kept as plain ASCII text in the pyRevit configuration.

IronPython's json fails on some non-ASCII names, so rows are packed by hand:
cells joined by '|', rows by ';', and '|', ';', '\\' and every non-ASCII
character escaped (\\p, \\s, \\\\, \\uXXXX). pack(unpack(t)) == t.
"""


def _escape(text):
    out = []
    for ch in u"%s" % (text if text is not None else u""):
        if ch == u"\\":
            out.append(u"\\\\")
        elif ch == u"|":
            out.append(u"\\p")
        elif ch == u";":
            out.append(u"\\s")
        elif ch in (u"\n", u"\r"):
            out.append(u" ")
        elif ord(ch) > 126 or ord(ch) < 32:
            out.append(u"\\u%04x" % ord(ch))
        else:
            out.append(ch)
    return u"".join(out)


def _unescape(text):
    out, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch == u"\\" and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt == u"p":
                out.append(u"|")
                i += 2
                continue
            if nxt == u"s":
                out.append(u";")
                i += 2
                continue
            if nxt == u"\\":
                out.append(u"\\")
                i += 2
                continue
            if nxt == u"u" and i + 5 < len(text):
                try:
                    out.append(_chr(int(text[i + 2:i + 6], 16)))
                    i += 6
                    continue
                except ValueError:
                    pass
        out.append(ch)
        i += 1
    return u"".join(out)


def _chr(code):
    try:
        return unichr(code)  # noqa: F821  (IronPython 2.7)
    except NameError:
        return chr(code)


def pack(rows):
    """[[cell, ...], ...] -> ASCII text."""
    return u";".join(u"|".join(_escape(c) for c in row) for row in rows)


def unpack(text):
    """ASCII text -> [[cell, ...], ...] (no blank rows)."""
    rows = []
    for row in (text or u"").split(u";"):
        if not row:
            continue
        rows.append([_unescape(c) for c in row.split(u"|")])
    return rows


class Config(object):
    """A pyRevit configuration section, with defaults when pyRevit is not
    there (tests)."""

    def __init__(self, section):
        self.section = section
        self.memory = {}

    def get(self, key, default=u""):
        try:
            from pyrevit import script
            value = script.get_config(self.section).get_option(key, None)
        except Exception:
            value = self.memory.get(key)
        return default if value in (None, u"") else value

    def set(self, key, value):
        self.memory[key] = value
        try:
            from pyrevit import script
            cfg = script.get_config(self.section)
            setattr(cfg, key, value)
            script.save_config()
        except Exception:
            pass


def model_key(doc):
    """A short ASCII key of the open model (its file name)."""
    import re
    text = u"%s" % (getattr(doc, "PathName", u"") or getattr(doc, "Title", u"") or u"model")
    name = text.replace(u"\\", u"/").split(u"/")[-1]
    return re.sub(r"[^A-Za-z0-9]+", u"_", name)[-60:]


def number(text, default):
    try:
        return float((u"%s" % text).replace(u",", u".").strip())
    except (TypeError, ValueError):
        return default
