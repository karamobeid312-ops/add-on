# -*- coding: utf-8 -*-
"""Interior lighting power density, ASHRAE 90.1-2007 space-by-space method
(Estidama), without Revit: rooms and light fittings in, rows and totals out.

- A room's space type comes from its name, by the first rule (in order)
  with one of its words in the name; a type picked by hand in the window
  wins. The type EXCLUDED leaves the room out (lifts, terraces, shell &
  core...), and so does a room ticked in the Exclude rooms window.
- A fitting is in the room whose outline holds it, on the storey it hangs
  in (the highest room level at or below it), the smallest room when two
  overlap (a sub-room inside an office).
- Every normal fitting counts the Setup watts (30 W), or the watts of its
  fitting code (type mark) when Setup gives one. Emergency / exit fittings
  (by family / type name words, or type marks like S1, S15) are left out.
- A level's multiplier repeats it for typical floors (0 leaves it out).
"""
from __future__ import division

import re

EXCLUDED = u"(excluded)"
NOT_SET = u"(not set)"
M2 = 0.3048 ** 2                    # Revit square feet to m2

# (space type, limit W/m2): ASHRAE 90.1-2007 Table 9.6.1, W/ft2 x 10.764
LIMITS = (
    (u"Electrical/Mechanical Room", 16.0),
    (u"Corridors", 5.4),
    (u"Lobby", 14.0),
    (u"Restroom", 9.7),
    (u"Office", 11.84),
    (u"Storage", 8.6),
    (u"Food Preparation Area", 12.9),
    (u"Stairway", 6.46),
    (u"Religious Worship", 25.83),
)

# (space type, words): first rule with a word in the room name wins, so
# 'Lift Lobby' is a lobby before 'Lift' is excluded and 'Toilet Guard
# House' a restroom before 'Guard' is an office. '#' stands for digits
# (ST# = ST01, ST02...); a word matches a whole word of the name (or its
# plural), several words in a row match those words in a row.
RULES = (
    (u"Lobby", (u"LOBBY", u"AIR LOCK", u"AIRLOCK", u"ENTRANCE", u"FOYER", u"RECEPTION")),
    (EXCLUDED, (u"LIFT", u"ELEVATOR", u"SHAFT", u"CANOPY", u"GREEN CANOPY", u"TERRACE",
                u"BALCONY", u"SHELL", u"VOID", u"RETAIL", u"TENANT", u"OPEN SPACE",
                u"WATER TANK", u"TANK", u"PLANTER")),
    (u"Restroom", (u"AR", u"TOILET", u"WC", u"W C", u"RESTROOM", u"ABLUTION", u"ADA",
                   u"SHOWER", u"CHANGING", u"WASHROOM")),
    (u"Religious Worship", (u"PRAYER", u"MOSQUE", u"MUSALLA")),
    (u"Food Preparation Area", (u"PANTRY", u"KITCHEN", u"KITCHENETTE", u"FOOD")),
    (u"Stairway", (u"STAIR", u"STAIRCASE", u"STAIRWAY", u"ST#")),
    (u"Corridors", (u"CORRIDOR", u"PASSAGE", u"CORR")),
    (u"Storage", (u"STORE", u"STORAGE", u"JAN", u"JANITOR", u"WASTE", u"TRASH", u"GARBAGE",
                  u"CLEANER")),
    (u"Electrical/Mechanical Room", (
        u"ELEC", u"ELECTRICAL", u"FTR", u"IDF", u"MDF", u"FCC", u"BMS", u"SERVER", u"UPS",
        u"CBS", u"MTR", u"MSR", u"PUMP", u"RTMR", u"MCC", u"CHILLER", u"TRANSFORMER", u"LV",
        u"GENERATOR", u"QRM", u"MECH", u"MECHANICAL", u"PLANT", u"TEL", u"ETS", u"AHU",
        u"METER", u"SECURITY")),
    (u"Office", (u"OFFICE", u"GUARD", u"ADMIN", u"MANAGER", u"WORKSTATION")),
)

EMERGENCY_WORDS = (u"EMERGENCY", u"EXIT", u"ESCAPE", u"EM", u"EXIT SIGN")
EMERGENCY_MARKS = (u"S",)           # type marks S1, S3, S15...: emergency / exit
WATTS = 30.0
STOREY_TOLERANCE = 0.05 / 0.3048   # a fitting this little below a level is still on it
                                   # (under the slab of the level above is the floor below)


# ---------------------------------------------------------------- names

def tokens(text):
    return [t for t in re.split(u"[^A-Z0-9#]+", (u"%s" % (text or u"")).upper()) if t]


def _token_matches(word, token):
    if u"#" in word:
        pattern = u"^" + re.escape(word).replace(u"\\#", u"#").replace(u"#", u"[0-9]+") + u"$"
        return re.match(pattern, token) is not None
    return token == word or token == word + u"S" or token == word + u"ES"


def has_word(name, word):
    """True when the words of `word` stand in a row in `name`."""
    want = tokens(word)
    have = tokens(name)
    if not want:
        return False
    for i in range(len(have) - len(want) + 1):
        if all(_token_matches(w, have[i + k]) for k, w in enumerate(want)):
            return True
    return False


def classify(name, rules):
    """The space type of a room name: the first rule with a word in it,
    NOT_SET when none."""
    for space_type, words in rules:
        for word in words:
            if has_word(name, word):
                return space_type
    return NOT_SET


# ---------------------------------------------------------------- fittings

class Light(object):
    """A light fitting, in the host model's feet."""

    def __init__(self, key, x, y, z, family=u"", type_name=u"", mark=u""):
        self.key = key
        self.x, self.y, self.z = x, y, z
        self.family = family or u""
        self.type_name = type_name or u""
        self.mark = (mark or u"").strip()

    @property
    def code(self):
        """The fitting code on the drawings: the type mark, else the type."""
        return self.mark or self.type_name or self.family

    @property
    def label(self):
        return u"%s : %s" % (self.family, self.type_name)


def is_emergency(light, words, marks):
    names = (light.family, light.type_name)
    if any(has_word(n, w) for n in names for w in words):
        return True
    mark = light.mark.upper().replace(u" ", u"")
    for prefix in marks:
        prefix = (prefix or u"").strip().upper()
        if prefix and mark.startswith(prefix) and mark[len(prefix):].isdigit():
            return True
    return False


# ---------------------------------------------------------------- rooms

class Room(object):
    """A room of the arch link, in the host model's feet: its outline loops
    [[(x, y), ...], ...] and the elevation of its level."""

    def __init__(self, key, number, name, level, elevation, area_m2, loops):
        self.key = key
        self.number = number or u""
        self.name = name or u""
        self.level = level or u""
        self.elevation = elevation
        self.area = area_m2 or 0.0
        self.loops = [l for l in loops if len(l) >= 3]
        xs = [p[0] for l in self.loops for p in l]
        ys = [p[1] for l in self.loops for p in l]
        self.box = (min(xs), min(ys), max(xs), max(ys)) if xs else None
        self.plan_area = sum(abs(_signed_area(l)) for l in self.loops[:1])

    def holds(self, x, y):
        if self.box is None:
            return False
        x0, y0, x1, y1 = self.box
        if not (x0 - 1e-6 <= x <= x1 + 1e-6 and y0 - 1e-6 <= y <= y1 + 1e-6):
            return False
        inside = False
        for loop in self.loops:              # even-odd over every loop: holes work
            if _in_loop(x, y, loop):
                inside = not inside
        return inside

    @property
    def label(self):
        return (u"%s %s" % (self.number, self.name)).strip()


def _signed_area(loop):
    s = 0.0
    for i in range(len(loop)):
        x0, y0 = loop[i]
        x1, y1 = loop[(i + 1) % len(loop)]
        s += x0 * y1 - x1 * y0
    return s / 2.0


def _in_loop(x, y, loop):
    inside = False
    n = len(loop)
    j = n - 1
    for i in range(n):
        xi, yi = loop[i]
        xj, yj = loop[j]
        if (yi > y) != (yj > y):
            cross = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < cross:
                inside = not inside
        j = i
    return inside


def storey_of(z, elevations):
    """The highest room level elevation at or below z (a little below
    counts), None when z is under all of them."""
    below = [e for e in elevations if e <= z + STOREY_TOLERANCE]
    return max(below) if below else None


def assign(lights, rooms):
    """({room key: [Light]}, [Light in no room]). Each light goes to the
    smallest room holding it on its storey."""
    by_level = {}
    for r in rooms:
        by_level.setdefault(round(r.elevation, 2), []).append(r)
    elevations = sorted(by_level)
    found, lonely = {}, []
    for light in lights:
        storey = storey_of(light.z, elevations)
        best = None
        if storey is not None:
            for r in by_level[storey]:
                if r.holds(light.x, light.y) and (best is None or r.plan_area < best.plan_area):
                    best = r
        if best is None:
            lonely.append(light)
        else:
            found.setdefault(best.key, []).append(light)
    return found, lonely


# ---------------------------------------------------------------- setup

class Setup(object):
    def __init__(self, watts=WATTS, code_watts=None, rules=RULES, limits=LIMITS,
                 emergency_words=EMERGENCY_WORDS, emergency_marks=EMERGENCY_MARKS,
                 skip_unlit=True, project=u""):
        self.watts = watts
        self.code_watts = dict((k.strip().upper(), v) for k, v in (code_watts or {}).items())
        self.rules = [(t, tuple(w)) for t, w in rules]
        self.limits = [(t, float(v)) for t, v in limits]
        self.emergency_words = tuple(emergency_words)
        self.emergency_marks = tuple(emergency_marks)
        self.skip_unlit = skip_unlit
        self.project = project

    def limit(self, space_type):
        for t, v in self.limits:
            if t == space_type:
                return v
        return None

    def types(self):
        return [t for t, _ in self.limits]

    def watts_of(self, code):
        return self.code_watts.get((code or u"").strip().upper(), self.watts)


# ---------------------------------------------------------------- results

OK, WARN, BAD, OFF = "ok", "warn", "bad", ""


class RoomRow(object):
    """A room with its space type, fittings and LPD (times its level's
    multiplier)."""

    def __init__(self, room, space_type, auto_type, fittings, emergency, multiplier,
                 excluded_by_hand, setup):
        self.room = room
        self.space_type = space_type
        self.auto_type = auto_type
        self.multiplier = multiplier
        self.excluded_by_hand = excluded_by_hand
        self.emergency = emergency
        # [(code, count in one room, watts each)]
        counts = {}
        for light in fittings:
            counts[light.code] = counts.get(light.code, 0) + 1
        self.fittings = [(c, counts[c], setup.watts_of(c)) for c in sorted(counts)]
        self.count = sum(n for _, n, _ in self.fittings)
        self.watts = sum(n * w for _, n, w in self.fittings)
        self.lpd = self.watts / room.area if room.area > 0 else None
        self.limit = setup.limit(space_type)
        self.counted, self.status, self.state = self._judge(setup)

    def _judge(self, setup):
        if self.excluded_by_hand:
            return False, u"Excluded (ticked)", OFF
        if self.space_type == EXCLUDED:
            return False, u"Excluded (name rule)", OFF
        if self.multiplier <= 0:
            return False, u"Level left out (multiplier 0)", OFF
        if self.space_type == NOT_SET or self.limit is None:
            return False, u"No space type: pick one", BAD
        if self.room.area <= 0:
            return False, u"No area (room not enclosed?)", BAD
        if self.count == 0 and setup.skip_unlit:
            return False, u"No lights: left out", OFF
        if self.lpd is not None and self.lpd > self.limit:
            return True, u"Above the limit of its type", WARN
        return True, u"OK", OK

    @property
    def area_total(self):
        return self.room.area * self.multiplier

    @property
    def watts_total(self):
        return self.watts * self.multiplier

    @property
    def count_total(self):
        return self.count * self.multiplier


def rows(rooms, found, setup, chosen_types=None, excluded=None, multipliers=None):
    """[RoomRow] of every room. `chosen_types` {room key: type} picked by
    hand, `excluded` room keys ticked out, `multipliers` {level: n}."""
    chosen_types = chosen_types or {}
    excluded = excluded or set()
    multipliers = multipliers or {}
    out = []
    for room in rooms:
        auto = classify(room.name, setup.rules)
        chosen = chosen_types.get(room.key)
        space_type = chosen if chosen and (chosen == EXCLUDED or setup.limit(chosen) is not None) \
            else auto
        lights = found.get(room.key, [])
        normal = [l for l in lights if not is_emergency(l, setup.emergency_words,
                                                        setup.emergency_marks)]
        out.append(RoomRow(room, space_type, auto, normal, len(lights) - len(normal),
                           multipliers.get(room.level, 1), room.key in excluded, setup))
    out.sort(key=lambda r: (r.room.elevation, natural(r.room.number), natural(r.room.name)))
    return out


def natural(text):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text or u"")]


class TypeTotal(object):
    def __init__(self, space_type, limit, area, watts):
        self.space_type = space_type
        self.limit = limit
        self.area = area
        self.watts = watts
        self.lpd = watts / area if area > 0 else 0.0
        self.passes = self.lpd <= limit + 1e-9


def summary(room_rows, setup):
    """([TypeTotal] in the Setup's order (types with counted rooms), whole
    building TypeTotal: its limit is the area-weighted allowance)."""
    totals = []
    for space_type, limit in setup.limits:
        mine = [r for r in room_rows if r.counted and r.space_type == space_type]
        if not mine:
            continue
        totals.append(TypeTotal(space_type, limit, sum(r.area_total for r in mine),
                                sum(r.watts_total for r in mine)))
    area = sum(t.area for t in totals)
    watts = sum(t.watts for t in totals)
    allowance = sum(t.area * t.limit for t in totals) / area if area > 0 else 0.0
    return totals, TypeTotal(u"Whole building (space-by-space allowance)", allowance, area,
                             watts)
