# -*- coding: utf-8 -*-
"""PanelPro's Revit side: the boards, their circuits read and filled with the
Circuit Description rules, and their feeders sized and written like Power
Studio's Auto Size. Only parameters already in the model are written."""
from __future__ import division

from Autodesk.Revit.DB import BuiltInParameter, ElementId, SubTransaction, Transaction

from circuitdesc import revit_desc, revit_spares
from circuitdesc.describe import LIGHTING, ordered
from circuitdesc.spares import SECTION_30MA, SECTION_100MA
from panelpro import feeder, fill, loadtypes


class Board(object):
    """A board in the panel list."""

    def __init__(self, element, systems, level, elevation):
        self.element = element
        self.key = revit_desc.id_int(element.Id)
        self.name = revit_desc.panel_name(element)
        self.systems = systems
        self.level = level or u""
        self.elevation = elevation


def _level(doc, element, all_levels):
    """(name, elevation) of the board's floor: the level at or below its real
    height (schedule level + elevation from it, else its point), as CCTV
    Studio does, so boards hosted on a link face or with an odd Level still
    get their floor."""
    from cctv import revit_cctv
    if not all_levels:
        return u"", None
    try:
        level = revit_cctv.floor_of(revit_cctv._height(doc, element), all_levels)
        return level.Name, level.ProjectElevation
    except Exception:
        return u"", None


def boards(doc):
    """[Board] of every board with power circuits, by name."""
    from cctv import revit_cctv
    circuits = revit_desc.power_circuits(doc)
    all_levels = revit_cctv.levels(doc)
    out = []
    for board_id, systems in circuits.items():
        element = doc.GetElement(ElementId(board_id))
        if element is None:
            continue
        level, elevation = _level(doc, element, all_levels)
        out.append(Board(element, systems, level, elevation))
    return sorted(out, key=lambda b: revit_desc_natural(b.name))


def revit_desc_natural(text):
    import re
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text or u"")]


def chosen_keys(doc, uidoc):
    """Boards picked before PanelPro was opened (selection or open schedule)."""
    try:
        return set(revit_desc.id_int(b.Id) for b in revit_desc.chosen_boards(doc, uidoc))
    except Exception:
        return set()


# ---------------------------------------------------------------- circuits

def _names(element):
    """Family name, type name and type comments of a fixture."""
    out = []
    symbol = revit_desc._symbol(element)
    if symbol is None:
        return out
    try:
        out.append(symbol.Family.Name)
    except Exception:
        pass
    try:
        out.append(symbol.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM).AsString())
    except Exception:
        pass
    out.append(revit_desc._bip_text(symbol, "ALL_MODEL_TYPE_COMMENTS"))
    return [n for n in out if n]


def load_type(circuit, types):
    if circuit.feeder or not circuit.kind:
        return None
    names = []
    for element in circuit.ref.Elements:
        if element is not None:
            names += _names(element)
    classes = []
    for attr in ("LoadClassificationAbbreviations", "LoadClassifications"):
        try:
            classes.append(getattr(circuit.ref, attr) or u"")
        except Exception:
            pass
    return loadtypes.classify(types, circuit.kind == LIGHTING, names, classes)


def read(board, boxes, types, values, models, progress=None):
    """[Circuit] of a board with what the ticked boxes give it. Rooms are
    only looked up when Load Name is ticked (it is the slow part).
    progress(done, total) is called before each circuit."""
    found = revit_desc.read(board.element, board.systems,
                            models if boxes.get(fill.NAME) else [], values, progress)
    for c in found:
        fill.apply(c, boxes, load_type(c, types), fill.ring_limit(values.get("ring_w")))
    return ordered(found)


def is_site(circuit):
    """A circuit for the site (outside): SITE in its Load Name."""
    import re
    for name in (getattr(circuit, "new", None), getattr(circuit, "old", None)):
        if name and re.search(r"\bSITE\b", u"%s" % name, re.I):
            return True
    return False


def section(circuit):
    """Lighting, FCU and AC circuits on the 100 mA RCD, the rest on 30 mA
    (an AC load type goes with lighting: user, 2026-12-23)."""
    if circuit.kind == LIGHTING and is_site(circuit):
        return SECTION_30MA         # site (outdoor) lighting: 30 mA (user, 2026-12-23)
    if circuit.kind == LIGHTING or getattr(circuit, "fcu", False):
        return SECTION_100MA
    t = getattr(circuit, "load_type", None)
    if t is not None and (getattr(t, "name", u"") or u"").upper() == u"AC":
        return SECTION_100MA
    return SECTION_30MA


def plan(board, circuits, boxes):
    """The board's spares / spaces / RCD layout, None when unchanged."""
    if not boxes.get(fill.LAYOUT):
        return None
    info = dict((revit_desc.id_int(c.ref.Id), (section(c), c.watts or 0.0)) for c in circuits)
    try:
        p = revit_spares.plan(board.element, info, rcd=bool(boxes.get(fill.RCD)),
                              balance=bool(boxes.get(fill.BALANCE)))
    except Exception:
        return None
    return p if p is not None and p.changed else None


def write_fill(doc, work, progress=None):
    """Write [(board, circuits, plan)] in one undo step. Returns
    [(panel, what, result, state)] for the Results tab. progress(done,
    total, text) is called before each board and before Revit saves."""
    results = []
    t = Transaction(doc, "PanelPro: fill panel schedules")
    t.Start()
    try:
        for i, (board, circuits, board_plan) in enumerate(work):
            if progress is not None:
                progress(i, len(work), u"Writing %s (%d of %d)..." % (board.name, i + 1, len(work)))
            todo = [c for c in circuits if fill.changes(c)]
            failed = dict((id(c), e) for c, e in revit_desc.write(todo))
            for c in todo:
                what = u"%s  %s" % (c.number, c.new)
                if id(c) in failed:
                    results.append((board.name, what, u"Not written: %s" % failed[id(c)], "bad"))
                else:
                    results.append((board.name, what, u", ".join(fill.changes(c)), "ok"))
            if board_plan is None:
                continue
            lighting = all(c.kind == LIGHTING for c in circuits
                           if section(c) == SECTION_100MA)
            sub = SubTransaction(doc)       # a board that fails is left as it was
            sub.Start()
            try:
                revit_spares.apply(board_plan, {SECTION_100MA: 16.0 if lighting else 20.0,
                                                SECTION_30MA: 20.0})
                sub.Commit()
                results.append((board.name, u"Board", board_plan.text(), "ok"))
            except Exception as error:
                sub.RollBack()
                results.append((board.name, u"Board", u"Not changed: %s" % error, "bad"))
                continue
            sub = SubTransaction(doc)       # isolator / RCD cells over the new rows
            sub.Start()
            try:
                from panelpro import revit_iso
                done = revit_iso.rewrite(doc, board)
                sub.Commit()
                if done is not None:
                    results.append((board.name, u"RCD labels", done[0], done[1]))
            except Exception as error:
                sub.RollBack()
                results.append((board.name, u"RCD labels",
                                u"Not written again: %s (run the RCD labels tab on it)" % error,
                                "bad"))
        if progress is not None:
            progress(len(work), len(work), u"Saving the changes in Revit...")
        t.Commit()
    except Exception:
        t.RollBack()
        raise
    return results


# ---------------------------------------------------------------- feeders

def _text(element, name):
    try:
        return revit_desc.text_of(element.LookupParameter(name))
    except Exception:
        return u""


def _systems_of(element):
    try:
        return list(element.MEPModel.GetElectricalSystems())
    except Exception:
        pass
    try:
        return list(element.MEPModel.ElectricalSystems or [])
    except Exception:
        return []


def feeding_circuit(element):
    """The circuit feeding the board (from another board), None if none."""
    own = revit_desc.id_int(element.Id)
    for system in _systems_of(element):
        try:
            base = system.BaseEquipment
            if base is not None and revit_desc.id_int(base.Id) != own:
                return system
        except Exception:
            continue
    return None


def connected_kw(element):
    from sld import revit_sld
    try:
        return revit_sld._panel_loads(element)[0]
    except Exception:
        return None


def feeder_row(board, locked):
    from vdrop import revit_vd
    e = board.element
    circuit = feeding_circuit(e)
    fed_from = u""
    if circuit is not None:
        fed_from = revit_desc.panel_name(circuit.BaseEquipment)
    fed_from = fed_from or _text(e, revit_vd.P_FED_BY)
    size_name, type_name = revit_vd.P_FEEDER_CABLE
    rating_name, device_name = revit_vd.P_UPSTREAM
    row = feeder.FeederRow(board.key, board.name, connected_kw(e), _text(e, size_name),
                           _text(e, type_name), _text(e, rating_name), _text(e, device_name),
                           locked, fed_from)
    row.element = e
    row.circuit = circuit
    return row


def write_feeders(doc, rows):
    """Write the cable and breaker of each row in one undo step (Power
    Studio's Save does it: Feeder_Size / Feeder_Type and
    Upstream_Protection_Rating_A / _Type on the panel). Returns
    [(panel, what, result, state)]."""
    from sld.editor import Change
    from sld import revit_edit
    changes = []
    for row in rows:
        circuit_id = row.circuit.UniqueId if getattr(row, "circuit", None) is not None else None
        changes.append(Change("breaker", row.element.UniqueId, circuit_id, trip=row.trip,
                              frame=row.frame, device=row.device))
        changes.append(Change("cable", row.element.UniqueId, circuit_id, text=row.cable_text))
    written, skipped, _ = revit_edit.save(doc, changes)
    results = []
    for row in rows:
        names = set(n for n in (row.panel, _element_name(row.element)) if n)
        mine = [s for s in skipped if any(s.startswith(n + u":") for n in names)]
        if mine:
            results.append((row.panel, u"Feeder", u"; ".join(mine), "bad"))
        else:
            results.append((row.panel, u"Feeder", row.new_text(), "ok"))
    return results


def _element_name(element):
    try:
        return element.Name
    except Exception:
        return u""
