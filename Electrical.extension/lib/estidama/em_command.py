# -*- coding: utf-8 -*-
"""Entry point of Estidama > EM Schedule."""
from pyrevit import forms, revit

from estidama import revit_em, revit_lpd, settings, store
from estidama.em_ui import EmWindow


def run():
    doc = revit.doc
    uidoc = revit.uidoc
    model = store.model_key(doc)
    links = [name for name, _ in revit_lpd.links(doc)]
    state = {
        "setup": settings.em_setup(model),
        "link": settings.link(model, "em") or settings.link(model, "lpd"),
    }
    callbacks = {
        "links": links,
        "read": lambda link: revit_em.read(doc, link),
        "show": lambda keys: revit_em.show(uidoc, doc, keys),
        "save_file": lambda name: forms.save_file(file_ext="xlsx", default_name=name),
        "keep_link": lambda name: settings.save_link(model, "em", name),
        "keep_setup": lambda setup: settings.save_em_setup(model, setup),
        "model_text": doc.Title,
    }
    EmWindow(callbacks, state).show()
