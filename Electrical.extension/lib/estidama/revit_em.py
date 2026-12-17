# -*- coding: utf-8 -*-
"""Revit side of EM Schedule: the boards (demand, the breaker feeding them,
Fed_By, the room they stand in) and the power circuits of this model.
Reads only: the EM codes are worked out each run and go to Excel, nothing
is written to Revit. Works with IronPython 2.7 and CPython 3."""
from __future__ import division

from Autodesk.Revit.DB import (
    BuiltInCategory, BuiltInParameter, FilteredElementCollector, LocationPoint, XYZ,
)
from Autodesk.Revit.DB.Electrical import ElectricalSystem, ElectricalSystemType

from estidama import em

P_UPSTREAM = "Upstream_Protection_Rating_A"
P_FED_BY = "Fed_By"
ROOM_HEIGHTS = (1.0, 0.3, 2.0, 3.0)        # m above the board to look for its room


def id_int(element_id):
    try:
        return element_id.Value
    except AttributeError:
        return element_id.IntegerValue


def _lookup(element, name):
    try:
        p = element.LookupParameter(name)
        if p is None or not p.HasValue:
            return u""
        return (p.AsString() or p.AsValueString() or u"").strip()
    except Exception:
        return u""


def _bip_text(element, name):
    try:
        p = element.get_Parameter(getattr(BuiltInParameter, name))
        if p is None or not p.HasValue:
            return u""
        return (p.AsValueString() or p.AsString() or u"").strip()
    except Exception:
        return u""


def _room_label(room):
    try:
        name = room.get_Parameter(BuiltInParameter.ROOM_NAME).AsString() or u""
        number = room.get_Parameter(BuiltInParameter.ROOM_NUMBER).AsString() or u""
    except Exception:
        return u""
    name = name.strip().upper()
    return u"%s (%s)" % (name, number.strip()) if number.strip() else name


def _location(element, models):
    if not models:
        return u""
    loc = element.Location
    point = loc.Point if isinstance(loc, LocationPoint) else None
    if point is None:
        box = element.get_BoundingBox(None)
        if box is None:
            return u""
        point = XYZ((box.Min.X + box.Max.X) / 2, (box.Min.Y + box.Max.Y) / 2, box.Min.Z)
    for dz in ROOM_HEIGHTS:
        p = XYZ(point.X, point.Y, point.Z + dz / 0.3048)
        for model in models:
            found = model.find(p)
            if found is not None:
                return _room_label(found)
    return u""


def room_models(doc, link_name=None):
    """The models whose rooms give the boards' location: the chosen link
    (none when None), then this model."""
    from circuitdesc import revit_desc
    from Autodesk.Revit.DB import RevitLinkInstance
    out = []
    for link in FilteredElementCollector(doc).OfClass(RevitLinkInstance):
        if link_name is None or link.Name != link_name:
            continue
        try:
            link_doc = link.GetLinkDocument()
        except Exception:
            link_doc = None
        if link_doc is not None:
            out.append(revit_desc.Model(link_doc, link))
    out.append(revit_desc.Model(doc))
    return out


def read(doc, link_name=None):
    """([em.Board], [em.Circuit]) of the model."""
    from circuitdesc import revit_desc
    from sld import revit_sld
    from vdrop import revit_vd
    models = room_models(doc, link_name)
    boards, board_ids = [], set()
    collector = (FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_ElectricalEquipment)
                 .WhereElementIsNotElementType())
    for e in collector:
        try:
            if e.MEPModel is None:
                continue
        except Exception:
            continue
        try:
            connected, demand, _ = revit_sld._panel_loads(e)
        except Exception:
            connected = demand = None
        key = id_int(e.Id)
        board_ids.add(key)
        boards.append(em.Board(key, revit_desc.panel_name(e), demand, connected,
                               _lookup(e, P_UPSTREAM), _lookup(e, P_FED_BY),
                               _location(e, models)))
    circuits = []
    for system in FilteredElementCollector(doc).OfClass(ElectricalSystem):
        try:
            if system.SystemType != ElectricalSystemType.PowerCircuit:
                continue
            base = system.BaseEquipment
        except Exception:
            continue
        if base is None:
            continue
        spare = _is_spare(system)
        try:
            elements = [x for x in system.Elements if x is not None]
        except Exception:
            elements = []
        fed = [id_int(x.Id) for x in elements if id_int(x.Id) in board_ids]
        kw = 0.0
        if not spare:
            try:
                kw = revit_vd._circuit_values(system)[1] or 0.0
            except Exception:
                kw = 0.0
        names, lighting = [], bool(elements)
        for x in elements[:30]:
            names += _names(x)
            if not _is_light(x):
                lighting = False
        classes = []
        for attr in ("LoadClassificationAbbreviations", "LoadClassifications"):
            try:
                classes.append(getattr(system, attr) or u"")
            except Exception:
                pass
        try:
            slot = int(system.StartSlot) or None
        except Exception:
            slot = None
        circuits.append(em.Circuit(
            id_int(system.Id), id_int(base.Id), system.CircuitNumber, kw,
            system.LoadName or u"", _bip_text(system, "RBS_ELEC_CIRCUIT_RATING_PARAM"),
            fed, names, classes, lighting and not fed, spare, slot))
    return boards, circuits


def _is_spare(system):
    try:
        from Autodesk.Revit.DB.Electrical import CircuitType
        return system.CircuitType in (CircuitType.Spare, CircuitType.Space)
    except Exception:
        return False


def _is_light(element):
    try:
        return id_int(element.Category.Id) == int(BuiltInCategory.OST_LightingFixtures)
    except Exception:
        return False


def _names(element):
    out = []
    try:
        symbol = element.Symbol
    except Exception:
        symbol = None
    if symbol is None:
        return out
    try:
        out.append(symbol.FamilyName)
    except Exception:
        pass
    for bip in ("SYMBOL_NAME_PARAM", "ALL_MODEL_TYPE_COMMENTS"):
        try:
            p = symbol.get_Parameter(getattr(BuiltInParameter, bip))
            if p is not None and p.AsString():
                out.append(p.AsString())
        except Exception:
            pass
    return out


def show(uidoc, doc, keys):
    """Select (and zoom to) the boards / circuits with these ids."""
    from System.Collections.Generic import List
    from Autodesk.Revit.DB import ElementId
    from estidama.revit_lpd import make_id
    ids = List[ElementId]()
    for k in keys:
        if k is not None and doc.GetElement(make_id(k)) is not None:
            ids.Add(make_id(k))
    if ids.Count:
        uidoc.Selection.SetElementIds(ids)
        try:
            uidoc.ShowElements(ids)
        except Exception:
            pass
    return ids.Count
