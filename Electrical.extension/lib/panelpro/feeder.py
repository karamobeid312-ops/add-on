# -*- coding: utf-8 -*-
"""Sizing tab: the feeder cable and breaker of a panel from its connected
load, by the office XLPE/SWA/PVC table of Power Studio's Auto Size
(sld.sizing). No Revit here.

Only SMDBs and DBs are sized; a main board (MDB, EMDB, MSB) takes its cable
from the transformer and is left alone, like in Power Studio.
"""
from __future__ import division

from sld import sizing
from sld.cablespec import CableSpec
from sld.model import is_main_name, trim_number

OK, WARN, BAD, NONE = "ok", "warn", "bad", ""


def breaker_text(trip, frame):
    """'40AT/100AF' as Upstream_Protection_Rating_A holds it."""
    text = u"%sAT" % trim_number(trip, 1)
    return text + (u"/%sAF" % trim_number(frame, 1) if frame else u"")


def _same(a, b):
    return u"".join((a or u"").upper().split()) == u"".join((b or u"").upper().split())


# what can be picked by hand on the Sizing tab
TRIPS = (16, 20, 25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 225, 250, 300, 350, 400, 500,
         630, 800, 1000, 1250, 1600, 2000)
CABLES = [(1, size) for size in (4, 6, 10, 16, 25, 35, 50, 70, 95, 120, 150, 185, 240, 300)] + \
    [(2, 150), (2, 185), (2, 240), (2, 300), (3, 240), (3, 300), (4, 240), (4, 300)]


def cable_spec(runs, size):
    return CableSpec(cores=4, size=size, runs=runs, material="CU", insulation="XLPE",
                     armour="SWA", sheath="PVC", earth_size=sizing.earth_size(size))


def cable_options():
    """Feeder_Size texts to pick from: '(4X10)mm² +(1X10)mm²' ..."""
    return [cable_spec(r, s).feeder_fields()[0] for r, s in CABLES]


def breaker_option(trip):
    frame, device = sizing.breaker_for(trip)
    return u"%s %s" % (breaker_text(trip, frame), device)


def breaker_options():
    return [breaker_option(t) for t in TRIPS]


class FeederRow(object):
    """One panel on the Sizing tab."""

    def __init__(self, key, panel, kw, now_size=u"", now_type=u"", now_breaker=u"",
                 now_device=u"", locked=False, fed_from=u""):
        self.key = key
        self.panel = panel
        self.kw = kw
        self.fed_from = fed_from or u""
        self.now_size, self.now_type = now_size or u"", now_type or u""
        self.now_breaker, self.now_device = now_breaker or u"", now_device or u""
        self.locked = locked
        self.sizing = None
        self.size = self.type = self.earth = self.breaker = self.device = u""
        self.trip = self.frame = None
        self.manual = False
        self._cable = None
        if is_main_name(panel):
            self.status, self.state = u"Main board: fed from the transformer", NONE
            return
        s = sizing.size_for(kw)
        if s is None:
            if not kw:
                self.status, self.state = u"No connected load", BAD
            else:
                self.status, self.state = (u"%.1f kW: more than the table's %d kW" % (
                    kw, sizing.MAX_KW), BAD)
            return
        self.sizing = s
        self._cable = s.cable
        self.size, self.type = s.cable.feeder_fields()
        self.earth = trim_number(s.cable.earth_size, 1) if s.cable.earth_size else u""
        self.trip, self.frame, self.device = s.trip, s.frame, s.device
        self.breaker = breaker_text(s.trip, s.frame)
        if self.same:
            self.status, self.state = u"Same", OK
        elif locked:
            # shows what the panel has; nothing is written
            self.size, self.type = self.now_size, self.now_type
            self.breaker, self.device = self.now_breaker, self.now_device
            self.earth = u""
            self.sizing = self._cable = self.trip = self.frame = None
            self.status, self.state = u"Locked: kept as it is", NONE
        else:
            self.status, self.state = u"Changes", WARN

    def choose(self, cable=None, breaker=None):
        """Set the cable (a cable_options() text) and / or the breaker (a
        breaker_options() text) by hand. A row picked by hand is no longer
        locked: it is written as picked. Main boards are not sized here."""
        if not self.editable:
            return
        if cable in cable_options():
            runs, size = CABLES[cable_options().index(cable)]
            self._cable = cable_spec(runs, size)
            self.size, self.type = self._cable.feeder_fields()
            self.earth = trim_number(self._cable.earth_size, 1)
        if breaker in breaker_options():
            self.trip = TRIPS[breaker_options().index(breaker)]
            self.frame, self.device = sizing.breaker_for(self.trip)
            self.breaker = breaker_text(self.trip, self.frame)
        self.locked = False
        self.manual = True
        if self._cable is None or self.trip is None:
            self.sizing = None
            self.status, self.state = u"Pick both cable and breaker", WARN
            return
        self.sizing = sizing.Sizing(self.kw, self._cable, self.trip, self.frame, self.device)
        if self.same:
            self.status, self.state = u"Same", OK
        else:
            self.status, self.state = u"Picked by hand", WARN

    def mark_written(self):
        """Revit now has this row's cable and breaker (one picked by hand is
        locked, so Refresh keeps it)."""
        self.now_size, self.now_type = self.size, self.type
        self.now_breaker, self.now_device = self.breaker, self.device
        self.locked = self.locked or self.manual
        self.status, self.state = u"Written", OK

    @property
    def editable(self):
        return not is_main_name(self.panel)

    def cable_choice(self):
        """This row's cable as it shows in the dropdown ('' when none)."""
        return self.size

    def breaker_choice(self):
        return u"%s %s" % (self.breaker, self.device) if self.breaker else u""

    @property
    def same(self):
        return (self.sizing is not None and _same(self.size, self.now_size) and
                _same(self.type, self.now_type) and _same(self.breaker, self.now_breaker) and
                _same(self.device, self.now_device))

    @property
    def can(self):
        """Something to write that is not locked."""
        return self.sizing is not None and not self.same and not self.locked

    @property
    def cable_text(self):
        return self.sizing.cable.text() if self.sizing is not None else u""

    def now_text(self):
        cable = u" ".join(p for p in (self.now_size, self.now_type) if p)
        breaker = u" ".join(p for p in (self.now_breaker, self.now_device) if p)
        return u"  |  ".join(p for p in (cable, breaker) if p) or u"(empty)"

    def new_text(self):
        if self.sizing is None:
            return u""
        return u"%s %s  |  %s %s" % (self.size, self.type, self.breaker, self.device)
