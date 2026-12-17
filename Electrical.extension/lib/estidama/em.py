# -*- coding: utf-8 -*-
"""Energy metering schedule (Estidama RE-R2: at least 90 % of the energy
metered), without Revit: boards and circuits in, meter rows out.

The distribution is walked from the main boards down through the circuits:
- a final board (one that feeds no other board) is one metering point; a
  board with several load types is split into one row per type (LIGHTING /
  POWER / AIR CONDITIONING, MULTIMETERED, one EM code each, one CT);
- a load fed straight from a main or sub-main board (chiller, pump, lift,
  tenant way...) is its own metering point.
A point is metered when its demand (the whole board, never one part) is
at least 10 kW. kWh/yr = demand kW x hours/day x days/week x weeks/year.
Metered % = metered kWh / (metered + non-metered kWh); below the target,
the largest non-metered points are metered, one by one, until it is met
(marked 'added to reach 90%'). EM codes run by main board, then in the
order of the ways (DFS), metered rows only. CT = the standard size at or
above the breaker; its model from the Setup table, else TBC.
"""
from __future__ import division

import re

from panelpro import loadtypes

LIGHTING = u"LIGHTING"
POWER = u"POWER"
AC = u"AIR CONDITIONING"
DIRECT = u"Directly Metered"
MULTI = u"MULTIMETERED"
NON = u"NON-METERED"
ADDED = u" (added to reach 90%)"
TBC = u"TBC - confirm with supplier"

# end use of a load fed straight from a main / sub-main board, from words
# in its load name, family or type (first rule wins); else from its load type
END_USES = (
    (u"LIFT", (u"LIFT", u"ELEVATOR", u"ESCALATOR")),
    (u"PUMP", (u"PUMP", u"CHWP", u"JP", u"BP", u"TP", u"HSP", u"HWR", u"FWCP", u"DCHWP",
               u"BOOSTER")),
    (u"FAN", (u"FAN", u"EXF", u"LPF", u"SEAF", u"MEAF", u"SAF", u"EAF", u"KEF", u"TEF")),
    (AC, (u"CH", u"CHILLER", u"AHU", u"FAHU", u"MAHU", u"FCU", u"CCU", u"DX", u"VRF", u"HVAC",
          u"ECO", u"SPLIT", u"AIR CONDITIONING", u"AC")),
    (LIGHTING, (u"LIGHTING", u"LTG", u"LIGHT")),
    (POWER, (u"TENANT", u"EV", u"CHARGER", u"POWER")),
)
LEAVE_OUT = (u"STANDBY", u"STBY", u"PFC", u"CAPACITOR", u"SPARE")
CT_SIZES = (5, 10, 15, 20, 25, 30, 40, 50, 60, 75, 100, 125, 150, 200, 250, 300, 400, 500,
            600, 800, 1000, 1200, 1250, 1500, 1600, 2000, 2500, 3000, 4000)
CT_MODELS = (
    (20, u"LCTM 74W0450020A55"),
    (40, u"LCTB 5021300040A51"),
    (75, u"LCTB 5021300075A51"),
    (100, u"LCTB 5030300100A55"),
    (125, u"LCTB 5030300125A55"),
    (250, u"LCTB 5030300250A55"),
    (300, u"LCTB 5030300300A55"),
    (800, u"LCTB 8660450800A55"),
)
MAIN_WORDS = (u"MDB", u"EMDB", u"MSB", u"EMSB", u"LVP", u"MLVP")
OK, WARN, BAD = "ok", "warn", "bad"


def natural(text):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", u"%s" % (text or u""))]


def tokens(text):
    return [t for t in re.split(u"[^A-Z0-9]+", (u"%s" % (text or u"")).upper()) if t]


def has_word(names, word):
    """True when a name has `word` (its words in a row; a word may carry a
    number after it: CH01, P2)."""
    want = tokens(word)
    if not want:
        return False
    for name in names:
        have = tokens(name)
        for i in range(len(have) - len(want) + 1):
            ok = True
            for k, w in enumerate(want):
                t = have[i + k]
                if not (t == w or t == w + u"S" or (t.startswith(w) and t[len(w):].isdigit())):
                    ok = False
                    break
            if ok:
                return True
    return False


def is_main(name):
    """MDB-1, EMDB-5, MSB...: boards that take the supply."""
    first = tokens(name)[:1]
    return bool(first) and any(first[0] == w or (first[0].startswith(w) and
                                                 first[0][len(w):].isdigit())
                               for w in MAIN_WORDS)


def amps(text):
    """The breaker's trip in A from '40AT/100AF', '63A', '160 A', 63.0."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text) if text > 0 else None
    found = re.search(r"(\d+(?:\.\d+)?)", u"%s" % text)
    return float(found.group(1)) if found and float(found.group(1)) > 0 else None


def ct_size(breaker_amps, sizes=CT_SIZES):
    if not breaker_amps:
        return None
    for s in sizes:
        if s >= breaker_amps - 1e-6:
            return s
    return None


# ---------------------------------------------------------------- input

class Board(object):
    def __init__(self, key, name, demand_kw=None, connected_kw=None, breaker=u"", fed_by=u"",
                 location=u""):
        self.key = key
        self.name = name or u""
        self.demand_kw = demand_kw
        self.connected_kw = connected_kw
        self.breaker = breaker or u""      # Upstream_Protection_Rating_A: the way feeding it
        self.fed_by = (fed_by or u"").strip()
        self.location = location or u""


class Circuit(object):
    def __init__(self, key, board_key, number=u"", kw=0.0, load_name=u"", rating=u"",
                 fed_keys=(), names=(), classes=(), all_lighting=False, spare=False, slot=None):
        self.key = key
        self.board_key = board_key
        self.number = u"%s" % (number or u"")
        self.kw = kw or 0.0
        self.load_name = load_name or u""
        self.rating = rating or u""
        self.fed_keys = [k for k in fed_keys if k != board_key]
        self.names = [n for n in names if n]
        self.classes = [c for c in classes if c]
        self.all_lighting = all_lighting
        self.spare = spare
        self.slot = slot

    def order(self):
        return (self.slot if self.slot is not None else 9999, natural(self.number))


class Setup(object):
    def __init__(self, hours=10.0, days=5.0, weeks=52.0, limit_kw=10.0, target=0.9,
                 end_uses=END_USES, leave_out=LEAVE_OUT, ct_models=CT_MODELS, types=None,
                 project=u""):
        self.hours, self.days, self.weeks = hours, days, weeks
        self.limit_kw = limit_kw
        self.target = target
        self.end_uses = [(u, tuple(w)) for u, w in end_uses]
        self.leave_out = tuple(leave_out)
        self.ct_models = dict((int(a), m) for a, m in ct_models)
        self.types = types or loadtypes.defaults()
        self.project = project

    @property
    def hours_year(self):
        return self.hours * self.days * self.weeks

    def model(self, ct):
        return self.ct_models.get(int(ct), TBC) if ct else TBC


def end_use_of(circuit, setup):
    """End use of a load fed straight from a main / sub-main board."""
    names = [circuit.load_name] + circuit.names
    for use, words in setup.end_uses:
        if any(has_word(names, w) for w in words):
            return use
    return group_of(office_type(circuit, setup))


def office_type(circuit, setup):
    """The office load type (LTG, AC, WH, Motor, MISC, SO) of a circuit,
    as PanelPro finds it."""
    return loadtypes.classify(setup.types, circuit.all_lighting,
                              [circuit.load_name] + circuit.names, circuit.classes)


def group_of(load_type):
    name = load_type.name.upper() if load_type is not None else u""
    if name == loadtypes.LIGHTING.upper():
        return LIGHTING
    if name == u"AC":
        return AC
    return POWER


# ---------------------------------------------------------------- walk

class Point(object):
    """A metering point: a final board (parts by end use) or a load."""

    def __init__(self, order, parent, name, kw, parts, breaker, location, board_key=None,
                 circuit_key=None):
        self.order = order
        self.parent = parent            # the board it is fed from
        self.name = name
        self.kw = kw
        self.parts = parts              # [(end use, kW)], biggest first is not implied
        self.breaker = breaker
        self.location = location
        self.board_key = board_key
        self.circuit_key = circuit_key
        self.metered = False
        self.added = False
        self.added_note = ADDED

    @property
    def multi(self):
        return len(self.parts) > 1


class Row(object):
    def __init__(self, point, end_use, kw, first, code=u""):
        self.point = point
        self.end_use = end_use
        self.kw = kw
        self.first = first              # the board's first row carries the CT
        self.code = code

    @property
    def method(self):
        if not self.point.metered:
            return NON
        text = MULTI if self.point.multi else DIRECT
        return text + (self.point.added_note if self.point.added else u"")


class Schedule(object):
    def __init__(self):
        self.points = []
        self.checks = []                # (what, issue, state)
        self.metered_rows = []
        self.non_rows = []
        self.metered_kwh = 0.0
        self.non_kwh = 0.0
        self.percent_before = 0.0

    @property
    def percent(self):
        total = self.metered_kwh + self.non_kwh
        return self.metered_kwh / total if total > 0 else 0.0

    def ct_counts(self, setup):
        counts = {}
        for r in self.metered_rows:
            if r.first:
                ct = ct_size(amps(r.point.breaker))
                model = setup.model(ct)
                counts[model] = counts.get(model, 0) + 1
        return sorted(counts.items(), key=lambda p: (p[0] == TBC, p[0]))


def _left_out(names, setup):
    return any(has_word(names, w) for w in setup.leave_out)


def split(board, circuits, setup):
    """[(end use, kW)] of a final board: each type's connected load times
    its D.F, the rest of the board's demand added to the biggest part."""
    parts = {}
    for c in circuits:
        if c.kw <= 0:
            continue
        t = office_type(c, setup)
        df = float(t.df) if t is not None else 1.0
        group = group_of(t)
        parts[group] = parts.get(group, 0.0) + c.kw * df
    order = [LIGHTING, POWER, AC]
    out = [(g, parts[g]) for g in order if parts.get(g, 0.0) > 0]
    total = board.demand_kw if board.demand_kw and board.demand_kw > 0 else sum(v for _, v in out)
    if out:
        biggest = max(range(len(out)), key=lambda i: out[i][1])
        rest = total - sum(v for _, v in out)
        g, v = out[biggest]
        out[biggest] = (g, max(v + rest, 0.0))
    elif total > 0:
        out = [(POWER, total)]
    return [(g, round(v, 2)) for g, v in out if round(v, 2) > 0], total


def build(boards, circuits, setup):
    """Schedule of the model's boards and circuits."""
    s = Schedule()
    by_key = dict((b.key, b) for b in boards)
    by_name = {}
    for b in boards:
        by_name.setdefault(b.name.strip().upper(), b)
    out_of = {}
    feeds = {}
    for c in circuits:
        if c.board_key not in by_key:
            continue
        out_of.setdefault(c.board_key, []).append(c)
        for k in c.fed_keys:
            if k in by_key:
                feeds.setdefault(k, []).append(c)
    for k in out_of:
        out_of[k].sort(key=lambda c: c.order())
    # boards no circuit feeds: from their Fed_By (a board here, or a stand-in)
    extra, stand_ins = {}, {}
    roots = []
    for b in boards:
        if b.key in feeds:
            continue
        source = by_name.get(b.fed_by.upper()) if b.fed_by else None
        if source is not None and source.key != b.key:
            extra.setdefault(source.key, []).append(b)
        elif b.fed_by:
            stand_ins.setdefault(b.fed_by, []).append(b)
        elif out_of.get(b.key):              # equipment with no circuits is no board
            roots.append(b)
            if not is_main(b.name):
                s.checks.append((b.name, u"No feeder: fed by no circuit and Fed_By is empty "
                                 u"(listed as a main board)", WARN))
    for k, ways in feeds.items():
        b, way = by_key[k], ways[0]
        if b.demand_kw and way.kw and b.demand_kw > way.kw * 1.05 + 0.01:
            s.checks.append((b.name, u"Demand mismatch: its demand %.2f kW is above the %.2f kW "
                             u"of the way feeding it (%s/%s)" % (
                                 b.demand_kw, way.kw, by_key[way.board_key].name, way.number),
                             WARN))
        if len(ways) > 1:
            names = [u"%s/%s" % (by_key[c.board_key].name, c.number) for c in ways]
            s.checks.append((by_key[k].name, u"Fed from %d ways (%s): counted once, from %s" % (
                len(ways), u", ".join(names), names[0]), BAD))
    visited = set()
    counter = [0]

    def location(board):
        return board.location if board is not None else u""

    def add(point):
        counter[0] += 1
        point.order = counter[0]
        s.points.append(point)

    def final_board(b, parent_name, parent_board, breaker):
        own = [c for c in out_of.get(b.key, []) if not c.spare]
        parts, total = split(b, own, setup)
        if not b.demand_kw and own:
            s.checks.append((b.name, u"Demand missing in Revit: the sum of its circuits "
                             u"(%.2f kW) is used" % total, WARN))
        if total <= 0:
            s.checks.append((b.name, u"No load: left out", WARN))
            return
        add(Point(0, parent_name, b.name, round(total, 2), parts,
                  b.breaker or breaker, location(parent_board), board_key=b.key))

    def walk(b, parent_name, parent_board, breaker):
        if b.key in visited:
            return
        visited.add(b.key)
        own = out_of.get(b.key, [])
        children = [c for c in own if c.fed_keys]
        if not children and not extra.get(b.key):
            final_board(b, parent_name, parent_board, breaker)
            return
        for c in own:
            if c.spare:
                continue
            if c.fed_keys:
                for k in c.fed_keys:
                    child = by_key.get(k)
                    if child is None or k in visited:
                        continue
                    if feeds.get(k) and feeds[k][0] is not c:
                        continue            # fed twice: only from its first way
                    if _left_out([child.name], setup):
                        continue
                    walk(child, b.name, b, c.rating)
                continue
            names = [c.load_name] + c.names
            if _left_out(names, setup):
                continue
            if c.kw <= 0:
                continue
            name = c.load_name.strip() or u"%s / %s" % (b.name, c.number)
            add(Point(0, b.name, name, round(c.kw, 2), [(end_use_of(c, setup), round(c.kw, 2))],
                      c.rating, location(b), circuit_key=c.key))
        for child in sorted(extra.get(b.key, []), key=lambda x: natural(x.name)):
            walk(child, b.name, b, u"")

    def root_order(b):
        name = b.name.upper()
        return (0 if name.startswith(u"MDB") else 1 if is_main(name) else 2, natural(b.name))

    for b in sorted(roots, key=root_order):
        walk(b, b.fed_by or u"", None, u"")
    for source in sorted(stand_ins, key=natural):
        for b in sorted(stand_ins[source], key=lambda x: natural(x.name)):
            walk(b, source, None, u"")
    for b in boards:                       # loops in the model: still counted
        if b.key not in visited and b.key in feeds:
            walk(b, by_key[feeds[b.key][0].board_key].name, None, u"")

    # duplicate names among the points
    seen = {}
    for p in s.points:
        seen.setdefault(p.name.upper(), []).append(p)
    for name, same in seen.items():
        if len(same) > 1:
            s.checks.append((same[0].name, u"Name used by %d rows (%s): check it is not counted "
                             u"twice" % (len(same), u", ".join(p.parent for p in same)), WARN))
    meter(s, setup)
    return s


def meter(s, setup, forced=None):
    """Meter the points of 10 kW and more, then the largest others until the
    target is reached; number and list the rows. `forced` {point name:
    True / False} set by hand wins."""
    forced = forced or {}
    hours = setup.hours_year
    note = u" (added to reach %g%%)" % round(setup.target * 100, 2)
    for p in s.points:
        p.added = False
        p.added_note = note
        p.metered = p.kw >= setup.limit_kw - 1e-9
        if p.name in forced:
            p.metered = bool(forced[p.name])
    met = sum(p.kw for p in s.points if p.metered) * hours
    total = sum(p.kw for p in s.points) * hours
    s.percent_before = met / total if total > 0 else 0.0
    if total > 0 and met / total < setup.target:
        for p in sorted([p for p in s.points if not p.metered and p.name not in forced],
                        key=lambda p: (-p.kw, p.order)):
            if met / total >= setup.target:
                break
            p.metered = True
            p.added = True
            met += p.kw * hours
    s.metered_rows, s.non_rows = [], []
    number = 0
    for p in sorted(s.points, key=lambda p: p.order):
        rows = []
        for i, (use, kw) in enumerate(p.parts):
            rows.append(Row(p, use, kw, i == 0))
        if p.metered:
            for r in rows:
                number += 1
                r.code = u"EM-%02d" % number
            s.metered_rows += rows
        else:
            s.non_rows += rows
    s.metered_kwh = sum(r.kw for r in s.metered_rows) * hours
    s.non_kwh = sum(r.kw for r in s.non_rows) * hours
    tbc = [r.point.name for r in s.metered_rows if r.first and
           setup.model(ct_size(amps(r.point.breaker))) == TBC]
    s.checks = [c for c in s.checks if not c[1].startswith(u"CT model")]
    if tbc:
        s.checks.append((u"%d meters" % len(tbc), u"CT model TBC (no model for that CT size, or "
                         u"no breaker rating): %s" % u", ".join(tbc[:40]) +
                         (u"..." if len(tbc) > 40 else u""), WARN))
    return s
