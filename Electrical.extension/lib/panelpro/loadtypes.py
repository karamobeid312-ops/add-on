# -*- coding: utf-8 -*-
"""Load types and their demand factor (D.F), set in PanelPro's Setup (no Revit).

A circuit's load type (the office panel schedule columns LTG, Motor, SO,
MISC, WH, AC) comes from:
  - its Revit load classification, when that is the name of a type (LTG...)
  - only light fittings on it                      -> LTG
  - else the first type (in the Setup's order) with one of its words in a
    fixture's family name, type name or type comments          -> that type
  - else                                                       -> SO

The table is kept in the pyRevit configuration as plain ASCII text,
'name|word,word|df' rows joined by ';' (IronPython's json fails on some
names).
"""
from __future__ import division

LIGHTING = u"LTG"
POWER = u"SO"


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


# office D.F of each type (user, 2026-12-13)
DEFAULTS = (
    (LIGHTING, (), u"0.9"),
    (u"AC", (u"FCU", u"SPLIT", u"A/C", u"AC UNIT", u"AIR CONDITION", u"AHU", u"CASSETTE"),
     u"0.9"),
    (u"WH", (u"WATER HEATER", u"HEATER", u"GEYSER"), u"0.7"),
    (u"Motor", (u"MOTOR", u"PUMP", u"EXHAUST FAN", u"LIFT", u"ELEVATOR", u"ESCALATOR"), u"0.7"),
    (u"MISC", (u"HAND DRYER", u"DRYER", u"COOKER", u"OVEN", u"HOB", u"KITCHEN"), u"0.7"),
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


def classify(types, all_lighting, names, classes=()):
    """The LoadType of a circuit: `classes` its Revit load classifications
    (name or abbreviation), `all_lighting` when only light fittings are on
    it, `names` the family / type names and type comments of its fixtures."""
    types = complete(types)
    picked = set()
    for c in classes:
        for part in (c or u"").replace(u",", u";").split(u";"):
            part = part.strip().upper()
            for t in types:
                if part and t.name.upper() == part:
                    picked.add(t.name)
    if len(picked) == 1:
        return next(t for t in types if t.name in picked)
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
