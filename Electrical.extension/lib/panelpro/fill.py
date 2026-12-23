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


# a power circuit whose load is above the Setup's limit is a ring (office)
RING_WIRING = [(describe.MCB, u"32"), ("Circuit_Wire_Size_mm2", u"2X4"),
               ("Earth_Wire_Size_mm2", u"2X4"), ("Circuit_Wire_Rating", u"41.7(8.1)"),
               ("Circuit_Wire_Type", u"SINGLE CORE"), ("Circuit_Type", u"RING")]
RING_ABOVE_W = 1600.0


def ring_limit(value):
    """The ring limit in W from Setup text; the default when not a number."""
    try:
        number = float((u"%s" % value).replace(u",", u".").strip())
        return number if number > 0 else RING_ABOVE_W
    except (TypeError, ValueError):
        return RING_ABOVE_W


def is_ring(circuit, ring_above=RING_ABOVE_W):
    """A power circuit over the limit, feeding more than one load: a single
    load (one isolator, one socket) is never a ring (user, 2026-12-23)."""
    return circuit.kind == describe.POWER and len(circuit.labels or []) > 1 and \
        (getattr(circuit, "watts", None) or 0.0) > ring_above + 1e-6


def wiring_for(circuit, ring_above=RING_ABOVE_W):
    """[(parameter, value)] of the office wiring of the circuit."""
    if is_ring(circuit, ring_above):
        return RING_WIRING
    return [(n, v) for n, v in WIRING[circuit.kind] if n != DF]


def apply(circuit, boxes, load_type, ring_above=RING_ABOVE_W):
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
        for name, value in wiring_for(circuit, ring_above):
            if name in wiring:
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
