# -*- coding: utf-8 -*-
"""Entry point of Lighting > Ceiling Sync."""
import re

from pyrevit import revit, script

from rcpsync import match as m
from rcpsync import revit_rcp
from rcpsync.window_ui import SyncWindow

SECTION = "CeilingSync"
DEFAULT_CATS = ("OST_FireAlarmDevices", "OST_CommunicationDevices", "OST_LightingFixtures",
                "OST_SecurityDevices", "OST_DataDevices")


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


def _key(text):
    name = (text or u"model").replace(u"\\", u"/").split(u"/")[-1]
    return re.sub(u"[^A-Za-z0-9]+", u"_", name)[:40]


def _number(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def run():
    doc = revit.doc
    uidoc = revit.uidoc
    model = _key(doc.PathName or doc.Title)
    all_levels = revit_rcp.levels(doc)
    links = revit_rcp.links(doc)
    by_name = dict(links)
    cats = [c for c in (_get(u"cats", u"") or u"").split(u",") if c] or list(DEFAULT_CATS)
    state = {
        "cats": cats,
        "link": _get(u"link_" + model, u""),
        "radius": _number(_get(u"radius", 3000), 3000.0),
        "tolerance": _number(_get(u"tolerance", 10), 10.0),
        "height": _flag(_get(u"height", None), True),
        "turn": _flag(_get(u"turn", None), True),
    }

    def map_key(link):
        # the link's file name without its instance number
        return u"map_%s_%s" % (model, _key((link or u"").split(u" : ")[0]))

    def keep(values):
        out = {}
        for k, v in values.items():
            out[(u"link_" + model) if k == u"link" else k] = v
        _keep(out)

    def move(chosen, progress):
        return revit_rcp.apply_moves(doc, chosen, progress)

    callbacks = {
        "links": [name for name, _ in links],
        "levels": all_levels,
        "categories": list(revit_rcp.CATEGORIES),
        "read_host": lambda: revit_rcp.read_host(doc, all_levels),
        "read_arch": lambda name: revit_rcp.read_arch(by_name[name], all_levels)
        if name in by_name else [],
        "saved_map": lambda link: m.parse_map(_get(map_key(link), u"")),
        "keep_map": lambda link, targets: _keep({map_key(link): m.map_text(targets)
                                                 .replace(u"\n", u"\\n")}),
        "keep": keep,
        "move": move,
        "show": lambda keys: revit_rcp.show(uidoc, keys),
        "model_text": doc.Title,
    }
    SyncWindow(callbacks, state).show()
