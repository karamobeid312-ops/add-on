# -*- coding: utf-8 -*-
"""CCTV cameras and IDFs without Revit: type codes, floor labels, towers,
counts and the nearest IDF. Tested outside Revit; keep IronPython 2.7
compatible."""
from __future__ import division

import math
import re

# keyword in the camera's type name -> code drawn in its symbol (Setup can change them)
DEFAULT_CODES = (("recognition", "R"), ("identification", "I"), ("detection", "D"),
                 ("observation", "O"), ("monitoring", "M"), ("ptz", "PTZ"),
                 ("anpr", "ANPR"), ("lpr", "LPR"), ("thermal", "T"), ("fisheye", "F"),
                 ("panoramic", "P"))

NO_IDF = u"(no IDF)"


def codes_text(codes):
    """'recognition=R; detection=D' for the Setup box."""
    return u"; ".join(u"%s=%s" % (k, v) for k, v in codes)


def parse_codes(text):
    """The Setup box back to [(keyword, code)]; bad parts are skipped."""
    out = []
    for part in re.split(u"[;\n]", text or u""):
        if u"=" not in part:
            continue
        key, code = part.split(u"=", 1)
        key, code = key.strip().lower(), code.strip()
        if key and code:
            out.append((key, code))
    return out or list(DEFAULT_CODES)


def type_code(type_name, codes=DEFAULT_CODES):
    """The code of a camera type: 'CCTV_Camera Recognition' -> 'R'. The
    longest keyword found wins; with none, the first letter of the word
    after 'camera' (or of the last word)."""
    name = (type_name or u"").lower()
    found = [(len(k), c) for k, c in codes if k in name]
    if found:
        return max(found)[1]
    words = [w for w in re.split(u"[^a-z0-9]+", name) if w]
    if u"camera" in words and words.index(u"camera") + 1 < len(words):
        return words[words.index(u"camera") + 1][0].upper()
    return words[-1][0].upper() if words else u"?"


_LEVEL_WORDS = re.compile(u"\\s*\\b(LVL|LEVEL|LEV)\\b\\.?\\s*", re.I)


def floor_name(level_name):
    """'GROUND FLOOR LVL' -> 'GROUND FLOOR'."""
    text = _LEVEL_WORDS.sub(u" ", level_name or u"").strip(u" -_")
    return re.sub(u"\\s+", u" ", text).upper() or (level_name or u"").upper()


def floor_label(level_name, tower):
    """'FIRST FLOOR/T1' (just the floor when not in a tower)."""
    name = floor_name(level_name)
    return u"%s/%s" % (name, tower) if tower else name


_TOWER = re.compile(u"(?:tower|building|bldg|block|\\bt)\\s*[-_ ]?\\s*0*(\\d+)", re.I)


def guess_tower(box_name):
    """Default tower label of a scope box: 'Building 1' -> 'T1'; '' when
    the name says no tower (Parts, Overall...)."""
    name = box_name or u""
    if re.search(u"part|overall|site|parking", name, re.I):
        return u""
    m = _TOWER.search(name)
    return u"T%d" % int(m.group(1)) if m else u""


def towers_text(mapping):
    return u"|".join(u"%s=%s" % (k, v) for k, v in sorted(mapping.items()))


def parse_towers(text):
    out = {}
    for part in (text or u"").split(u"|"):
        if u"=" in part:
            k, v = part.split(u"=", 1)
            out[k] = v.strip()
    return out


class Camera(object):
    def __init__(self, eid, type_name, code, floor, elevation, x, y, panel=u"", mark=u"",
                 tower=u"", family=u""):
        self.id = eid
        self.type_name = type_name
        self.family = family
        self.code = code
        self.floor = floor              # level name
        self.elevation = elevation      # of its floor (for sorting)
        self.x, self.y = x, y
        self.panel = (panel or u"").strip()     # the circuit's panel (read only)
        self.mark = (mark or u"").strip()
        self.tower = tower

    @property
    def idf(self):
        """The IDF: the circuit's panel, else the Mark."""
        return self.panel or self.mark


class Idf(object):
    def __init__(self, name, floor, elevation, x, y, tower=u"", eid=None):
        self.name = name
        self.floor = floor
        self.elevation = elevation
        self.x, self.y = x, y
        self.tower = tower
        self.id = eid


def nearest_idf(camera, idfs):
    """The IDF on the camera's floor nearest to it (plan distance), else the
    nearest in its tower on any floor, else None."""
    def dist(i):
        return math.hypot(i.x - camera.x, i.y - camera.y)
    same = [i for i in idfs if i.floor == camera.floor]
    if same:
        return min(same, key=dist)
    tower = [i for i in idfs if i.tower == camera.tower]
    if tower:
        return min(tower, key=lambda i: (abs(i.elevation - camera.elevation), dist(i)))
    return None


def code_order(codes_used, codes=DEFAULT_CODES):
    """Codes in the Setup order, unknown ones after, by name."""
    known = [c for _, c in codes]
    return sorted(set(codes_used), key=lambda c: (known.index(c) if c in known else 99, c))


class CountRow(object):
    def __init__(self, floor, elevation, tower, idf):
        self.floor, self.elevation, self.tower, self.idf = floor, elevation, tower, idf
        self.counts = {}
        self.ids = []

    @property
    def total(self):
        return sum(self.counts.values())


def count_rows(cameras):
    """Rows per (floor, tower, IDF), top floor first, with {code: n}."""
    rows = {}
    for c in cameras:
        key = (c.floor, c.tower, c.idf or NO_IDF)
        row = rows.get(key)
        if row is None:
            row = rows[key] = CountRow(c.floor, c.elevation, c.tower, c.idf or NO_IDF)
        row.counts[c.code] = row.counts.get(c.code, 0) + 1
        row.ids.append(c.id)
    return sorted(rows.values(), key=lambda r: (-r.elevation, r.tower, r.idf == NO_IDF, r.idf))


def totals(cameras):
    out = {}
    for c in cameras:
        out[c.code] = out.get(c.code, 0) + 1
    return out


def counts_text(counts, order):
    return u"  ".join(u"%s %d" % (c, counts[c]) for c in order if counts.get(c))


class Check(object):
    """A camera whose IDF needs a look: none, or Mark differs from Panel."""

    def __init__(self, camera, problem, suggestion):
        self.camera = camera
        self.problem = problem
        self.suggestion = suggestion    # IDF name to write in the Mark, '' when none


def checks(cameras, idfs):
    names = set(i.name for i in idfs)
    out = []
    for c in cameras:
        if c.panel and c.mark and c.panel != c.mark:
            out.append(Check(c, u"Mark %s but circuited to %s" % (c.mark, c.panel), c.panel))
        elif not c.panel and not c.mark:
            near = nearest_idf(c, idfs)
            out.append(Check(c, u"No IDF", near.name if near else u""))
        elif not c.panel and c.mark not in names and names:
            near = nearest_idf(c, idfs)
            out.append(Check(c, u"Mark %s is not an IDF in the model" % c.mark,
                             near.name if near else u""))
    out.sort(key=lambda k: (-k.camera.elevation, k.camera.idf, k.camera.code))
    return out


def hull(points):
    """Convex hull, anticlockwise (monotone chain)."""
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def inside(outline, x, y, pad=0.0):
    """(x, y) in the anticlockwise convex outline, or within `pad` of it."""
    if len(outline) < 3:
        return False
    n = len(outline)
    for i in range(n):
        a, b = outline[i], outline[(i + 1) % n]
        ex, ey = b[0] - a[0], b[1] - a[1]
        length = math.hypot(ex, ey)
        if length < 1e-12:
            continue
        if (ex * (y - a[1]) - ey * (x - a[0])) / length < -pad:
            return False
    return True


def tower_at(x, y, boxes, towers):
    """The tower label of the first named scope box holding (x, y); boxes
    [(name, outline in plan)], towers {box name: label}."""
    for name, outline in boxes:
        label = towers.get(name)
        if label is None:               # not set in Setup yet: from its name
            label = guess_tower(name)
        if label and inside(outline, x, y, 0.5):
            return label
    return u""


def retower(model, state):
    """After Setup: the codes and towers again, without reading Revit."""
    for c in model.cameras:
        c.code = type_code(c.type_name, state["codes"])
        c.tower = tower_at(c.x, c.y, model.boxes, state["towers"])
    for i in model.idfs:
        i.tower = tower_at(i.x, i.y, model.boxes, state["towers"])
