# -*- coding: utf-8 -*-
"""Entry point of LOD > Rev Clouds."""
from pyrevit import revit, script

from revclouds import revit_clouds
from revclouds.window_ui import CloudsWindow

SECTION = "RevClouds"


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


def run():
    doc = revit.doc
    uidoc = revit.uidoc
    unlock = _get(u"unlock", True)
    state = {"scope": _get(u"scope", u""),
             "unlock": unlock not in (False, u"False", u"false", 0, u"0")}
    callbacks = {
        "read": lambda: (revit_clouds.clouds(doc), revit_clouds.revisions(doc)),
        "active": lambda: revit_clouds.active(uidoc),
        "selected": lambda: revit_clouds.selected(uidoc),
        "change": lambda chosen, unlock, progress: revit_clouds.apply(doc, chosen, unlock,
                                                                      progress),
        "show": lambda keys: revit_clouds.show(uidoc, keys),
        "keep": _keep,
        "model_text": doc.Title,
    }
    CloudsWindow(callbacks, state).show()
