# -*- coding: utf-8 -*-
"""Entry point of Security > CCTV Studio."""
from pyrevit import forms, revit, script

from cctv import model as m
from cctv import revit_cctv
from cctv.riser import Texts
from cctv.window_ui import CctvWindow

SECTION = "CCTVStudio"
TEXT_FIELDS = ("security", "server", "telephone", "note", "link", "server_room",
               "telephone_room")


def _get(name, default):
    try:
        value = script.get_config(SECTION).get_option(name, default)
        return value if value is not None else default
    except Exception:
        return default


def _keep(values):
    try:
        cfg = script.get_config(SECTION)
        for k, v in values.items():
            setattr(cfg, k, v)
        script.save_config()
    except Exception:
        pass


def _flag(value, default):
    if value in (None, u""):
        return default
    return value not in (False, u"False", u"false", 0, u"0")


def _key(doc):
    """Settings that belong to one model (towers, rack floor) are kept under
    its file name."""
    import re
    name = (doc.PathName or doc.Title or u"model").replace(u"\\", u"/").split(u"/")[-1]
    return re.sub(u"[^A-Za-z0-9]+", u"_", name)[:40]


def load_state(doc):
    key = _key(doc)
    texts = Texts()
    for name in TEXT_FIELDS:
        saved = _get(u"text_" + name, None)
        if saved is not None:
            setattr(texts, name, saved.replace(u"\\n", u"\n"))
    texts.other_racks = _flag(_get(u"other_racks", None), True)
    return {
        "codes": m.parse_codes(_get(u"codes", u"")) if _get(u"codes", u"") else
        list(m.DEFAULT_CODES),
        "keywords": [k for k in _get(u"keywords", u"CCTV,CAMERA").split(u",") if k.strip()],
        "prefix": _get(u"prefix", u"IDF"),
        "towers": m.parse_towers(_get(u"towers_" + key, u"")),
        "texts": texts,
        "per_camera": _flag(_get(u"per_camera", None), False),
        "rack_floor": _get(u"rack_floor_" + key, u""),
    }


def run():
    doc = revit.doc
    uidoc = revit.uidoc
    key = _key(doc)
    state = load_state(doc)

    def read(st):
        return revit_cctv.read(doc, st["codes"], st["towers"], st["keywords"], st["prefix"])

    def select(ids):
        from Autodesk.Revit.DB import ElementId
        from System.Collections.Generic import List
        found = List[ElementId]()
        for i in ids:
            eid = revit_cctv.make_id(i)
            if doc.GetElement(eid) is not None:
                found.Add(eid)
        uidoc.Selection.SetElementIds(found)
        return found.Count

    def export(cameras, codes):
        from cctv.excel import workbook
        name = (doc.Title or u"Model").replace(u".rvt", u"")
        path = forms.save_file(file_ext="xlsx", default_name=u"%s CCTV count.xlsx" % name)
        if not path:
            return None
        workbook(cameras, codes, u"%s - CCTV camera count" % name).save(path)
        return path

    def draw(riser):
        view = revit_cctv.draw(doc, riser)
        return view.Name

    def keep(values):
        out = {}
        for k, v in values.items():
            out[(k + u"_" + key) if k == u"rack_floor" else k] = v
        _keep(out)

    def keep_setup(st):
        values = {u"codes": m.codes_text(st["codes"]), u"keywords": u",".join(st["keywords"]),
                  u"prefix": st["prefix"], u"towers_" + key: m.towers_text(st["towers"]),
                  u"other_racks": bool(st["texts"].other_racks)}
        for name in TEXT_FIELDS:
            values[u"text_" + name] = (getattr(st["texts"], name) or u"").replace(u"\n", u"\\n")
        _keep(values)

    callbacks = {
        "read": read, "select": select, "export": export, "draw": draw, "keep": keep,
        "keep_setup": keep_setup, "write_marks": lambda pairs: revit_cctv.write_marks(doc, pairs),
        "model_text": doc.Title,
    }
    CctvWindow(callbacks, state).show()
