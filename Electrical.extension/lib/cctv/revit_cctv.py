# -*- coding: utf-8 -*-
"""Revit side of CCTV Studio: reads the cameras (Security Devices with
CCTV or CAMERA in the family or type name) and the IDFs (elements whose
Panel Name, Mark or type starts with 'IDF'), their floors and towers;
writes a camera's IDF to its Mark; draws the riser in a drafting view.

A camera's IDF is its circuit's panel, else its Mark. Its floor is the
level at or below its real height (schedule level + elevation from level:
cameras on a linked ceiling keep the ground floor as their schedule level).
Its tower is the scope box it stands in, named in Setup (Building 1 = T1).

No parameter is ever created. Works with IronPython 2.7 and CPython 3.
"""
from __future__ import division

from Autodesk.Revit.DB import (
    BuiltInCategory, BuiltInParameter, ElementId, FamilyInstance, FilteredElementCollector, Level,
    Options, Transaction,
)

from cctv.model import Camera, Idf, tower_at, type_code
from mirrortower.geometry import hull

VIEW_NAME = "CCTV Riser Diagram"
IDF_CATEGORIES = ("OST_ElectricalEquipment", "OST_DataDevices", "OST_CommunicationDevices",
                  "OST_SecurityDevices", "OST_TelephoneDevices", "OST_SpecialityEquipment",
                  "OST_GenericModel")


def id_int(element_id):
    try:
        return element_id.Value
    except AttributeError:
        return element_id.IntegerValue


def make_id(number):
    """ElementId of an int: Int64 since Revit 2024 (the Int32 form is gone
    in 2026), Int32 before."""
    try:
        from System import Int64
        return ElementId(Int64(number))
    except Exception:
        return ElementId(int(number))


def _text(element, bip):
    try:
        p = element.get_Parameter(bip)
    except Exception:
        return u""
    if p is None or not p.HasValue:
        return u""
    try:
        return (p.AsString() or p.AsValueString() or u"").strip()
    except Exception:
        return u""


def _names(element):
    """(family, type) names."""
    try:
        family = element.Symbol.FamilyName or u""
    except Exception:
        family = u""
    try:
        p = element.Symbol.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
        name = (p.AsString() if p is not None else u"") or u""
    except Exception:
        name = u""
    return family, name


def _point(element):
    return getattr(getattr(element, "Location", None), "Point", None)


def levels(doc):
    return sorted(FilteredElementCollector(doc).OfClass(Level), key=lambda l: l.ProjectElevation)


def _height(doc, element):
    """Height of the element in the levels' frame (feet): its schedule
    level or level + its elevation from that level; else its point's Z."""
    for bip in (BuiltInParameter.INSTANCE_SCHEDULE_ONLY_LEVEL_PARAM,
                BuiltInParameter.FAMILY_LEVEL_PARAM):
        try:
            p = element.get_Parameter(bip)
            level = doc.GetElement(p.AsElementId()) if p is not None else None
        except Exception:
            level = None
        if isinstance(level, Level):
            off = element.get_Parameter(BuiltInParameter.INSTANCE_ELEVATION_PARAM)
            if off is None:
                off = element.get_Parameter(BuiltInParameter.INSTANCE_FREE_HOST_OFFSET_PARAM)
            return level.ProjectElevation + (off.AsDouble() if off is not None else 0.0)
    level = doc.GetElement(element.LevelId) if element.LevelId is not None else None
    if isinstance(level, Level):
        return level.ProjectElevation
    return _point(element).Z


def floor_of(height, all_levels):
    """The level at or below `height` (lowest level when below all)."""
    below = [l for l in all_levels if l.ProjectElevation <= height + 0.05]
    return below[-1] if below else all_levels[0]


def scope_boxes(doc):
    """[(name, outline in plan)] of the model's scope boxes."""
    out = []
    for box in FilteredElementCollector(doc).OfCategory(
            BuiltInCategory.OST_VolumeOfInterest).WhereElementIsNotElementType():
        points = []
        try:
            for obj in box.get_Geometry(Options()):
                try:
                    for p in (obj.GetEndPoint(0), obj.GetEndPoint(1)):
                        points.append((p.X, p.Y))
                except Exception:
                    pass
        except Exception:
            pass
        if len(points) < 3:
            b = box.get_BoundingBox(None)
            if b is not None:
                points = [(b.Min.X, b.Min.Y), (b.Max.X, b.Min.Y), (b.Max.X, b.Max.Y),
                          (b.Min.X, b.Max.Y)]
        out.append((box.Name or u"(no name)", hull(points)))
    out.sort(key=lambda p: p[0].lower())
    return out


def is_camera(element, keywords):
    family, name = _names(element)
    text = (family + u" " + name).upper()
    return any(k in text for k in keywords)


class Model(object):
    """What CCTV Studio read."""

    def __init__(self):
        self.floors = []        # [(level name, elevation ft)] low to high
        self.cameras = []
        self.idfs = []
        self.boxes = []         # [(name, outline)]


def read(doc, codes, towers, keywords=(u"CCTV", u"CAMERA"), prefix=u"IDF"):
    model = Model()
    all_levels = levels(doc)
    if not all_levels:
        return model
    model.floors = [(l.Name, l.ProjectElevation) for l in all_levels]
    model.boxes = scope_boxes(doc)
    keywords = [k.strip().upper() for k in keywords if k.strip()]
    prefix = (prefix or u"IDF").strip().upper()
    seen = set()

    for element in FilteredElementCollector(doc).OfCategory(
            BuiltInCategory.OST_SecurityDevices).OfClass(FamilyInstance):
        p = _point(element)
        if element.SuperComponent is not None or p is None or not is_camera(element, keywords):
            continue
        family, name = _names(element)
        level = floor_of(_height(doc, element), all_levels)
        model.cameras.append(Camera(
            id_int(element.Id), name, type_code(name, codes), level.Name, level.ProjectElevation,
            p.X, p.Y, panel=_text(element, BuiltInParameter.RBS_ELEC_CIRCUIT_PANEL_PARAM),
            mark=_text(element, BuiltInParameter.ALL_MODEL_MARK),
            tower=tower_at(p.X, p.Y, model.boxes, towers), family=family))

    for cat in IDF_CATEGORIES:
        bic = getattr(BuiltInCategory, cat, None)
        if bic is None:
            continue
        for element in FilteredElementCollector(doc).OfCategory(bic).OfClass(FamilyInstance):
            p = _point(element)
            if element.SuperComponent is not None or p is None or id_int(element.Id) in seen:
                continue
            panel = _text(element, BuiltInParameter.RBS_ELEC_PANEL_NAME)
            mark = _text(element, BuiltInParameter.ALL_MODEL_MARK)
            family, type_name = _names(element)
            name = None
            for text in (panel, mark):
                if text.upper().startswith(prefix):
                    name = text
                    break
            if name is None and (family + type_name).upper().startswith(prefix) and \
                    (panel or mark):
                name = panel or mark
            if name is None or is_camera(element, keywords):
                continue
            seen.add(id_int(element.Id))
            level = floor_of(_height(doc, element), all_levels)
            model.idfs.append(Idf(name, level.Name, level.ProjectElevation, p.X, p.Y,
                                  tower_at(p.X, p.Y, model.boxes, towers), id_int(element.Id)))
    model.idfs.sort(key=lambda i: i.name)
    return model


def write_marks(doc, pairs):
    """Write each camera's IDF in its Mark: pairs [(camera id, IDF name)].
    Returns (written, refused)."""
    written, refused = 0, 0
    t = Transaction(doc, "CCTV: IDF to Mark")
    t.Start()
    try:
        for eid, name in pairs:
            element = doc.GetElement(make_id(eid))
            p = element.get_Parameter(BuiltInParameter.ALL_MODEL_MARK) if element else None
            if p is None or p.IsReadOnly:
                refused += 1
                continue
            p.Set(name)
            written += 1
        t.Commit()
    except Exception:
        t.RollBack()
        raise
    return written, refused


def _red_text_type(doc, size_mm):
    """'SLD <size>mm Arial Red': red text for the floor names (SLD... text
    is taken away on a redraw)."""
    from Autodesk.Revit.DB import ElementTypeGroup, TextNoteType
    name = u"SLD %smm Arial Red" % ((u"%.2f" % size_mm).rstrip(u"0").rstrip(u"."))
    for t in FilteredElementCollector(doc).OfClass(TextNoteType):
        p = t.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
        if p is not None and p.AsString() == name:
            return t
    base = doc.GetElement(doc.GetDefaultElementTypeId(ElementTypeGroup.TextNoteType))
    t = base.Duplicate(name)
    for bip, value in (("TEXT_SIZE", size_mm / 304.8), ("TEXT_FONT", u"Arial"),
                       ("TEXT_WIDTH_SCALE", 1.0), ("TEXT_BACKGROUND", 1),
                       ("TEXT_BOX_VISIBILITY", 0), ("LINE_COLOR", 255)):
        try:
            p = t.get_Parameter(getattr(BuiltInParameter, bip))
            if p is not None and not p.IsReadOnly:
                p.Set(value)
        except Exception:
            pass
    return t


def draw(doc, riser, new_view=False):
    """Draw the riser in 'CCTV Riser Diagram' (updated in place). Returns
    the view."""
    from Autodesk.Revit.DB import (HorizontalTextAlignment, TextNote, TextNoteOptions,
                                   VerticalTextAlignment, XYZ)
    from sld.revit_sld import render
    t = Transaction(doc, "CCTV Riser Diagram")
    t.Start()
    try:
        view = render(doc, riser.drawing, VIEW_NAME, new_view)
        types = {}
        for x, y, text, size, align in riser.red:
            if size not in types:
                types[size] = _red_text_type(doc, size).Id
            opts = TextNoteOptions(types[size])
            opts.HorizontalAlignment = (HorizontalTextAlignment.Right if align == "right"
                                        else HorizontalTextAlignment.Left)
            opts.VerticalAlignment = VerticalTextAlignment.Bottom
            width = min(max((len(text) * size * 0.9 + 4.0) / 304.8,
                            TextNote.GetMinimumAllowedWidth(doc, types[size])),
                        TextNote.GetMaximumAllowedWidth(doc, types[size]))
            TextNote.Create(doc, view.Id, XYZ(x / 304.8, y / 304.8, 0.0), width, text, opts)
        t.Commit()
    except Exception:
        t.RollBack()
        raise
    return view
