# -*- coding: utf-8 -*-
"""Sizing tab: the feeder cable and breaker of a panel from its connected
load, by the office XLPE/SWA/PVC table of Power Studio's Auto Size
(sld.sizing). No Revit here.

Only SMDBs and DBs are sized; a main board (MDB, EMDB, MSB) takes its cable
from the transformer and is left alone, like in Power Studio.
"""
from __future__ import division

from sld import sizing
from sld.model import is_main_name, trim_number

OK, WARN, BAD, NONE = "ok", "warn", "bad", ""


def breaker_text(trip, frame):
    """'40AT/100AF' as Upstream_Protection_Rating_A holds it."""
    text = u"%sAT" % trim_number(trip, 1)
    return text + (u"/%sAF" % trim_number(frame, 1) if frame else u"")


def _same(a, b):
    return u"".join((a or u"").upper().split()) == u"".join((b or u"").upper().split())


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
        self.size, self.type = s.cable.feeder_fields()
        self.earth = trim_number(s.cable.earth_size, 1) if s.cable.earth_size else u""
        self.trip, self.frame, self.device = s.trip, s.frame, s.device
        self.breaker = breaker_text(s.trip, s.frame)
        if self.same:
            self.status, self.state = u"Same", OK
        elif locked:
            self.status, self.state = u"Locked: kept as it is", NONE
        else:
            self.status, self.state = u"Changes", WARN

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
