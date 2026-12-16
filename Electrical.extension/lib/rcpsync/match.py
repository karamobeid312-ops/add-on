# -*- coding: utf-8 -*-
"""Ceiling Sync, pure part: pairs each of your ceiling fixtures with the
arch link's fixture it stands for, and works out how far it has to move.

Your families and the arch families are named differently, so each arch
type is mapped (Setup > Type map) to one of your families, to SAME (any of
your fixtures of the same category) or to SKIP. A first guess comes from
the names. On each floor every arch fixture pairs with at most one of your
fixtures and the reverse: the closest compatible pairs are taken first,
within the search radius.

Lengths are in feet (Revit's unit); the window shows mm.
No Revit import here: works in IronPython 2.7, CPython 3 and the tests.
"""
from __future__ import division

import difflib
import math
import re

SKIP = u"(skip)"
SAME = u"(any of same category)"
FT = 304.8                      # mm per foot

# words that tell what a fixture is, whatever the family is called
GROUPS = (
    (u"smoke", u"optical", u"photoelectric", u"photo", u"ionisation", u"ionization"),
    (u"heat", u"thermal", u"rate of rise", u"ror", u"fixed temperature"),
    (u"multi", u"multisensor", u"multicriteria", u"combined"),
    (u"speaker", u"loudspeaker", u"pa", u"ceiling speaker", u"horn"),
    (u"sounder", u"strobe", u"beacon", u"vad", u"flasher"),
    (u"exit", u"emergency", u"em", u"escape"),
    (u"downlight", u"down", u"spot", u"spotlight"),
    (u"linear", u"strip", u"batten", u"profile"),
    (u"panel", u"troffer", u"recessed", u"600x600", u"600x1200", u"300x1200"),
    (u"camera", u"cctv"),
    (u"access", u"wap", u"wifi", u"wi"),
    (u"pendant", u"chandelier"),
    (u"wall", u"bracket"),
)
# short type names used for detectors: O(ptical) = smoke, H = heat...
TYPE_CODES = {u"o": 0, u"s": 0, u"sd": 0, u"os": 0, u"opt": 0, u"h": 1, u"hd": 1, u"ht": 1,
              u"m": 2, u"ms": 2, u"mc": 2}

# arch categories that are surely fixtures; others (generic models,
# specialty equipment) are only used when mapped by hand or by a sure guess
DEVICE_CATEGORIES = ("OST_LightingFixtures", "OST_LightingDevices", "OST_FireAlarmDevices",
                     "OST_CommunicationDevices", "OST_SecurityDevices", "OST_DataDevices",
                     "OST_NurseCallDevices", "OST_TelephoneDevices", "OST_ElectricalFixtures")


class Fixture(object):
    """x, y: the CENTRE of the fixture's body in plan, not its insertion
    point: families are often drawn away from their origin, so insertion
    point to insertion point put a detector beside the arch one."""

    def __init__(self, key, cat_key, category, family, type_name, x, y, z, angle=0.0,
                 floor=u"", hosted=False, mark=u""):
        self.key = key
        self.cat_key = cat_key
        self.category = category
        self.family = family or u""
        self.type_name = type_name or u""
        self.x, self.y, self.z = x, y, z
        self.angle = angle          # degrees, of the fixture's facing in plan
        self.floor = floor
        self.hosted = hosted
        self.mark = mark

    @property
    def type_key(self):
        return type_key(self.family, self.type_name)

    @property
    def label(self):
        return u"%s : %s" % (self.family, self.type_name) if self.type_name else self.family

    def __repr__(self):
        return u"<Fixture %s %s>" % (self.key, self.label)


def type_key(family, type_name):
    return u"%s : %s" % (family or u"", type_name or u"")


# ---------------------------------------------------------------- names

def _words(text):
    text = re.sub(u"([a-z])([A-Z])", u"\\1 \\2", text or u"")
    return [w for w in re.split(u"[^a-z0-9]+", text.lower()) if w]


def _groups(text):
    words = set(_words(text))
    flat = u" ".join(_words(text))
    found = set()
    for i, group in enumerate(GROUPS):
        for w in group:
            if (u" " in w and w in flat) or w in words:
                found.add(i)
                break
    return found


def _type_groups(type_name):
    """Groups of one of your type names, short codes (O, H, M) included."""
    found = _groups(type_name)
    code = u" ".join(_words(type_name))
    if code in TYPE_CODES:
        found.add(TYPE_CODES[code])
    return found


def _clean(text):
    """Name without office prefixes and numbers: 'DM_EL_LF_Downlight-01'
    -> 'downlight'."""
    words = [w for w in _words(text) if not w.isdigit() and len(w) > 2 or w in (u"pa", u"em")]
    return u" ".join(words)


def similarity(a, b):
    """0..1 likeness of two family names (+ type names)."""
    ratio = difflib.SequenceMatcher(None, _clean(a), _clean(b)).ratio()
    ga, gb = _groups(a), _groups(b)
    if ga and gb:
        ratio += 0.5 if ga & gb else -0.3
    return ratio


def guess_target(arch_cat, arch_family, arch_type, host_families, host_types=None):
    """Your family, or 'family : type', for one arch type.
    host_families: {family: cat_key}; host_types: {family: [type names]}."""
    host_types = host_types or {}
    target = _guess_family(arch_cat, arch_family, arch_type, host_families, host_types)
    types = sorted(set(host_types.get(target, ())))
    if len(types) > 1:
        # one family, several types (smoke 'O', heat 'H'): the type whose
        # name says the same thing as the arch's
        want = _groups(arch_family + u" " + arch_type)
        hits = [t for t in types if want & _type_groups(t)]
        if len(hits) == 1:
            return type_key(target, hits[0])
    return target


def _guess_family(arch_cat, arch_family, arch_type, host_families, host_types):
    if arch_family in host_families:
        return arch_family
    name = arch_family + u" " + arch_type
    # first: your families that say the same thing (smoke, heat, speaker),
    # in the family name or in a type name ('Detector : O' is smoke)
    want = _groups(name)
    if want:
        said = {}
        for family, cat in host_families.items():
            if arch_cat in DEVICE_CATEGORIES and cat != arch_cat:
                continue
            got = set(_groups(family))
            for t in host_types.get(family, ()):
                got |= _type_groups(t)
            if want & got:
                said[family] = similarity(name, family) + len(want & got)
        if said:
            return sorted(said, key=lambda f: (-said[f], f))[0]
    best, best_score = None, 0.0
    for family, cat in host_families.items():
        score = similarity(name, family)
        if cat == arch_cat:
            score += 0.15
        if score > best_score + 1e-9 or (abs(score - best_score) < 1e-9 and best is not None
                                         and family < best):
            best, best_score = family, score
    if best is not None and best_score >= 0.75:
        return best
    if arch_cat in DEVICE_CATEGORIES and arch_cat in set(host_families.values()):
        return SAME
    return SKIP


def guess_map(arch, host, saved=None):
    """{arch type key: target} for every arch type: the saved choice when
    it is still valid, else a guess."""
    host_families, host_types = {}, {}
    for h in host:
        host_families.setdefault(h.family, h.cat_key)
        host_types.setdefault(h.family, set()).add(h.type_name)
    keys = set(h.type_key for h in host)
    saved = saved or {}
    out = {}
    for a in arch:
        k = a.type_key
        if k in out:
            continue
        s = saved.get(k)
        if s in (SKIP, SAME) or s in host_families or s in keys:
            out[k] = s
        else:
            out[k] = guess_target(a.cat_key, a.family, a.type_name, host_families, host_types)
    return out


def target_options(host):
    """The type map's choices: SAME, SKIP, your families, then 'family :
    type' for families with more than one type."""
    types = {}
    for h in host:
        if h.family:
            types.setdefault(h.family, set()).add(h.type_name)
    families = sorted(types, key=lambda f: f.lower())
    out = [SAME, SKIP] + families
    for f in families:
        if len(types[f]) > 1:
            out += [type_key(f, t) for t in sorted(types[f])]
    return out


def family_of(target):
    """Family part of a target ('family' or 'family : type')."""
    return target.split(u" : ")[0] if u" : " in target else target


def map_text(targets):
    """Saved form of the map: one 'arch type => target' a line."""
    return u"\n".join(u"%s => %s" % (k, v) for k, v in sorted(targets.items()))


def parse_map(text):
    out = {}
    for line in (text or u"").replace(u"\\n", u"\n").splitlines():
        if u" => " in line:
            k, v = line.split(u" => ", 1)
            out[k.strip()] = v.strip()
    return out


# ---------------------------------------------------------------- pairing

class Pair(object):
    def __init__(self, host, arch, distance):
        self.host = host
        self.arch = arch
        self.distance = distance                # plan distance, ft

    @property
    def dx(self):
        return self.arch.x - self.host.x

    @property
    def dy(self):
        return self.arch.y - self.host.y

    @property
    def dz(self):
        return self.arch.z - self.host.z

    @property
    def turn(self):
        return turn_between(self.host.angle, self.arch.angle)


def turn_between(a, b):
    """Smallest turn (degrees) from a to b, a fixture turned by 180 degrees
    looking the same: -90 < turn <= 90."""
    t = (b - a) % 180.0
    if t > 90.0:
        t -= 180.0
    if abs(t) < 1e-6:
        t = 0.0
    return t


def compatible(host, arch, targets):
    target = targets.get(arch.type_key, SKIP)
    if target == SKIP:
        return False
    if target == SAME:
        return host.cat_key == arch.cat_key
    if u" : " in target:
        return host.type_key == target
    return host.family == target


class Pairing(object):
    def __init__(self):
        self.pairs = []
        self.lonely_host = []        # yours, with no arch fixture (arch deleted it?)
        self.lonely_arch = []        # arch's, with none of yours (newly added)


def _cell(f, size):
    return (int(math.floor(f.x / size)), int(math.floor(f.y / size)))


def pair(host, arch, targets, radius):
    """Pairing of your fixtures `host` with the arch fixtures `arch`
    (already filtered to the floors and categories wanted)."""
    size = max(radius, 0.5)
    result = Pairing()
    floors = {}
    for h in host:
        floors.setdefault(h.floor, ([], []))[0].append(h)
    for a in arch:
        floors.setdefault(a.floor, ([], []))[1].append(a)
    for floor in sorted(floors):
        hs, as_ = floors[floor]
        grid = {}
        for h in hs:
            grid.setdefault(_cell(h, size), []).append(h)
        candidates = []
        for a in as_:
            cx, cy = _cell(a, size)
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    for h in grid.get((cx + i, cy + j), ()):
                        d = math.hypot(a.x - h.x, a.y - h.y)
                        if d <= radius and compatible(h, a, targets):
                            candidates.append((d, u"%s" % h.key, u"%s" % a.key, h, a))
        candidates.sort(key=lambda c: c[:3])
        used_h, used_a = set(), set()
        for d, _, _, h, a in candidates:
            if h.key in used_h or a.key in used_a:
                continue
            used_h.add(h.key)
            used_a.add(a.key)
            result.pairs.append(Pair(h, a, d))
        result.lonely_host += [h for h in hs if h.key not in used_h]
        result.lonely_arch += [a for a in as_ if a.key not in used_a]
    return result


def relevant_arch(arch, host, targets, cat_keys):
    """The arch fixtures that could stand for one of your fixtures of the
    picked categories."""
    family_cat = {}
    for h in host:
        family_cat.setdefault(h.family, h.cat_key)
    out = []
    for a in arch:
        t = targets.get(a.type_key, SKIP)
        if t == SKIP:
            continue
        cat = a.cat_key if t == SAME else family_cat.get(family_of(t))
        if cat in cat_keys:
            out.append(a)
    return out


# ---------------------------------------------------------------- moves

OK, WARN, BAD = "ok", "warn", "bad"


class Move(object):
    """What one of your fixtures needs to sit on its arch fixture."""

    def __init__(self, pair_, use_height=True, use_turn=True, tolerance=10.0 / FT):
        h, a = pair_.host, pair_.arch
        self.pair = pair_
        self.host, self.arch = h, a
        self.dx, self.dy = pair_.dx, pair_.dy
        self.dz = pair_.dz if use_height and not h.hosted else 0.0
        # a different family's 0 degrees means nothing for yours (a round
        # arch detector turned 37 degrees would turn your symbol): only the
        # same family is turned
        same = h.family.strip().lower() == a.family.strip().lower()
        self.turn = pair_.turn if use_turn and same else 0.0
        self.plan = math.hypot(self.dx, self.dy)
        self.height_off = abs(pair_.dz) > tolerance
        if self.plan <= tolerance:
            self.dx = self.dy = 0.0
        if abs(self.dz) <= tolerance:
            self.dz = 0.0
        if abs(self.turn) < 1.0:
            self.turn = 0.0
        self.needed = bool(self.dx or self.dy or self.dz or self.turn)
        if h.hosted and self.height_off:
            self.state = WARN
            self.status = u"Hosted: ceiling height changed %+d mm, needs re-host" % round(
                pair_.dz * FT)
        elif self.needed:
            self.state = OK
            self.status = u"Move"
        else:
            self.state = OK
            self.status = u"In place"


def moves(pairs, use_height=True, use_turn=True, tolerance=10.0 / FT):
    """[Move] of the pairs, those already in place included (needed False)."""
    return [Move(p, use_height, use_turn, tolerance) for p in pairs]


def mm(feet):
    return int(round(feet * FT))
