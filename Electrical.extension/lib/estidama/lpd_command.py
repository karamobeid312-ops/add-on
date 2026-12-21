# -*- coding: utf-8 -*-
"""Entry point of Estidama > LPD Studio."""
from pyrevit import forms, revit

from estidama import revit_lpd, settings, store
from estidama.lpd_ui import LpdWindow


def run():
    doc = revit.doc
    uidoc = revit.uidoc
    model = store.model_key(doc)
    links = revit_lpd.links(doc)
    by_name = dict(links)
    state = {
        "setup": settings.lpd_setup(model),
        "link": settings.link(model, "lpd"),
        "excluded": settings.excluded(model),
        "types": settings.chosen_types(model),
        "mults": settings.multipliers(model),
    }
    callbacks = {
        "links": [name for name, _ in links],
        "read_rooms": lambda name: revit_lpd.read_rooms(by_name[name]) if name in by_name else [],
        "read_lights": lambda: revit_lpd.read_lights(doc),
        "show": lambda keys: revit_lpd.show(uidoc, keys),
        "save_file": lambda name: forms.save_file(file_ext="xlsx", default_name=name),
        "keep_link": lambda name: settings.save_link(model, "lpd", name),
        "keep_excluded": lambda keys: settings.save_excluded(model, keys),
        "keep_types": lambda types: settings.save_chosen_types(model, types),
        "keep_mults": lambda values: settings.save_multipliers(model, values),
        "keep_setup": lambda setup: settings.save_lpd_setup(model, setup),
        "model_text": doc.Title,
    }
    LpdWindow(callbacks, state).show()
