# -*- coding: utf-8 -*-
"""PanelPro button: opens the window with the Revit side as callbacks."""
from pyrevit import forms, revit

from circuitdesc import revit_desc
from circuitdesc import settings as desc_settings
from panelpro import revit_iso, revit_pp, settings

TITLE = "PanelPro"


def run():
    doc, uidoc = revit.doc, revit.uidoc
    if doc is None or doc.IsFamilyDocument:
        forms.alert("Open a project model to use PanelPro.", title=TITLE)
        return
    boards = revit_pp.boards(doc)
    if not boards:
        forms.alert("No board with power circuits in this model.", title=TITLE)
        return
    links = revit_desc.linked_models(doc)
    host = revit_desc.Model(doc)

    def models(values):
        return links + ([host] if values.get("host_spaces") else [])

    def read(board, boxes, types, values):
        return revit_pp.read(board, boxes, types, values, models(values))

    def save_values(values):
        desc_settings.save(values)
        settings.save_ring_w(values.get("ring_w"))

    callbacks = {
        "boards": boards,
        "picked": revit_pp.chosen_keys(doc, uidoc),
        "read": read,
        "plan": revit_pp.plan,
        "write_fill": lambda work: revit_pp.write_fill(doc, work),
        "feeder": revit_pp.feeder_row,
        "write_feeders": lambda rows: revit_pp.write_feeders(doc, rows),
        "iso": revit_iso.read,
        "write_iso": lambda items: revit_iso.write(doc, items),
        "boxes": settings.boxes(),
        "save_boxes": settings.save_boxes,
        "types": settings.load_types(),
        "save_types": settings.save_load_types,
        "values": dict(desc_settings.load(), ring_w=settings.ring_w()),
        "save_values": save_values,
        "locks": settings.locks(doc),
        "save_locks": lambda names: settings.save_locks(doc, names),
    }
    text = u"%s\n%d boards, %d linked model%s" % (
        doc.Title, len(boards), len(links), u"" if len(links) == 1 else u"s")
    if not links:
        text += u" (Load Name needs the arch link)"
    from panelpro import window_ui
    window_ui.show_window(callbacks, text)
