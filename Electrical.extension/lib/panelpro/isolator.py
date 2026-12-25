# -*- coding: utf-8 -*-
"""RCD labels tab (isolator and RCD cells): what goes in the INCOMER
RATING and BUSBAR SECTION / RCD columns of each panel schedule (no Revit
here).

The incomer column is one merged cell over the whole circuit table, with
the board's isolator ("63A, TP&N ISOLATOR"). The RCD column is one merged
cell per RCD section, over that section's rows ("63A, 3ph, 30mA"):
lighting + FCU circuits on the 100 mA RCD, the other circuits on 30 mA,
as PanelPro's layout puts them. A section runs from its first slot to the
slot before the next section; the last one runs to the end of the board,
spares and spaces included.

The isolator takes the main breaker's rating (Upstream_Protection_Rating_A,
"63AT/100AF" -> 63 A). Each RCD takes the main breaker's rating too,
rounded up to a standard RCCB, as in the office schedules (63A main ->
63A RCD); with no main breaker it is sized from the section's load.
"""
from __future__ import division

import math
import re

from circuitdesc.spares import SECTION_100MA, SECTION_30MA, SENSITIVITY

RCCB_SIZES = [25, 40, 63, 80, 100, 125]          # A
VOLTS_3PH, VOLTS_1PH = 400.0, 230.0
SECTION_NAME = {SECTION_100MA: u"Lighting + FCU", SECTION_30MA: u"Power"}

# words of the column headings in the schedule (any case)
INCOMER_WORDS = (u"INCOMER",)
RCD_WORDS = (u"RCD", u"BUSBAR")

OK, WARN, BAD = "ok", "warn", "bad"


def parse_amps(text):
    """The first number of a breaker text: '63AT/100AF' -> 63.0, 'MCCB 63A' -> 63.0."""
    found = re.search(r"(\d+(?:[.,]\d+)?)", u"%s" % (text or u""))
    if not found:
        return None
    value = float(found.group(1).replace(u",", u"."))
    return value if value > 0 else None


def amps_text(amps):
    return u"%g" % amps if amps is not None else u""


def rccb_amps(amps):
    """The smallest standard RCCB at or above `amps` (bigger ones kept)."""
    if amps is None:
        return None
    for size in RCCB_SIZES:
        if size >= amps - 1e-9:
            return size
    return int(math.ceil(amps))


def load_amps(load_va, three_phase=True):
    if three_phase:
        return (load_va or 0.0) / (math.sqrt(3) * VOLTS_3PH)
    return (load_va or 0.0) / VOLTS_1PH


def isolator_text(amps, three_phase=True):
    """'63A, TP&N ISOLATOR' (three phase) or '40A, DP ISOLATOR'."""
    if amps is None:
        return u""
    return u"%sA, %s ISOLATOR" % (amps_text(amps), u"TP&N" if three_phase else u"DP")


def rcd_text(amps, section, three_phase=True):
    """'63A, 3ph, 30mA'."""
    if amps is None:
        return u""
    return u"%sA, %s, %dmA" % (amps_text(amps), u"3ph" if three_phase else u"1ph",
                              SENSITIVITY[section])


class Block(object):
    """An RCD section of a board: slots first..last and the text of its cell."""

    def __init__(self, section, first, last, load_va=0.0, text=u""):
        self.section = section
        self.first = first
        self.last = last
        self.load_va = load_va
        self.text = text

    @property
    def name(self):
        return SECTION_NAME.get(self.section, u"Section %s" % self.section)

    def slots_text(self, labels=None):
        """'R1 - B4' with the board's slot labels, else 'slots 1-12'."""
        if labels:
            return u"%s - %s" % (labels.get(self.first, self.first), labels.get(self.last, self.last))
        return u"slots %d-%d" % (self.first, self.last)


def blocks(circuits, last_slot):
    """[Block] of a board from its circuits [(section, first_slot, poles,
    load_va)] and its last slot (Max #1 Pole Breakers). Raises ValueError
    when the sections are mixed in the board (not laid out yet)."""
    slots = {}
    loads = {}
    for section, first, poles, load in circuits:
        if first is None:
            continue
        span = range(first, first + max(int(poles or 1), 1))
        slots.setdefault(section, []).extend(span)
        loads[section] = loads.get(section, 0.0) + (load or 0.0)
    if not slots:
        return []
    top = max(last_slot or 0, max(max(s) for s in slots.values()))
    order = sorted(slots, key=lambda s: min(slots[s]))
    for a, b in zip(order, order[1:]):
        if max(slots[a]) >= min(slots[b]):
            raise ValueError(u"lighting/FCU and power circuits are mixed in the board: "
                             u"lay it out in RCD sections first (Fill tab, Spares/spaces + RCD)")
    out = []
    for i, section in enumerate(order):
        first = 1 if i == 0 else min(slots[section])
        last = min(slots[order[i + 1]]) - 1 if i + 1 < len(order) else top
        out.append(Block(section, first, last, loads.get(section, 0.0)))
    return out


class BoardIso(object):
    """The isolator and RCD cells of one board, as shown in the tab."""

    def __init__(self, key, panel, main_text, three_phase, block_list, last_slot,
                 labels=None, error=None):
        self.key = key
        self.panel = panel
        self.main_text = main_text or u""
        self.main_amps = parse_amps(main_text)
        self.three_phase = three_phase
        self.blocks = list(block_list or [])
        self.last_slot = last_slot
        self.labels = labels or {}
        self.error = error
        self.isolator = isolator_text(self.main_amps, three_phase)
        for block in self.blocks:
            block.text = rcd_text(self.rcd_amps(block), block.section, three_phase)
        self.written = None             # result text after writing
        self.edited = False
        self.layout = None              # BoardPlan applied first (sections mixed)

    def rcd_amps(self, block):
        if self.main_amps is not None:
            return rccb_amps(self.main_amps)
        if not block.load_va:
            return RCCB_SIZES[0]
        return rccb_amps(load_amps(block.load_va, self.three_phase))

    def block(self, i):
        return self.blocks[i] if i < len(self.blocks) else None

    def set_text(self, what, text):
        """Hand edit of a cell: 'isolator', 'rcd1' or 'rcd2'."""
        text = (u"%s" % (text or u"")).strip()
        if what == "isolator":
            self.isolator = text
        else:
            block = self.block(0 if what == "rcd1" else 1)
            if block is None:
                return
            block.text = text
        self.edited = True

    @property
    def can(self):
        return self.error is None and (bool(self.isolator) or any(b.text for b in self.blocks))

    def status(self):
        """(text, state) for the tab."""
        if self.error:
            return self.error, BAD
        if self.written:
            return self.written
        if self.layout is not None:
            return u"Sections mixed: laid out first (%d circuits move)" % \
                len(self.layout.moved), WARN
        if self.main_amps is None:
            return u"No main breaker: isolator blank, RCD from load", WARN
        return (u"Edited" if self.edited else u"Ready"), OK


def column_at(src_widths, src_col, dst_widths):
    """The column of a section (widths `dst_widths`) under column `src_col`
    of another section (widths `src_widths`): the one sharing the most of
    its width, as both sections start at the left edge of the schedule."""
    if src_col is None or not dst_widths:
        return None
    left = sum(src_widths[:src_col])
    right = left + src_widths[src_col]
    best, best_overlap = None, 0.0
    x = 0.0
    for i, w in enumerate(dst_widths):
        overlap = min(right, x + w) - max(left, x)
        if overlap > best_overlap + 1e-9:
            best, best_overlap = i, overlap
        x += w
    return best


def find_column(texts, words):
    """(row, column) of the first cell whose text has one of `words`.
    `texts` is [[text]] of a section."""
    for r, row in enumerate(texts):
        for c, text in enumerate(row):
            upper = (u"%s" % (text or u"")).upper()
            if any(w in upper for w in words):
                return r, c
    return None
