# -*- coding: utf-8 -*-
"""The FCUs of the model: their tag (Comments), the room they are in (in
the architectural link, else a room or space of this model) and their
Real_Power_W, read and written. No parameter is ever created."""
from Autodesk.Revit.DB import (
    BuiltInParameter, FamilyInstance, FilteredElementCollector, LocationCurve, LocationPoint,
    RevitLinkInstance, StorageType, Transaction, XYZ,
)

from fcupower.match import Fcu

PARAM = "Real_Power_W"
DEFAULT_WORD = "FCU"             # families ticked at first: name has FCU

FEET = 0.3048
SIDE_STEP = 0.3 / FEET
# heights tried around the FCU: ceiling units sit above the room's upper limit
HEIGHT_STEPS = [h / FEET for h in (0.0, -0.5, -1.0, -1.5, -2.0, -2.5, -3.0, 0.3)]
ABOVE_LEVEL = 0.1 / FEET


def id_int(element_id):
    try:
        return element_id.Value            # Revit 2024+
    except AttributeError:
        return element_id.IntegerValue


def _bip_text(element, name):
    try:
        p = element.get_Parameter(getattr(BuiltInParameter, name))
        return (p.AsString() or p.AsValueString() or u"") if p is not None else u""
    except Exception:
        return u""


def family_name(element):
    try:
        return element.Symbol.Family.Name
    except Exception:
        return u""


def comments(element):
    return _bip_text(element, "ALL_MODEL_INSTANCE_COMMENTS").strip()


TYPE_PREFIX = u"Type: "


def _texts_of(owner, prefix, out):
    try:
        params = list(owner.Parameters)
    except Exception:
        return
    for p in params:
        try:
            if p.StorageType != StorageType.String:
                continue
            value = (p.AsString() or u"").strip()
            name = prefix + p.Definition.Name
        except Exception:
            continue
        if value and name not in out:
            out[name] = value


_TYPE_TEXTS = {}                 # type id -> its texts, for one read


def text_values(element):
    """{parameter name: text} of the element's filled-in text parameters,
    type parameters as 'Type: name'. Comments is always there."""
    out = {u"Comments": comments(element)}
    _texts_of(element, u"", out)
    key = id_int(element.GetTypeId())
    if key not in _TYPE_TEXTS:
        texts = {}
        try:
            _texts_of(element.Symbol, TYPE_PREFIX, texts)
        except Exception:
            pass
        _TYPE_TEXTS[key] = texts
    for name, value in _TYPE_TEXTS[key].items():
        out.setdefault(name, value)
    return out


# ---------------------------------------------------------------- families

class Family(object):
    def __init__(self, name):
        self.name = name
        self.elements = []
        self.with_param = 0

    @property
    def default(self):
        return DEFAULT_WORD.lower() in self.name.lower()


def families(doc):
    """[Family] of the model's family instances that have Real_Power_W,
    or whose name has FCU; by name."""
    found = {}
    by_type = {}                 # type id -> Family (family name read once per type)
    checked = set()              # families whose first instance was checked
    for element in FilteredElementCollector(doc).OfClass(FamilyInstance) \
            .WhereElementIsNotElementType():
        key = id_int(element.GetTypeId())
        fam = by_type.get(key, False)
        if fam is False:
            name = family_name(element)
            fam = (found.get(name) or found.setdefault(name, Family(name))) if name else None
            by_type[key] = fam
        if fam is None:
            continue
        fam.elements.append(element)
        if fam.name not in checked:
            # Real_Power_W is bound by category: one instance tells for the family
            checked.add(fam.name)
            fam.has_param = element.LookupParameter(PARAM) is not None
    for fam in found.values():
        fam.with_param = len(fam.elements) if getattr(fam, "has_param", False) else 0
    out = [f for f in found.values() if f.with_param or f.default]
    return sorted(out, key=lambda f: (not f.default, f.name.lower()))


# ---------------------------------------------------------------- rooms

class Model(object):
    """A model whose rooms and spaces are looked up: a link, or this one."""

    def __init__(self, doc, link=None):
        self.doc = doc
        self.to_model = link.GetTotalTransform().Inverse if link is not None else None
        self.spaces = link is None

    def find(self, point):
        p = self.to_model.OfPoint(point) if self.to_model is not None else point
        if self.spaces:
            try:
                space = self.doc.GetSpaceAtPoint(p)
                if space is not None:
                    return space
            except Exception:
                pass
        try:
            return self.doc.GetRoomAtPoint(p)
        except Exception:
            return None


def _has(doc, bic):
    try:
        from Autodesk.Revit.DB import ElementId
        first = FilteredElementCollector(doc).OfCategory(bic).WhereElementIsNotElementType() \
            .FirstElementId()
        return first is not None and first != ElementId.InvalidElementId
    except Exception:
        return True


def room_models(doc):
    """The loaded links that have rooms (the architectural model), then
    this model when it has rooms or spaces. Links without rooms (structure,
    mechanical...) are left out: looking in them only costs time."""
    from Autodesk.Revit.DB import BuiltInCategory
    found = []
    for link in FilteredElementCollector(doc).OfClass(RevitLinkInstance):
        try:
            link_doc = link.GetLinkDocument()
        except Exception:
            link_doc = None
        if link_doc is not None and _has(link_doc, BuiltInCategory.OST_Rooms):
            found.append(Model(link_doc, link))
    if _has(doc, BuiltInCategory.OST_Rooms) or _has(doc, BuiltInCategory.OST_MEPSpaces):
        found.append(Model(doc))
    return found


def _location(element):
    loc = element.Location
    if isinstance(loc, LocationPoint):
        return loc.Point
    if isinstance(loc, LocationCurve):
        return loc.Curve.Evaluate(0.5, True)
    box = element.get_BoundingBox(None)
    if box is not None:
        return box.Min.Add(box.Max).Multiply(0.5)
    return None


_LEVELS = {}                     # level id -> elevation


def _floor(element):
    doc = element.Document
    level_id = getattr(element, "LevelId", None)
    if level_id is not None and id_int(level_id) > 0:
        key = id_int(level_id)
        if key not in _LEVELS:
            level = doc.GetElement(level_id)
            _LEVELS[key] = level.ProjectElevation if level is not None else None
        if _LEVELS[key] is not None:
            return _LEVELS[key]
    for name in ("FAMILY_LEVEL_PARAM", "INSTANCE_REFERENCE_LEVEL_PARAM",
                 "INSTANCE_SCHEDULE_ONLY_LEVEL_PARAM"):
        try:
            p = element.get_Parameter(getattr(BuiltInParameter, name))
            level = doc.GetElement(p.AsElementId()) if p is not None else None
            if level is not None:
                return level.ProjectElevation
        except Exception:
            pass
    return None


def _candidates(element):
    point = _location(element)
    if point is None:
        return []
    sides = [XYZ.Zero]
    try:
        facing = element.FacingOrientation
        flat = XYZ(facing.X, facing.Y, 0)
        if flat.GetLength() > 0.5:
            flat = flat.Normalize().Multiply(SIDE_STEP)
            sides += [flat, flat.Negate()]
    except Exception:
        pass
    floor = _floor(element)
    out = []
    for dz in HEIGHT_STEPS:
        z = point.Z + dz
        if dz < 0 and floor is not None and z < floor + ABOVE_LEVEL:
            continue
        for side in sides:
            out.append(XYZ(point.X + side.X, point.Y + side.Y, z))
    return out


def find_room(element, models):
    """(number, name) of the room or space the FCU is in, or ('', '')."""
    points = _candidates(element)
    for model in models:
        for p in points:
            found = model.find(p)
            if found is not None:
                return (_bip_text(found, "ROOM_NUMBER").strip(),
                        _bip_text(found, "ROOM_NAME").strip())
    return (u"", u"")


# ---------------------------------------------------------------- Real_Power_W

def _watts_unit():
    try:
        from Autodesk.Revit.DB import UnitTypeId
        return UnitTypeId.Watts
    except Exception:
        from Autodesk.Revit.DB import DisplayUnitType
        return DisplayUnitType.DUT_WATTS


def _is_plain_number(param):
    try:
        from Autodesk.Revit.DB import SpecTypeId
        return param.Definition.GetDataType() == SpecTypeId.Number
    except Exception:
        return False


def _to_watts(param, value):
    if _is_plain_number(param):
        return value
    try:
        from Autodesk.Revit.DB import UnitUtils
        return UnitUtils.ConvertFromInternalUnits(value, _watts_unit())
    except Exception:
        return value


def _from_watts(param, watts):
    if _is_plain_number(param):
        return watts
    try:
        from Autodesk.Revit.DB import UnitUtils
        return UnitUtils.ConvertToInternalUnits(watts, _watts_unit())
    except Exception:
        return watts


def power_param(element):
    """(parameter, problem): the instance's Real_Power_W, or why not."""
    param = element.LookupParameter(PARAM)
    if param is None:
        try:
            if element.Symbol.LookupParameter(PARAM) is not None:
                return None, u"Real_Power_W is a type parameter"
        except Exception:
            pass
        return None, u"No Real_Power_W parameter"
    if param.IsReadOnly:
        return None, u"Real_Power_W is read-only (formula?)"
    if param.StorageType not in (StorageType.Double, StorageType.Integer, StorageType.String):
        return None, u"Real_Power_W is not a number"
    return param, u""


def read_watts(param):
    if param is None or not param.HasValue:
        return None
    kind = param.StorageType
    if kind == StorageType.Double:
        return _to_watts(param, param.AsDouble())
    if kind == StorageType.Integer:
        return float(param.AsInteger())
    try:
        return float((param.AsString() or u"").replace(u",", u"").split()[0])
    except (ValueError, IndexError):
        return None


def _set_watts(param, watts):
    kind = param.StorageType
    if kind == StorageType.Double:
        return param.Set(_from_watts(param, watts))
    if kind == StorageType.Integer:
        return param.Set(int(round(watts)))
    from fcupower.match import watts_text
    return param.Set(watts_text(watts))


# ---------------------------------------------------------------- FCUs

# ---------------------------------------------------------------- linked FCUs

LINKED_TAG = u"Linked FCU Comments"
STOREY_SLACK = 0.05 / FEET       # a storey runs from 5 cm under its level to 5 cm under the next
NEAR = 3.0 / FEET               # how far the linked FCU may be from the socket (plan)


def _links(doc, depth=0):
    """(link document, transform to this model, name) of the loaded links
    and the links loaded inside them."""
    out = []
    for link in FilteredElementCollector(doc).OfClass(RevitLinkInstance):
        try:
            link_doc = link.GetLinkDocument()
            to_host = link.GetTotalTransform()
        except Exception:
            continue
        if link_doc is None:
            continue
        out.append((link_doc, to_host, link_doc.Title))
        if depth < 2:
            for inner_doc, inner, name in _links(link_doc, depth + 1):
                out.append((inner_doc, to_host.Multiply(inner), name))
    return out


def _type_name(element):
    try:
        return element.Symbol.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM).AsString() or u""
    except Exception:
        return u""


def _unit_texts(element):
    """The texts a linked FCU's tag may be in: Comments, Mark, its other
    text parameters, then its type's (Type Mark, Type Comments...)."""
    out = []
    for text in (comments(element), _bip_text(element, "ALL_MODEL_MARK").strip()):
        if text and text not in out:
            out.append(text)
    found = {}
    _texts_of(element, u"", found)
    try:
        _texts_of(element.Symbol, u"", found)
    except Exception:
        pass
    for text in found.values():
        if text not in out and len(text) <= 40:
            out.append(text)
    return out


class LinkedFcus(object):
    """The FCUs (mechanical equipment) of the loaded links, nested links
    too, in this model's coordinates; each socket takes the nearest one on
    its floor. A unit's tag is the first of its texts (Comments, Mark, any
    text parameter, its type's) that is a schedule tag, else its Comments."""

    def __init__(self, doc):
        from Autodesk.Revit.DB import BuiltInCategory, Level
        self.units = []                 # (x, y, z, tag), the list the window holds
        self.texts = []                 # [candidate tags] per unit, Comments first
        self.names = []                 # 'Family : Type (link)' per unit, for the reasons
        self.keys = set()               # tag keys of the schedule
        seen = set()
        for link_doc, to_host, link_name in _links(doc):
            for element in FilteredElementCollector(link_doc) \
                    .OfCategory(BuiltInCategory.OST_MechanicalEquipment) \
                    .WhereElementIsNotElementType():
                point = _location(element)
                if point is None:
                    continue
                p = to_host.OfPoint(point)
                spot = (round(p.X, 2), round(p.Y, 2), round(p.Z, 2))
                if spot in seen:        # the same link loaded twice in one place
                    continue
                seen.add(spot)
                self.texts.append(_unit_texts(element))
                self.names.append(u"%s : %s (%s)" % (family_name(element), _type_name(element), link_name))
                self.units.append((p.X, p.Y, p.Z, self.texts[-1][0] if self.texts[-1] else u""))
        self.cells = {}
        for i, (x, y, z, tag) in enumerate(self.units):
            self.cells.setdefault((int(x // NEAR), int(y // NEAR)), []).append(i)
        self.levels = sorted(l.ProjectElevation for l in FilteredElementCollector(doc).OfClass(Level))

    def set_keys(self, keys):
        """Re-pick each unit's tag for the schedule tag keys given."""
        from fcupower.match import tag_key
        self.keys = set(k for k in keys if k)
        tags = []
        for (x, y, z, _), texts in zip(self.units, self.texts):
            tag = next((t for t in texts if tag_key(t) in self.keys), texts[0] if texts else u"")
            tags.append((x, y, z, tag))
        self.units[:] = tags

    def in_schedule(self, index):
        from fcupower.match import tag_key
        return tag_key(self.units[index][3]) in self.keys

    def _storey(self, element):
        """(floor, top) of the storey the socket is in, by its height, not
        its Level: a socket under the slab of L4 serves an FCU of L3, but
        Revit may give it L4 as its level."""
        point = _location(element)
        below = [e for e in self.levels if point is not None and e <= point.Z + STOREY_SLACK]
        floor = below[-1] if below else _floor(element)
        if floor is None:
            return None, None
        above = [e for e in self.levels if e > floor + 1.0 / FEET]
        return floor, (above[0] if above else floor + 6.0 / FEET)

    def nearest(self, element):
        """(comments, distance in m, index in units) of the nearest linked
        FCU on the socket's floor within NEAR, or ('', None, None)."""
        point = _location(element)
        if point is None or not self.units:
            return u"", None, None
        floor, top = self._storey(element)
        best = None
        cx, cy = int(point.X // NEAR), int(point.Y // NEAR)
        near = [i for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                for i in self.cells.get((cx + dx, cy + dy), ())]
        for i in near:
            x, y, z, tag = self.units[i]
            if not tag:
                continue
            if floor is not None and not (floor - STOREY_SLACK <= z < top - STOREY_SLACK):
                continue
            d = ((x - point.X) ** 2 + (y - point.Y) ** 2) ** 0.5
            # a unit in the schedule wins over a nearer one that is not
            rank = (0 if self.in_schedule(i) else 1, d)
            if d <= NEAR and (best is None or rank < best[0]):
                best = (rank, tag, i)
        if best is None:
            return u"", None, None
        return best[1], best[0][1] * FEET, best[2]


class _Lazy(object):
    """A list read the first time it is used."""

    def __init__(self, read):
        self._read, self._items = read, None

    def _get(self):
        if self._items is None:
            self._items = self._read()
        return self._items

    def __iter__(self):
        return iter(self._get())

    def __len__(self):
        return len(self._get())

    def __bool__(self):
        return True
    __nonzero__ = __bool__


def relink(fcus, elements, linked):
    """Each socket's nearest linked FCU again (after the schedule changed)."""
    for fcu in fcus:
        element = elements.get(fcu.key)
        if element is None:
            continue
        tag, distance, unit = linked.nearest(element)
        fcu.texts[LINKED_TAG] = tag
        fcu.linked_distance = distance
        fcu.linked_unit = unit


def read_fcus(doc, fams, models, rooms_cache, elements, progress=None, linked=None, span=None):
    """[Fcu] of the ticked families (rooms cached by element id; `elements`
    gets {element id: element} for writing)."""
    out = []
    todo = [e for f in fams for e in f.elements]
    from fcupower import circuit
    _TYPE_TEXTS.clear()
    _LEVELS.clear()
    ends = _Lazy(lambda: circuit.wire_ends(doc))   # read only if an outlet needs it
    for i, element in enumerate(todo):
        key = id_int(element.Id)
        elements[key] = element
        point = _location(element)
        on_floor = span is None or (point is not None and span[0] <= point.Z < span[1])
        if key not in rooms_cache and on_floor:
            # rooms only for the floor shown: the slow part (a lookup per link)
            rooms_cache[key] = find_room(element, models)
            if progress is not None and i % 25 == 0:
                progress(i, len(todo))
        number, name = rooms_cache.get(key, (u"", u""))
        param, problem = power_param(element)
        fcu = Fcu(key, comments(element), number, name, read_watts(param),
                  family=family_name(element), problem=problem)
        fcu.texts = text_values(element)
        fcu.z = point.Z if point is not None else None
        fcu.circuited = circuit.circuited(element)
        fcu.panel = circuit.panel_name(element) if fcu.circuited else u""
        fcu.wired = circuit.wired(element, ends) if fcu.circuited else False
        if linked is not None:
            tag, distance, unit = linked.nearest(element)
            fcu.texts[LINKED_TAG] = tag
            fcu.linked_distance = distance
            fcu.linked_unit = unit
        out.append(fcu)
    return out


def write(doc, fcus, elements):
    """Write Real_Power_W of the FCUs ticked to write. Returns
    (written, [failures])."""
    written, failed = 0, []
    t = Transaction(doc, "FCU Power from schedule")
    t.Start()
    try:
        for fcu in fcus:
            if not fcu.write or fcu.watts is None:
                continue
            element = elements.get(fcu.key)
            param, why = power_param(element) if element is not None else (None, u"element gone")
            if param is not None:
                try:
                    if _set_watts(param, fcu.watts):
                        written += 1
                        continue
                    why = u"Revit refused the value"
                except Exception as error:
                    why = u"%s" % error
            failed.append(u"%s (id %d): %s" % (fcu.tag or u"no tag", fcu.key, why))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return written, failed
