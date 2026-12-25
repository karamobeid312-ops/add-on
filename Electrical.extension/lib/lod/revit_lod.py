# -*- coding: utf-8 -*-
"""Revit side of the LOD tools: reading the sheets, writing their names and
parameters, creating sheets and switching their key plans."""
from Autodesk.Revit.DB import (
    BuiltInCategory, ElementId, FamilyInstance, FamilySymbol, FilteredElementCollector,
    StorageType, Transaction, ViewSheet,
)

from lod.compare import Sheet


def id_int(element_id):
    try:
        return element_id.Value             # Revit 2024+
    except AttributeError:
        return element_id.IntegerValue


# ------------------------------------------------------------ parameters

def param_text(element, name):
    """Text of the parameter `name`, '' when empty, None when the element
    does not have it."""
    if not name:
        return None
    p = element.LookupParameter(name)
    if p is None:
        return None
    if p.StorageType == StorageType.String:
        return p.AsString() or u""
    if p.StorageType == StorageType.Integer:
        return u"%d" % p.AsInteger() if p.HasValue else u""
    return p.AsValueString() or u""


def set_param(element, name, value):
    """Set the parameter `name`. Returns None when done, else why not."""
    p = element.LookupParameter(name)
    if p is None:
        return "no parameter"
    if p.IsReadOnly:
        return "read-only"
    try:
        if p.StorageType == StorageType.String:
            p.Set(u"%s" % value)
        elif p.StorageType == StorageType.Integer:
            if isinstance(value, bool):
                p.Set(1 if value else 0)
            else:
                p.Set(int(u"%s" % value))
        elif p.StorageType == StorageType.Double:
            p.SetValueString(u"%s" % value)
        else:
            return "not a text, number or Yes/No parameter"
    except Exception as error:
        return u"%s" % error
    return None


# ------------------------------------------------------------ sheets

def sheets(doc, rev_param=u"", area_param=u""):
    """[Sheet] of the model, placeholders too."""
    found = []
    for s in FilteredElementCollector(doc).OfClass(ViewSheet):
        if s.IsTemplate:
            continue
        found.append(Sheet(s.Id, s.SheetNumber, s.Name,
                           rev=param_text(s, rev_param), area=param_text(s, area_param),
                           placeholder=s.IsPlaceholder))
    return found


def title_blocks(doc):
    """{'Family : Type': type id} of the title block types."""
    found = {}
    for t in (FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_TitleBlocks)
              .WhereElementIsElementType()):
        if isinstance(t, FamilySymbol):
            found[u"%s : %s" % (t.FamilyName, _name(t))] = t.Id
    return found


def _name(element):
    try:
        return element.Name
    except Exception:
        from Autodesk.Revit.DB import Element
        return Element.Name.GetValue(element)


def create_sheets(doc, items, title_block_id, rev_param=u"", area_param=u"", keyplan=None):
    """Create a sheet for each (number, name, rev, area).

    keyplan: function(sheet name) -> [(parameter, value)], or None.
    Returns ([(number, sheet id)], [(number, why it failed)], [notes]).
    """
    made, failed, notes = [], [], []
    t = Transaction(doc, "Create Sheets from LOD")
    t.Start()
    try:
        for number, name, rev, area in items:
            sheet = None
            try:
                sheet = ViewSheet.Create(doc, title_block_id)
                sheet.SheetNumber = number
                sheet.Name = name
            except Exception as error:
                failed.append((number, u"%s" % error))
                try:
                    if sheet is not None and sheet.IsValidObject:
                        doc.Delete(sheet.Id)
                except Exception:
                    pass
                sheet = None
                continue
            if rev_param and rev:
                why = set_param(sheet, rev_param, rev)
                if why:
                    notes.append((number, rev_param, why))
            if area_param and area:
                why = set_param(sheet, area_param, area)
                if why:
                    notes.append((number, area_param, why))
            made.append((number, sheet.Id))
        if keyplan is not None and made:
            doc.Regenerate()
            for number, sheet_id in made:
                sheet = doc.GetElement(sheet_id)
                for _, param, why in apply_keyplan(doc, sheet, keyplan(sheet.Name)):
                    notes.append((number, param, why))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return made, failed, notes


def apply_changes(doc, changes, rev_param=u"", area_param=u""):
    """Write Compare's changes to the sheets. Returns [(change, why it failed)]."""
    from lod.compare import Change
    failed = []
    t = Transaction(doc, "Sync Sheets with LOD")
    t.Start()
    try:
        for c in changes:
            sheet = doc.GetElement(c.sheet.key)
            try:
                if c.field == Change.NAME:
                    sheet.Name = c.new
                    why = None
                elif c.field == Change.REV:
                    why = set_param(sheet, rev_param, c.new)
                else:
                    why = set_param(sheet, area_param, c.new)
            except Exception as error:
                why = u"%s" % error
            if why:
                failed.append((c, why))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return failed


# ------------------------------------------------------------ key plan

def holders(doc, sheet):
    """Family instances on the sheet that can carry key plan parameters:
    the title block first, then key plan or other annotation families."""
    found = list(FilteredElementCollector(doc, sheet.Id).OfClass(FamilyInstance))
    tb = id_int(ElementId(BuiltInCategory.OST_TitleBlocks))

    def rank(e):
        return 0 if e.Category is not None and id_int(e.Category.Id) == tb else 1
    return sorted(found, key=rank)


def apply_keyplan(doc, sheet, values):
    """Set the key plan parameters on the sheet's title block / key plan
    family (or the sheet itself). Returns [(sheet, parameter, why not set)]."""
    found = holders(doc, sheet) + [sheet]
    problems = []
    for name, value in values:
        targets = [e for e in found if e.LookupParameter(name) is not None]
        if not targets:
            problems.append((sheet, name, "not on the title block or key plan"))
            continue
        why = None
        for e in targets:
            why = set_param(e, name, value)
            if why is None:
                break
        if why:
            problems.append((sheet, name, why))
    return problems


def switch_keyplans(doc, sheet_list, keyplan):
    """Apply the key plan rules to each sheet in one transaction.
    Returns (number of sheets done, [(sheet, parameter, why not set)])."""
    problems = []
    t = Transaction(doc, "Set Key Plans from Sheet Names")
    t.Start()
    try:
        for sheet in sheet_list:
            problems.extend(apply_keyplan(doc, sheet, keyplan(sheet.Name)))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return len(sheet_list), problems


def parameters_on(doc, sheet):
    """[(element label, parameter, kind, value, read-only)] of the title block
    and other families on the sheet, to find the key plan parameter names."""
    rows = []
    for e in holders(doc, sheet):
        label = u"%s : %s" % (e.Symbol.FamilyName, _name(e.Symbol)) if e.Symbol else _name(e)
        for p in e.Parameters:
            d = p.Definition
            if p.StorageType == StorageType.Integer:
                yes_no = _is_yes_no(p)
                kind = u"Yes/No" if yes_no else u"Integer"
            elif p.StorageType == StorageType.String:
                kind = u"Text"
            else:
                continue
            rows.append((label, d.Name, kind, param_text(e, d.Name), p.IsReadOnly))
    rows.sort(key=lambda r: (r[0], r[2] != u"Yes/No", r[1].lower()))
    return rows


def _is_yes_no(p):
    """True for a Yes/No parameter, on every Revit version and Python engine
    (ForgeTypeId '==' is not reliable under every engine, so the type id text
    is compared too; last resort: an integer whose value reads Yes / No)."""
    try:
        if p.StorageType != StorageType.Integer:
            return False
    except Exception:
        return False
    d = p.Definition
    try:
        from Autodesk.Revit.DB import SpecTypeId
        kind = d.GetDataType()
        yes_no = SpecTypeId.Boolean.YesNo
        try:
            if kind.Equals(yes_no):
                return True
        except Exception:
            pass
        if u"%s" % kind.TypeId and (u"%s" % kind.TypeId).split(u"-")[0] == \
                (u"%s" % yes_no.TypeId).split(u"-")[0]:
            return True
        if u"spec.bool" in (u"%s" % kind.TypeId).lower():
            return True
    except Exception:
        pass
    try:
        from Autodesk.Revit.DB import ParameterType
        if d.ParameterType == ParameterType.YesNo:
            return True
    except Exception:
        pass
    try:
        return (u"%s" % p.AsValueString()).strip().lower() in (u"yes", u"no")
    except Exception:
        return False


def _yes_no_names(element):
    names = []
    for p in element.Parameters:
        try:
            if _is_yes_no(p) and p.Definition.Name not in names:
                names.append(p.Definition.Name)
        except Exception:
            continue
    return names


def title_block_yes_no(doc, label=u""):
    """Names of the Yes/No parameters (instance and type) of every placed
    title block, together; [] when no title block is placed. `label`
    ('Family : Type') is kept for the callers."""
    placed = list(FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_TitleBlocks)
                  .WhereElementIsNotElementType())
    if not placed:
        return []

    def label_of(tb):
        try:
            return u"%s : %s" % (tb.Symbol.FamilyName, _name(tb.Symbol))
        except Exception:
            return u""

    def family_of(tb):
        try:
            return tb.Symbol.FamilyName
        except Exception:
            return u""

    family = label.split(u" : ")[0] if label else u""
    order = ([tb for tb in placed if label and label_of(tb) == label] +
             [tb for tb in placed if family and family_of(tb) == family] + placed)
    # every placed title block (a model can hold other types with fewer
    # Yes/No boxes): the names of all of them together, instance + type
    seen, names, symbols = set(), [], set()
    for tb in order:
        key = id_int(tb.Id)
        if key in seen:
            continue
        seen.add(key)
        names += [n for n in _yes_no_names(tb) if n not in names]
        try:
            sym = id_int(tb.Symbol.Id)
            if sym not in symbols:
                symbols.add(sym)
                names += [n for n in _yes_no_names(tb.Symbol) if n not in names]
        except Exception:
            pass
    return sorted(names, key=lambda n: n.lower())


def selected_sheets(doc, uidoc):
    found = []
    for i in uidoc.Selection.GetElementIds():
        e = doc.GetElement(i)
        if isinstance(e, ViewSheet):
            found.append(e)
    return found


def all_sheets(doc):
    return [s for s in FilteredElementCollector(doc).OfClass(ViewSheet)
            if not s.IsTemplate and not s.IsPlaceholder]


# ------------------------------------------------------------ views

def _placeable_views(doc):
    """[(view, name)] of the views that can go on a sheet: plans, ceiling
    plans, sections, elevations, 3D, drafting views and legends."""
    from Autodesk.Revit.DB import View, ViewType
    kinds = set([ViewType.FloorPlan, ViewType.CeilingPlan, ViewType.EngineeringPlan,
                 ViewType.AreaPlan, ViewType.Section, ViewType.Elevation,
                 ViewType.Detail, ViewType.ThreeD, ViewType.DraftingView,
                 ViewType.Legend])
    found = []
    for v in FilteredElementCollector(doc).OfClass(View):
        if v.IsTemplate or v.ViewType not in kinds:
            continue
        found.append((v, v.Name))
    return found


def views_on_sheets(doc):
    """{view id int: set(sheet id ints)} of the views placed on sheets."""
    from Autodesk.Revit.DB import Viewport
    on = {}
    for vp in FilteredElementCollector(doc).OfClass(Viewport):
        on.setdefault(id_int(vp.ViewId), set()).add(id_int(vp.SheetId))
    return on


def view_list(doc):
    """[(view id int, name, set(sheet id ints it is on))]."""
    on = views_on_sheets(doc)
    return [(id_int(v.Id), name, on.get(id_int(v.Id), set()))
            for v, name in _placeable_views(doc)]


def views_by_id(doc):
    """{view id int: view} of the views that can go on a sheet."""
    return dict((id_int(v.Id), v) for v, _ in _placeable_views(doc))


def _sheet_centre(doc, sheet):
    """Middle of the drawing area: the title block's box, else the sheet's."""
    from Autodesk.Revit.DB import XYZ
    for e in holders(doc, sheet):
        if e.Category is not None and id_int(e.Category.Id) == id_int(
                ElementId(BuiltInCategory.OST_TitleBlocks)):
            box = e.get_BoundingBox(sheet)
            if box is not None:
                return (box.Min + box.Max) / 2.0
    out = sheet.Outline
    return XYZ((out.Min.U + out.Max.U) / 2.0, (out.Min.V + out.Max.V) / 2.0, 0)


def place_views(doc, pairs):
    """Put each view on its sheet, in the middle of the title block.

    pairs: [(sheet, view)]. Returns ([(sheet, view)] placed,
    [(sheet, view, why not)]).
    """
    from Autodesk.Revit.DB import Viewport
    placed, failed = [], []
    t = Transaction(doc, "Place Views on Sheets")
    t.Start()
    try:
        for sheet, view in pairs:
            try:
                if not Viewport.CanAddViewToSheet(doc, sheet.Id, view.Id):
                    failed.append((sheet, view, "Revit cannot add it (already on a sheet?)"))
                    continue
                Viewport.Create(doc, sheet.Id, view.Id, _sheet_centre(doc, sheet))
                placed.append((sheet, view))
            except Exception as error:
                failed.append((sheet, view, u"%s" % error))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return placed, failed


# ------------------------------------------------------------ LOD Studio

def sheet_rows(doc):
    """[(sheet id int, number, name)] of the real sheets, by number."""
    return sorted(((id_int(s.Id), s.SheetNumber, s.Name) for s in all_sheets(doc)),
                  key=lambda r: r[1])


def view_rows(doc):
    """[(view id int, name, set(sheet id ints it is on), is a legend)]."""
    on = views_on_sheets(doc)
    return [(id_int(v.Id), name, on.get(id_int(v.Id), set()), u"%s" % v.ViewType == u"Legend")
            for v, name in _placeable_views(doc)]


def _value(p):
    if p.StorageType == StorageType.Integer:
        return p.AsInteger() == 1 if p.HasValue else False
    if p.StorageType == StorageType.String:
        return p.AsString() or u""
    return p.AsValueString() or u""


def keyplan_now(doc, parameters):
    """{sheet id int: {parameter: value now}} read from the title blocks."""
    found = {}
    for tb in (FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_TitleBlocks)
               .WhereElementIsNotElementType()):
        sid = id_int(tb.OwnerViewId)
        values = found.setdefault(sid, {})
        for name in parameters:
            p = tb.LookupParameter(name)
            if p is not None and name not in values:
                values[name] = _value(p)
    return found


def by_ids(doc, ids):
    """Elements of these id ints (one collector, no ElementId building)."""
    wanted = set(ids)
    from Autodesk.Revit.DB import View
    return dict((id_int(v.Id), v) for v in FilteredElementCollector(doc).OfClass(View)
                if id_int(v.Id) in wanted)


# ------------------------------------------------------------ Revit revisions

def revisions(doc):
    """[(revision id int, label)] in sequence order; label is
    'sequence  description  (date)' as in Sheet Issues/Revisions."""
    from Autodesk.Revit.DB import Revision
    found = []
    for rid in Revision.GetAllRevisionIds(doc):
        r = doc.GetElement(rid)
        parts = []
        for attr in ("SequenceNumber", "Description", "RevisionDate"):
            try:
                parts.append(u"%s" % (getattr(r, attr) or u""))
            except Exception:
                parts.append(u"")
        found.append((id_int(rid), u"%s  %s  (%s)" % tuple(parts)))
    return found


def sheet_revisions(doc):
    """{sheet number: set(revision id ints on it)}."""
    return dict((s.SheetNumber, set(id_int(i) for i in s.GetAllRevisionIds()))
                for s in all_sheets(doc))


def add_revisions(doc, pairs):
    """Put revisions on sheets, or take them off: pairs [(sheet number,
    revision id int)], a negative id taken off. Returns (done, [(sheet
    number, why)])."""
    from System.Collections.Generic import List
    by_number = dict((s.SheetNumber, s) for s in all_sheets(doc))
    from Autodesk.Revit.DB import Revision
    ids = dict((id_int(i), i) for i in Revision.GetAllRevisionIds(doc))
    added, failed = 0, []
    t = Transaction(doc, "Add Revisions from LOD")
    t.Start()
    try:
        for number, signed in pairs:
            sheet = by_number.get(number)
            rid = abs(signed)
            if sheet is None or rid not in ids:
                failed.append((number, u"sheet or revision not found"))
                continue
            try:
                extra = List[ElementId](sheet.GetAdditionalRevisionIds())
                if signed > 0 and ids[rid] not in extra:
                    extra.Add(ids[rid])
                    sheet.SetAdditionalRevisionIds(extra)
                elif signed < 0:
                    if ids[rid] in extra:
                        extra.Remove(ids[rid])
                        sheet.SetAdditionalRevisionIds(extra)
                    if ids[rid] in sheet.GetAllRevisionIds():
                        failed.append((number, u"a revision cloud on the sheet keeps %s"
                                       % doc.GetElement(ids[rid]).Description))
                        continue
                added += 1
            except Exception as error:
                failed.append((number, u"%s" % error))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return added, failed


# ------------------------------------------------------------ scope boxes

def scope_boxes(doc):
    """[(scope box id int, name)]."""
    return [(id_int(b.Id), b.Name) for b in
            FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_VolumeOfInterest)
            .WhereElementIsNotElementType()]


def plan_views(doc):
    """[(view id int, name, scope box id int or None)] of the plan views."""
    from Autodesk.Revit.DB import BuiltInParameter, View, ViewType
    kinds = set([ViewType.FloorPlan, ViewType.CeilingPlan, ViewType.EngineeringPlan,
                 ViewType.AreaPlan])
    found = []
    for v in FilteredElementCollector(doc).OfClass(View):
        if v.IsTemplate or v.ViewType not in kinds:
            continue
        p = v.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        now = None
        if p is not None:
            eid = p.AsElementId()
            if eid is not None and id_int(eid) > 0:
                now = id_int(eid)
        found.append((id_int(v.Id), v.Name, now))
    return found


def set_scope_boxes(doc, pairs):
    """pairs: [(view id int, scope box id int)]. Returns (done, [(view id, why)])."""
    from Autodesk.Revit.DB import BuiltInParameter
    boxes = dict((id_int(b.Id), b.Id) for b in
                 FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_VolumeOfInterest)
                 .WhereElementIsNotElementType())
    views = by_ids(doc, [v for v, _ in pairs])
    done, failed = 0, []
    t = Transaction(doc, "Set Scope Boxes from View Names")
    t.Start()
    try:
        for vid, bid in pairs:
            view = views.get(vid)
            if view is None or bid not in boxes:
                failed.append((vid, u"view or scope box not found"))
                continue
            p = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
            if p is None or p.IsReadOnly:
                failed.append((vid, u"scope box locked (view template?)"))
                continue
            try:
                p.Set(boxes[bid])
                done += 1
            except Exception as error:
                failed.append((vid, u"%s" % error))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return done, failed
