# -*- coding: utf-8 -*-
"""Load types and their demand factor (D.F), set in PanelPro's Setup (no Revit).

A circuit's load type comes from its fixtures:
  - only light fittings on it                      -> Lighting
  - else the first type (in the Setup's order) with one of its words in a
    fixture's family name, type name or type comments          -> that type
  - else                                                       -> Power sockets

The table is kept in the pyRevit configuration as plain ASCII text,
'name|word,word|df' rows joined by ';' (IronPython's json fails on some
names).
"""
from __future__ import division

LIGHTING = u"Lighting"
POWER = u"Power sockets"


class LoadType(object):
    def __init__(self, name, words=(), df=u"1.0"):
        self.name = u" ".join((name or u"").split())
        self.words = [w.strip().upper() for w in words if w and w.strip()]
        self.df = df_text(df)

    @property
    def fixed(self):
        """Lighting and Power sockets are found by category, not by words."""
        return self.name in (LIGHTING, POWER)

    def words_text(self):
        if self.name == LIGHTING:
            return u"(only light fittings on the circuit)"
        if self.name == POWER:
            return u"(any other circuit)"
        return u", ".join(self.words)

    def matches(self, names):
        upper = [(n or u"").upper() for n in names]
        return any(w in n for w in self.words for n in upper)

    def __repr__(self):
        return "LoadType(%r, %r, %s)" % (self.name, self.words, self.df)


DEFAULTS = (
    (LIGHTING, (), u"0.9"),
    (u"FCU", (u"FCU",), u"0.9"),
    (u"Water heater", (u"WATER HEATER", u"HEATER", u"GEYSER"), u"1.0"),
    (u"Hand dryer", (u"HAND DRYER", u"DRYER"), u"0.6"),
    (u"Kitchen equipment", (u"KITCHEN", u"COOKER", u"OVEN", u"HOB"), u"0.8"),
    (POWER, (), u"0.7"),
)


def df_text(value):
    """'0.7' for 0.7, '.7' or '0,7'; '1.0' when it is no number (or above 1
    or not above 0)."""
    try:
        number = float((u"%s" % value).replace(u",", u".").strip())
    except (TypeError, ValueError):
        return u"1.0"
    if number <= 0 or number > 1:
        return u"1.0"
    text = (u"%.2f" % number).rstrip(u"0")
    return text + u"0" if text.endswith(u".") else text


def defaults():
    return [LoadType(n, w, d) for n, w, d in DEFAULTS]


def complete(types):
    """`types` with Lighting first and Power sockets last (added with their
    default D.F when missing), no blank or repeated names."""
    seen, middle = set(), []
    lighting = power = None
    for t in types:
        key = t.name.upper()
        if not t.name or key in seen:
            continue
        seen.add(key)
        if t.name == LIGHTING:
            lighting = t
        elif t.name == POWER:
            power = t
        elif t.words:
            middle.append(t)
    base = dict((n, d) for n, _, d in DEFAULTS)
    return ([lighting or LoadType(LIGHTING, (), base[LIGHTING])] + middle +
            [power or LoadType(POWER, (), base[POWER])])


def classify(types, all_lighting, names):
    """The LoadType of a circuit: `all_lighting` when only light fittings are
    on it, `names` the family / type names and type comments of its fixtures."""
    types = complete(types)
    if all_lighting:
        return types[0]
    for t in types[1:-1]:
        if t.matches(names):
            return t
    return types[-1]


def dump(types):
    rows = []
    for t in complete(types):
        clean = lambda text: text.replace(u"|", u" ").replace(u";", u" ").replace(u",", u" ")
        rows.append(u"%s|%s|%s" % (clean(t.name), u",".join(clean(w) for w in t.words), t.df))
    return u";".join(rows)


def load(text):
    """[LoadType] from dump()'s text; the defaults when empty or unreadable."""
    types = []
    for row in (text or u"").split(u";"):
        parts = row.split(u"|")
        if len(parts) != 3:
            continue
        types.append(LoadType(parts[0], parts[1].split(u","), parts[2]))
    return complete(types) if types else defaults()
