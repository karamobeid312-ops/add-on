# -*- coding: utf-8 -*-
"""The LPD workbook, laid out like the office Interior_LPD.xlsx: one
section per space type (rooms, their fittings by code, section totals),
then the SUMMARY table, the whole-building check and the notes. Totals are
Excel formulas (with their values filled in)."""
from __future__ import division

from vdrop.xlsx import Formula, Style, Workbook, ref

from estidama import lpd

HEAD = Style(bold=True, size=10, halign="center", wrap=True, fill="D9E1F2")
CELL = Style(size=10, halign="center", wrap=True)
LEFT = Style(size=10, halign="left", wrap=True)
NUM = Style(size=10, halign="center", num_format="0.00")
CAT = Style(bold=True, size=10, halign="center", wrap=True)
TITLE = Style(bold=True, size=14, halign="left", border=False)
SUB = Style(bold=True, size=12, halign="left", border=False)
NOTE = Style(size=10, halign="left", border=False)
PASS = Style(bold=True, size=10, halign="center", color="006100", fill="C6EFCE")
FAIL = Style(bold=True, size=10, halign="center", color="9C0006", fill="FFC7CE")

HEADERS = (
    u"SPACE CATEGORY (AS PER ASHRAE)\nInclude All Similar spaces that fall under each "
    u"identified category", u"Room Code", u"Space", u"AREA (sqm)", u"Fitting Code on Drawings",
    u"LIGHTING SPECIFICATION", u"No of Fittings", u"No of Lamps", u"Lamp wattage",
    u"Luminaire wattage", u"Total Watts", u"LPD W/m2", u"TOTAL AREA", u"TOTAL WATTS",
    u"Maximum Allowed (W/m\u00b2)", u"Achieved LPD")
WIDTHS = (24, 11, 34, 10.5, 14, 22, 9.5, 9, 9, 10.5, 10, 10.5, 11, 11, 12, 11)


def space_text(row):
    room = row.room
    text = u"%s - %s" % (room.name, room.level) if room.level else room.name
    if row.multiplier > 1:
        text += u" (x%d typical floors)" % row.multiplier
    return text


def build(room_rows, setup, notes=()):
    """Workbook of the counted rows, by space type in the Setup's order."""
    wb = Workbook()
    ws = wb.add_sheet(u"Sheet 1")
    for col, width in enumerate(WIDTHS, 1):
        ws.widths[col] = width
    ws.merge(1, 1, 1, 16, u"Lighting Power Density", TITLE)
    ws.write(2, 1, u"Project", CAT)
    ws.merge(2, 2, 2, 16, setup.project or u"", LEFT)
    for col, text in enumerate(HEADERS, 1):
        ws.write(3, col, text, HEAD)
    ws.heights[3] = 100
    ws.freeze = (4, 1)
    ws.print_rows = (3, 3)

    row = 4
    sections = []                       # (type, first row, last row, limit)
    for space_type, limit in setup.limits:
        mine = [r for r in room_rows if r.counted and r.space_type == space_type]
        if not mine:
            continue
        first = row
        for r in mine:
            fittings = r.fittings or [(u"-", 0, setup.watts)]
            top = row
            for code, count, watts in fittings:
                n = count * r.multiplier
                ws.write(row, 5, code, CELL)
                ws.write(row, 6, u"Normal lighting", CELL)
                ws.write(row, 7, n, CELL)
                ws.write(row, 8, 1, CELL)
                ws.write(row, 9, watts, CELL)
                ws.write(row, 10, watts, CELL)
                ws.write(row, 11, Formula(u"%s*%s" % (ref(row, 10), ref(row, 7)), watts * n), CELL)
                area = r.area_total
                ws.write(row, 12, Formula(u"%s/%s" % (ref(row, 11), ref(top, 4, True)),
                                          watts * n / area if area else 0.0), NUM)
                row += 1
            last = row - 1
            ws.merge(top, 2, last, 2, r.room.number, CELL)
            ws.merge(top, 3, last, 3, space_text(r), CELL)
            ws.merge(top, 4, last, 4, round(r.area_total, 2), CELL)
        last = row - 1
        area = sum(r.area_total for r in mine)
        watts = sum(r.watts_total for r in mine)
        ws.merge(first, 1, last, 1, space_type, CAT)
        ws.merge(first, 13, last, 13, Formula(u"SUM(%s:%s)" % (ref(first, 4), ref(last, 4)),
                                              area), NUM)
        ws.merge(first, 14, last, 14, Formula(u"SUM(%s:%s)" % (ref(first, 11), ref(last, 11)),
                                              watts), NUM)
        ws.merge(first, 15, last, 15, limit, NUM)
        ws.merge(first, 16, last, 16, Formula(u"%s/%s" % (ref(first, 14), ref(first, 13)),
                                              watts / area if area else 0.0), NUM)
        sections.append((space_type, first, limit, area, watts))
        row += 1                         # a blank row between sections

    row += 2
    ws.write(row, 1, u"SUMMARY", SUB)
    row += 1
    for col, text in enumerate((u"Space Category", u"Total Area (m\u00b2)", u"Total Watts (W)",
                                u"Max Allowed (W/m\u00b2)", u"Achieved LPD (W/m\u00b2)",
                                u"Result"), 1):
        ws.write(row, col, text, HEAD)
    row += 1
    top = row
    for space_type, first, limit, area, watts in sections:
        lpd_value = watts / area if area else 0.0
        ws.write(row, 1, space_type, LEFT)
        ws.write(row, 2, Formula(ref(first, 13), area), NUM)
        ws.write(row, 3, Formula(ref(first, 14), watts), NUM)
        ws.write(row, 4, limit, NUM)
        ws.write(row, 5, Formula(ref(first, 16), lpd_value), NUM)
        passes = lpd_value <= limit + 1e-9
        ws.write(row, 6, Formula(u'IF(%s<=%s,"PASS","FAIL")' % (ref(row, 5), ref(row, 4)),
                                 u"PASS" if passes else u"FAIL"), PASS if passes else FAIL)
        row += 1
    bottom = row - 1
    totals, whole = lpd.summary(room_rows, setup)
    ws.write(row, 1, whole.space_type, Style(bold=True, size=10, halign="left", wrap=True))
    if sections:
        ws.write(row, 2, Formula(u"SUM(%s:%s)" % (ref(top, 2), ref(bottom, 2)), whole.area), NUM)
        ws.write(row, 3, Formula(u"SUM(%s:%s)" % (ref(top, 3), ref(bottom, 3)), whole.watts),
                 NUM)
        ws.write(row, 4, Formula(u"SUMPRODUCT(%s:%s,%s:%s)/%s" % (
            ref(top, 2), ref(bottom, 2), ref(top, 4), ref(bottom, 4), ref(row, 2)),
            whole.limit), NUM)
        ws.write(row, 5, Formula(u"%s/%s" % (ref(row, 3), ref(row, 2)), whole.lpd), NUM)
        ws.write(row, 6, Formula(u'IF(%s<=%s,"PASS","FAIL")' % (ref(row, 5), ref(row, 4)),
                                 u"PASS" if whole.passes else u"FAIL"),
                 PASS if whole.passes else FAIL)
    row += 3
    ws.write(row, 1, u"NOTES / ASSUMPTIONS", SUB)
    for i, text in enumerate(notes, 1):
        row += 1
        ws.write(row, 1, u"%d. %s" % (i, text), NOTE)
    return wb


def notes(setup, multipliers, link_name):
    """The notes under the table, from the Setup used."""
    out = []
    special = [u"%s %g W" % (c, w) for c, w in sorted(setup.code_watts.items())]
    out.append(u"Every normal-lighting fitting taken as %g W per fitting%s. Emergency / exit "
               u"fittings excluded (names with %s; type marks %s + number)." % (
                   setup.watts, (u" (except %s)" % u", ".join(special)) if special else u"",
                   u", ".join(setup.emergency_words) or u"-",
                   u", ".join(m + u"#" for m in setup.emergency_marks) or u"-"))
    out.append(u"Space limits: ASHRAE 90.1-2007 space-by-space method (W/ft\u00b2 x 10.764).")
    out.append(u"Rooms, names and areas from the architectural model%s; fittings counted in "
               u"the room outline they hang in." % ((u" (%s)" % link_name) if link_name else u""))
    typical = [u"%s x%d" % (lvl, n) for lvl, n in sorted(multipliers.items()) if n > 1]
    left = [lvl for lvl, n in sorted(multipliers.items()) if n <= 0]
    if typical:
        out.append(u"Typical floors: %s (area and fittings multiplied)." % u", ".join(typical))
    if left:
        out.append(u"Levels left out: %s." % u", ".join(left))
    excluded = [t for t, _ in setup.rules if t == lpd.EXCLUDED]
    if excluded:
        words = [w for t, ws in setup.rules if t == lpd.EXCLUDED for w in ws]
        out.append(u"Excluded by name: %s; and rooms ticked out by hand." % u", ".join(words))
    if setup.skip_unlit:
        out.append(u"Rooms with no lighting fittings left out.")
    return out


def save(room_rows, setup, path, multipliers=None, link_name=u""):
    wb = build(room_rows, setup, notes(setup, multipliers or {}, link_name))
    wb.save(path)
    return path
