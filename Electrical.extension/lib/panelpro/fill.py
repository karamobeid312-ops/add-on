# -*- coding: utf-8 -*-
"""Fill tab: what PanelPro writes on the circuits of the ticked panels,
from the Circuit Description rules (circuitdesc) and the ticked boxes.
No Revit here.

Boxes:
  name     Load Name = the room "number name" of its fixtures (arch link)
  loads    Load1-6 Type / Nos / W per unit
  df       the D.F of its load type (Setup)
  wiring   MCB, wire / earth size, wire rating, wire type, circuit type
           (office standard of lighting and power circuits)
  layout   spares (10 %), spaces and board size; with
  rcd      RCD sections (lighting + FCU on 100 mA, power on 30 mA)
  balance  phase balancing of three phase boards
"""
from __future__ import division

from circuitdesc import describe
from circuitdesc.describe import DF, WIRING

NAME, LOADS, DFS, WIRES, LAYOUT, RCD, BALANCE = (
    "name", "loads", "df", "wiring", "layout", "rcd", "balance")
BOXES = (NAME, LOADS, DFS, WIRES, LAYOUT, RCD, BALANCE)
DEFAULT_BOXES = {NAME: True, LOADS: True, DFS: True, WIRES: True,
                 LAYOUT: False, RCD: True, BALANCE: True}


def boxes_text(boxes):
    return u",".join(b for b in BOXES if boxes.get(b))


def boxes_from(text):
    if not text:
        return dict(DEFAULT_BOXES)
    on = set((text or u"").split(u","))
    return dict((b, b in on) for b in BOXES)


def apply(circuit, boxes, load_type):
    """Set what `circuit` (a circuitdesc.describe.Circuit) gets with these
    boxes: only the ticked parts change, the rest stays as it is in Revit.
    `load_type` is its loadtypes.LoadType (None when nothing is on it)."""
    circuit.load_type = load_type
    circuit.name_box = bool(boxes.get(NAME))
    if not boxes.get(NAME):
        circuit.new = circuit.old
    if not boxes.get(LOADS):
        circuit.loads = list(circuit.old_loads)
    wiring = dict(circuit.old_wiring)
    if boxes.get(WIRES) and circuit.kind in WIRING and not circuit.feeder:
        for name, value in WIRING[circuit.kind]:
            if name != DF and name in wiring:
                wiring[name] = value
    if boxes.get(DFS) and load_type is not None and DF in wiring and not circuit.feeder \
            and circuit.kind:
        wiring[DF] = load_type.df
    circuit.wiring = wiring
    return circuit


def mcb(circuit):
    return circuit.wiring.get(describe.MCB) or circuit.old_wiring.get(describe.MCB) or u""


def df(circuit):
    return circuit.wiring.get(DF) or u""


def changes(circuit):
    """What changes on the circuit, for the preview and the results."""
    parts = []
    if circuit.new != circuit.old:
        parts.append(u"name")
    if circuit.loads_changed:
        parts.append(u"loads")
    if circuit.wiring.get(DF) != circuit.old_wiring.get(DF):
        parts.append(u"D.F %s" % (circuit.wiring.get(DF) or u""))
    if any(circuit.wiring.get(n) != circuit.old_wiring.get(n)
           for n in circuit.wiring if n != DF):
        parts.append(u"wiring")
    return parts


def status(circuit):
    """(text, state) of a circuit in the preview."""
    if circuit.feeder:
        return u"Feeds a board: kept", ""
    if not circuit.labels:
        return u"Nothing connected", ""
    parts = changes(circuit)
    if parts:
        return u"Changes: " + u", ".join(parts), "warn"
    if circuit.found or not getattr(circuit, "name_box", True):
        return u"Same", "ok"
    return u"No room found: name kept", "warn"
