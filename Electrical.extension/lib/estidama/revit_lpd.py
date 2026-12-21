# -*- coding: utf-8 -*-
"""Revit side of LPD Studio: the rooms of the arch link (outline, level,
area) and the light fittings of this model, in this model's feet. Reads
only: nothing is written to Revit. Works with IronPython 2.7 and CPython 3.
"""
from __future__ import division

from Autodesk.Revit.DB import (
    BuiltInCategory, BuiltInParameter, ElementId, FamilyInstance, FilteredElementCollector,
    LocationPoint, RevitLinkInstance, SpatialElementBoundaryOptions, XYZ,
)

from estidama import lpd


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


def links(doc):
    """[(name, RevitLinkInstance)] of the loaded links that have rooms,
    the ones with most rooms first."""
    out = []
    for link in FilteredElementCollector(doc).OfClass(RevitLinkInstance):
        try:
            link_doc = link.GetLinkDocument()
        except Exception:
            link_doc = None
        if link_doc is None:
            continue
        try:
            n = (FilteredElementCollector(link_doc).OfCategory(BuiltInCategory.OST_Rooms)
                 .WhereElementIsNotElementType().GetElementCount())
        except Exception:
            n = 0
        if n:
            out.append((n, link.Name, link))
    out.sort(key=lambda t: (-t[0], t[1]))
    return [(name, link) for _, name, link in out]


def _text(element, bip):
    try:
        p = element.get_Parameter(bip)
        return (p.AsString() or u"") if p is not None else u""
    except Exception:
        return u""


def _loops(room, transform):
    options = SpatialElementBoundaryOptions()
    loops = []
    try:
        segments = room.GetBoundarySegments(options)
    except Exception:
        segments = None
    if not segments:
        return loops
    for loop in segments:
        points = []
        for seg in loop:
            try:
                curve = seg.GetCurve()
            except Exception:
                curve = seg.Curve
            pts = list(curve.Tessellate())
            for p in pts[:-1]:
                q = transform.OfPoint(p)
                points.append((q.X, q.Y))
        if len(points) >= 3:
            loops.append(points)
    return loops


def read_rooms(link):
    """[lpd.Room] of the link's placed rooms."""
    link_doc = link.GetLinkDocument()
    transform = link.GetTotalTransform()
    dz = transform.Origin.Z
    out = []
    collector = (FilteredElementCollector(link_doc).OfCategory(BuiltInCategory.OST_Rooms)
                 .WhereElementIsNotElementType())
    for room in collector:
        try:
            if room.Location is None or room.Area <= 0:
                continue
        except Exception:
            continue
        level = room.Level
        out.append(lpd.Room(
            room.UniqueId, _text(room, BuiltInParameter.ROOM_NUMBER),
            _text(room, BuiltInParameter.ROOM_NAME), level.Name if level is not None else u"",
            (level.ProjectElevation if level is not None else 0.0) + dz,
            room.Area * lpd.M2, _loops(room, transform)))
    return out


def _symbol_text(element, bip):
    try:
        p = element.Symbol.get_Parameter(bip)
        return (p.AsString() or u"") if p is not None else u""
    except Exception:
        return u""


def _point(element):
    loc = element.Location
    if isinstance(loc, LocationPoint):
        return loc.Point
    box = element.get_BoundingBox(None)
    if box is not None:
        return XYZ((box.Min.X + box.Max.X) / 2, (box.Min.Y + box.Max.Y) / 2,
                   (box.Min.Z + box.Max.Z) / 2)
    return None


def read_lights(doc):
    """[lpd.Light] of this model's light fittings (nested shared ones are
    counted with their parent)."""
    out = []
    collector = (FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_LightingFixtures)
                 .WhereElementIsNotElementType())
    for e in collector:
        if not isinstance(e, FamilyInstance):
            continue
        try:
            if e.SuperComponent is not None:
                continue
        except Exception:
            pass
        p = _point(e)
        if p is None:
            continue
        try:
            family = e.Symbol.FamilyName
        except Exception:
            family = u""
        out.append(lpd.Light(id_int(e.Id), p.X, p.Y, p.Z, family,
                             _symbol_text(e, BuiltInParameter.SYMBOL_NAME_PARAM),
                             _symbol_text(e, BuiltInParameter.ALL_MODEL_TYPE_MARK)))
    return out


def show(uidoc, keys):
    """Select (and zoom to) the light fittings with these ids."""
    from System.Collections.Generic import List
    ids = List[ElementId]()
    for k in keys:
        ids.Add(make_id(k))
    if ids.Count:
        uidoc.Selection.SetElementIds(ids)
        try:
            uidoc.ShowElements(ids)
        except Exception:
            pass
    return ids.Count
