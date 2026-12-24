# -*- coding: utf-8 -*-
"""Rev Clouds: the Revit side (read the clouds and revisions, change them,
select them)."""
from revclouds.clouds import Cloud, Rev


def id_int(eid):
    try:
        return int(eid.Value)          # Revit 2024+
    except AttributeError:
        return int(eid.IntegerValue)


def _eid(n):
    from Autodesk.Revit.DB import ElementId
    try:
        return ElementId(int(n))
    except TypeError:
        from System import Int64
        return ElementId(Int64(int(n)))


def _text(element, bip):
    try:
        p = element.get_Parameter(bip)
        return (p.AsString() or u"") if p is not None else u""
    except Exception:
        return u""


def revisions(doc):
    """[Rev] in sequence order."""
    from Autodesk.Revit.DB import Revision
    out = []
    for rid in Revision.GetAllRevisionIds(doc):
        r = doc.GetElement(rid)
        if r is None:
            continue
        number = u""
        try:
            number = r.RevisionNumber or u""
        except Exception:
            pass
        out.append(Rev(id_int(rid), r.SequenceNumber, number, r.Description or u"",
                       r.RevisionDate or u"", r.Issued))
    return out


def _sheets_of_views(doc):
    """{view id int: [(sheet number, sheet name)]} from the viewports and
    schedule instances on the sheets."""
    from Autodesk.Revit.DB import FilteredElementCollector, ViewSheet
    out = {}
    for sheet in FilteredElementCollector(doc).OfClass(ViewSheet):
        here = (sheet.SheetNumber, sheet.Name)
        try:
            ids = sheet.GetAllPlacedViews()
        except Exception:
            ids = []
        for vid in ids:
            out.setdefault(id_int(vid), []).append(here)
    return out


def clouds(doc):
    """[Cloud] of every revision cloud in the model."""
    from Autodesk.Revit.DB import (BuiltInParameter, ElementId, FilteredElementCollector,
                                   RevisionCloud, ViewSheet)
    placed = _sheets_of_views(doc)
    views = {}
    out = []
    for rc in FilteredElementCollector(doc).OfClass(RevisionCloud):
        vid = rc.OwnerViewId
        key = id_int(vid)
        if key not in views:
            view = doc.GetElement(vid)
            is_sheet = isinstance(view, ViewSheet)
            if view is None:
                views[key] = (u"?", False, [])
            elif is_sheet:
                views[key] = (u"%s - %s" % (view.SheetNumber, view.Name), True,
                              [(view.SheetNumber, view.Name)])
            else:
                views[key] = (view.Name, False, placed.get(key, []))
        name, is_sheet, sheets = views[key]
        grouped = False
        try:
            grouped = rc.GroupId is not None and rc.GroupId != ElementId.InvalidElementId
        except Exception:
            pass
        out.append(Cloud(id_int(rc.Id), id_int(rc.RevisionId), key, name, is_sheet, sheets,
                         _text(rc, BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS),
                         _text(rc, BuiltInParameter.ALL_MODEL_MARK), grouped))
    return out


def active(uidoc):
    """(active view key, its sheet number or None)."""
    from Autodesk.Revit.DB import ViewSheet
    view = uidoc.ActiveView
    if view is None:
        return None, None
    return id_int(view.Id), (view.SheetNumber if isinstance(view, ViewSheet) else None)


def selected(uidoc):
    return set(id_int(i) for i in uidoc.Selection.GetElementIds())


def apply(doc, changes, unlock_keys, progress=None):
    """Change the clouds; returns (done [Change], failed [(Change, why)]).
    Issued revisions in `unlock_keys` lose their 'Issued' tick for the
    change and get it back before the transaction ends. One undo."""
    from Autodesk.Revit.DB import BuiltInParameter, Transaction
    done, failed = [], []
    t = Transaction(doc, "Change Revision Clouds")
    t.Start()
    unlocked = []
    try:
        for key in unlock_keys:
            r = doc.GetElement(_eid(key))
            if r is not None and r.Issued:
                r.Issued = False
                unlocked.append(r)
        n = len(changes)
        for i, ch in enumerate(changes):
            if progress is not None and i % 25 == 0:
                progress(i, n)
            rc = doc.GetElement(_eid(ch.cloud.key))
            if rc is None:
                failed.append((ch, u"cloud not found"))
                continue
            try:
                if ch.rev_key != ch.cloud.rev_key:
                    rc.RevisionId = _eid(ch.rev_key)
                for value, bip in ((ch.comments, BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS),
                                   (ch.mark, BuiltInParameter.ALL_MODEL_MARK)):
                    if value is None:
                        continue
                    p = rc.get_Parameter(bip)
                    if p is not None and not p.IsReadOnly:
                        p.Set(value)
                done.append(ch)
            except Exception as error:
                failed.append((ch, u"%s" % error))
        for r in unlocked:
            r.Issued = True
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return done, failed


def show(uidoc, keys):
    """Select the clouds in Revit (and show the first one)."""
    from System.Collections.Generic import List
    from Autodesk.Revit.DB import ElementId
    ids = List[ElementId]()
    for k in keys:
        ids.Add(_eid(k))
    uidoc.Selection.SetElementIds(ids)
    try:
        if ids.Count:
            uidoc.ShowElements(ids)
    except Exception:
        pass
    return ids.Count

