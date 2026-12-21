# -*- coding: utf-8 -*-
"""Revit side of Ceiling Sync: reads your ceiling fixtures and the arch
link's, and moves yours onto theirs.

Moving keeps the element itself, so its circuit, wires (their ends follow
the connector) and tags stay. A tag with a leader keeps its head where it
was in Revit, so its head (and elbow / free end) is moved by the same
distance. Hosted fixtures (on a ceiling or a face) only slide in plan:
their height is the ceiling's.

No parameter is ever created. Works with IronPython 2.7 and CPython 3.
"""
from __future__ import division

import math

from Autodesk.Revit.DB import (
    BuiltInCategory, ElementId, ElementTransformUtils, FailureProcessingResult, FailureSeverity,
    FamilyInstance, FilteredElementCollector, IFailuresPreprocessor, IndependentTag, Level,
    Line, RevitLinkInstance, Transaction, TransactionGroup, TransactionStatus, XYZ,
)

from rcpsync.match import Fixture

# your categories: (category, label in the window)
CATEGORIES = (
    ("OST_FireAlarmDevices", u"Fire alarm"),
    ("OST_CommunicationDevices", u"Speakers / Comms"),
    ("OST_LightingFixtures", u"Lighting"),
    ("OST_LightingDevices", u"Lighting devices"),
    ("OST_SecurityDevices", u"Security"),
    ("OST_DataDevices", u"Data"),
    ("OST_NurseCallDevices", u"Nurse call"),
    ("OST_TelephoneDevices", u"Telephone"),
    ("OST_ElectricalFixtures", u"Electrical fixtures"),
)
# arch fixtures may also be generic models or specialty equipment; those
# are only read high in the room (2 m or more above their floor)
ARCH_EXTRA = (("OST_GenericModel", u"Generic models"),
              ("OST_SpecialityEquipment", u"Specialty equipment"))
HIGH = 2000.0 / 304.8


def id_int(element_id):
    try:
        return element_id.Value
    except AttributeError:
        return element_id.IntegerValue


def make_id(number):
    try:
        from System import Int64
        return ElementId(Int64(number))
    except Exception:
        return ElementId(int(number))


def _bic(name):
    return getattr(BuiltInCategory, name, None)


def levels(doc):
    out = [(l.Name, l.ProjectElevation) for l in FilteredElementCollector(doc).OfClass(Level)]
    out.sort(key=lambda p: p[1])
    return out


def floor_of(z, all_levels):
    """(name, elevation) of the level at or below z."""
    below = [p for p in all_levels if p[1] <= z + 0.05]
    return below[-1] if below else (all_levels[0] if all_levels else (u"", 0.0))


def _family(element):
    try:
        return element.Symbol.FamilyName or u""
    except Exception:
        return u""


def _type_name(element):
    try:
        from Autodesk.Revit.DB import BuiltInParameter
        p = element.Symbol.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
        return (p.AsString() if p is not None else u"") or u""
    except Exception:
        return u""


def _angle(vector):
    if vector is None or (abs(vector.X) < 1e-9 and abs(vector.Y) < 1e-9):
        return 0.0
    return math.degrees(math.atan2(vector.Y, vector.X)) % 360.0


def _is_hosted(element):
    try:
        if element.HostFace is not None:
            return True
    except Exception:
        pass
    try:
        host = element.Host
        return host is not None and not isinstance(host, Level)
    except Exception:
        return False


BODY_MAX = 3000.0 / 304.8        # a box wider than this is not the fixture's body


def _centre(element, point, transform=None):
    """Plan centre of the element's body (its bounding box), in your
    model's coordinates; its insertion point when it has no sensible box."""
    try:
        box = element.get_BoundingBox(None)
    except Exception:
        box = None
    if box is None or max(box.Max.X - box.Min.X, box.Max.Y - box.Min.Y) > BODY_MAX:
        c = point
    else:
        c = XYZ((box.Min.X + box.Max.X) / 2, (box.Min.Y + box.Max.Y) / 2, point.Z)
    return transform.OfPoint(c) if transform is not None else c


def _instances(doc, cat_keys):
    for name in cat_keys:
        bic = _bic(name)
        if bic is None:
            continue
        for e in FilteredElementCollector(doc).OfCategory(bic).WhereElementIsNotElementType():
            if isinstance(e, FamilyInstance):
                yield name, e


def _label_of(cat_key):
    for k, label in CATEGORIES + ARCH_EXTRA:
        if k == cat_key:
            return label
    return cat_key


def _sub_component(element):
    try:
        return element.SuperComponent is not None
    except Exception:
        return False


def read_host(doc, all_levels):
    """[Fixture] of your model, each with .element_id, .grouped, .pinned."""
    out = []
    for cat_key, e in _instances(doc, [c for c, _ in CATEGORIES]):
        if _sub_component(e):
            continue
        p = getattr(e.Location, "Point", None)
        if p is None:
            continue
        family = _family(e)
        floor = floor_of(p.Z, all_levels)[0]
        c = _centre(e, p)
        f = Fixture(id_int(e.Id), cat_key, _label_of(cat_key), family, _type_name(e),
                    c.X, c.Y, p.Z, _angle(e.FacingOrientation), floor, _is_hosted(e))
        f.grouped = id_int(e.GroupId) != id_int(ElementId.InvalidElementId)
        f.pinned = bool(getattr(e, "Pinned", False))
        out.append(f)
    return out


def links(doc):
    """[(name, RevitLinkInstance)] of the loaded links, the most likely
    arch one first (name with ARCH, then the rest by name)."""
    out = []
    for link in FilteredElementCollector(doc).OfClass(RevitLinkInstance):
        if link.GetLinkDocument() is None:
            continue
        out.append((link.Name or u"(link)", link))
    out.sort(key=lambda p: (u"ARC" not in p[0].upper(), p[0].lower()))
    return out


def read_arch(link, all_levels):
    """[Fixture] of the link, in your model's coordinates."""
    link_doc = link.GetLinkDocument()
    t = link.GetTotalTransform()
    out = []
    cats = [c for c, _ in CATEGORIES + ARCH_EXTRA]
    for cat_key, e in _instances(link_doc, cats):
        if _sub_component(e):
            continue
        p = getattr(e.Location, "Point", None)
        if p is None:
            continue
        q = t.OfPoint(p)
        c = _centre(e, p, t)
        name, floor_z = floor_of(q.Z, all_levels)
        if cat_key in (c for c, _ in ARCH_EXTRA) and q.Z - floor_z < HIGH:
            continue
        try:
            facing = t.OfVector(e.FacingOrientation)
        except Exception:
            facing = None
        out.append(Fixture(u"A%d" % id_int(e.Id), cat_key, _label_of(cat_key), _family(e),
                           _type_name(e), c.X, c.Y, q.Z, _angle(facing), name, False))
    return out


# ---------------------------------------------------------------- moving

class _Quiet(IFailuresPreprocessor):
    """Warnings are dropped; an error rolls the transaction back."""

    def PreprocessFailures(self, accessor):
        for f in list(accessor.GetFailureMessages()):
            if f.GetSeverity() == FailureSeverity.Warning:
                accessor.DeleteWarning(f)
            else:
                return FailureProcessingResult.ProceedWithRollBack
        return FailureProcessingResult.Continue


def _quiet(t):
    options = t.GetFailureHandlingOptions()
    options.SetFailuresPreprocessor(_Quiet())
    options.SetClearAfterRollback(True)
    t.SetFailureHandlingOptions(options)


def _tags_by_element(doc):
    out = {}
    for tag in FilteredElementCollector(doc).OfClass(IndependentTag):
        try:
            keys = [id_int(i) for i in tag.GetTaggedLocalElementIds()]
        except Exception:
            try:
                keys = [id_int(tag.TaggedLocalElementId)]
            except Exception:
                keys = []
        for k in keys:
            out.setdefault(k, []).append(tag)
    return out


def _plus(p, dx, dy):
    return XYZ(p.X + dx, p.Y + dy, p.Z)


class _TagShift(object):
    """A leader tag's head, elbow and free end, read before anything moves."""

    def __init__(self, tag, dx, dy):
        self.tag, self.dx, self.dy = tag, dx, dy
        self.head = tag.TagHeadPosition
        self.ref, self.elbow, self.end = None, None, None
        try:
            refs = tag.GetTaggedReferences()
            self.ref = refs[0] if refs.Count else None
        except Exception:
            self.ref = None
        try:
            if self.ref is not None and tag.HasLeaderElbow(self.ref):
                self.elbow = tag.GetLeaderElbow(self.ref)
            elif self.ref is None and tag.HasElbow:
                self.elbow = tag.LeaderElbow
        except Exception:
            pass
        try:
            from Autodesk.Revit.DB import LeaderEndCondition
            if tag.LeaderEndCondition == LeaderEndCondition.Free:
                self.end = tag.GetLeaderEnd(self.ref) if self.ref is not None else tag.LeaderEnd
        except Exception:
            pass

    def apply(self):
        tag, dx, dy = self.tag, self.dx, self.dy
        if self.end is not None:
            try:
                if self.ref is not None:
                    tag.SetLeaderEnd(self.ref, _plus(self.end, dx, dy))
                else:
                    tag.LeaderEnd = _plus(self.end, dx, dy)
            except Exception:
                pass
        if self.elbow is not None:
            try:
                if self.ref is not None:
                    tag.SetLeaderElbow(self.ref, _plus(self.elbow, dx, dy))
                else:
                    tag.LeaderElbow = _plus(self.elbow, dx, dy)
            except Exception:
                pass
        tag.TagHeadPosition = _plus(self.head, dx, dy)


def _move_one(doc, mv, shifts):
    eid = make_id(mv.host.key)
    if mv.dx or mv.dy or mv.dz:
        ElementTransformUtils.MoveElement(doc, eid, XYZ(mv.dx, mv.dy, mv.dz))
    if mv.turn:
        # turn about the body's centre, now on the arch fixture's
        z = doc.GetElement(eid).Location.Point.Z
        cx, cy = mv.host.x + mv.dx, mv.host.y + mv.dy
        axis = Line.CreateBound(XYZ(cx, cy, z), XYZ(cx, cy, z + 1.0))
        ElementTransformUtils.RotateElement(doc, eid, axis, math.radians(mv.turn))
    for s in shifts:
        try:
            s.apply()
        except Exception:
            pass


def apply_moves(doc, chosen, progress=None):
    """Move the chosen fixtures (one undo: 'Ceiling Sync'). Returns
    (moved [Move], failed [(Move, reason)])."""
    tags = _tags_by_element(doc)
    plans = []
    for mv in chosen:
        shifts = []
        if mv.dx or mv.dy:
            for tag in tags.get(mv.host.key, ()):
                try:
                    if tag.HasLeader:
                        shifts.append(_TagShift(tag, mv.dx, mv.dy))
                except Exception:
                    pass
        plans.append((mv, shifts))
    moved, failed = [], []
    group = TransactionGroup(doc, u"Ceiling Sync")
    group.Start()
    try:
        t = Transaction(doc, u"Move fixtures to the arch RCP")
        _quiet(t)
        t.Start()
        ok = True
        try:
            for i, (mv, shifts) in enumerate(plans):
                _move_one(doc, mv, shifts)
                if progress and i % 25 == 0:
                    progress(i, len(plans))
            ok = t.Commit() == TransactionStatus.Committed
        except Exception:
            ok = False
            if t.HasStarted() and not t.HasEnded():
                t.RollBack()
        if ok:
            moved = [mv for mv, _ in plans]
        else:
            # one fixture refused: move them one by one, keep the rest
            for i, (mv, shifts) in enumerate(plans):
                if progress and i % 10 == 0:
                    progress(i, len(plans))
                t = Transaction(doc, u"Move fixture")
                _quiet(t)
                t.Start()
                try:
                    _move_one(doc, mv, shifts)
                    if t.Commit() == TransactionStatus.Committed:
                        moved.append(mv)
                    else:
                        failed.append((mv, u"Revit refused the move (left the ceiling face?)"))
                except Exception as error:
                    if t.HasStarted() and not t.HasEnded():
                        t.RollBack()
                    failed.append((mv, u"%s" % error))
        group.Assimilate()
    except Exception:
        if group.HasStarted() and not group.HasEnded():
            group.RollBack()
        raise
    return moved, failed


def show(uidoc, keys):
    """Select your fixtures and zoom to them."""
    from System.Collections.Generic import List
    ids = List[ElementId]()
    for k in keys:
        eid = make_id(k)
        if uidoc.Document.GetElement(eid) is not None:
            ids.Add(eid)
    uidoc.Selection.SetElementIds(ids)
    if ids.Count:
        try:
            uidoc.ShowElements(ids)
        except Exception:
            pass
    return ids.Count
