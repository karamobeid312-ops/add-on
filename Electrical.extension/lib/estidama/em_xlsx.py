# -*- coding: utf-8 -*-
"""The energy metering schedule workbook, laid out like the office
EM_Schedule_Amazon.xlsx ('Metering Strategy' sheet): metered loads, their
total, non-metered loads (column G says NON-METERED), their total, the
metering percentage (metered / (metered + non-metered), not the old
template's (H75-H105)/H75), the summary and the notes. A 'CT models' sheet
counts the CT models (the template's 'pvt' sheet). Rows added to reach the
target are yellow."""
from __future__ import division

from vdrop.xlsx import Formula, Style, Workbook, ref

from estidama import em

FONT_SIZE = 8
TITLE = Style(bold=True, size=11, halign="center")
HEAD = Style(bold=True, size=FONT_SIZE, halign="center", wrap=True, fill="D9E1F2")
CELL = Style(size=FONT_SIZE, halign="center", wrap=True)
LEFT = Style(size=FONT_SIZE, halign="left", wrap=True)
NUM = Style(size=FONT_SIZE, halign="center", num_format="#,##0.00")
KWH = Style(size=FONT_SIZE, halign="center", num_format="#,##0")
BOLD = Style(bold=True, size=FONT_SIZE, halign="left", wrap=True)
BOLD_KWH = Style(bold=True, size=FONT_SIZE, halign="center", num_format="#,##0")
BOLD_NUM = Style(bold=True, size=FONT_SIZE, halign="center", num_format="#,##0.00")
PERCENT = Style(bold=True, size=FONT_SIZE, halign="center", num_format="0.00%")
NOTE = Style(size=FONT_SIZE + 1, halign="left", border=False)
SUB = Style(bold=True, size=FONT_SIZE + 2, halign="left", border=False)
YELLOW = "FFFF00"

WIDTHS = {1: 6, 2: 20, 3: 18, 4: 14, 5: 10, 6: 32, 7: 26, 8: 16, 9: 10, 10: 20, 11: 11,
          12: 9, 13: 11, 14: 9, 15: 9, 16: 9, 17: 10, 18: 4, 19: 9, 20: 9, 21: 26, 22: 6}
HEADERS = (u"s no", u"Incoming Energy", u"Main end-use", u"Estimated end-use consumption (kwh/yr)",
           u"Meter no/ code", u"End-use/area/system/ circuit or tenancy to be measured (DB-Name)",
           u"Measurement method and calculation (where appropriate)",
           u"Estimated consumption through each meter (kwh/yr)", u"List of physical meters",
           u"Location", u"Metered consumption kwh/yr", u"Main end-use consumption kwh/yr",
           u"Incoming consumption kwh/yr", u"Number of hours /day", u"Number of days/week",
           u"Number of weeks per year", u"Demand Load in KW", u"", u"Breaker Rating",
           u"CT Ratio", u"Model No.", u"Qty")


def _style(base, yellow):
    return base.copy(fill=YELLOW) if yellow else base


def _row(ws, row, r, setup, metered):
    p = r.point
    y = p.added
    hours = setup.hours_year
    ws.write(row, 1, None, _style(CELL, y))
    ws.write(row, 2, p.parent, _style(LEFT, y))
    ws.write(row, 3, r.end_use, _style(CELL, y))
    ws.write(row, 4, None, _style(CELL, y))
    ws.write(row, 5, r.code if metered else None, _style(CELL, y))
    ws.write(row, 6, p.name, _style(LEFT, y))
    ws.write(row, 7, r.method, _style(CELL, y))
    ws.write(row, 8, Formula(u"%s*%s*%s*%s" % (ref(row, 14), ref(row, 15), ref(row, 16),
                                              ref(row, 17)), r.kw * hours), _style(KWH, y))
    ws.write(row, 9, 1 if metered else None, _style(CELL, y))
    ws.write(row, 10, p.location if metered else None, _style(CELL, y))
    ws.write(row, 11, None, _style(CELL, y))
    ws.write(row, 12, 1, _style(CELL, y))
    ws.write(row, 13, None, _style(CELL, y))
    ws.write(row, 14, setup.hours, _style(CELL, y))
    ws.write(row, 15, setup.days, _style(CELL, y))
    ws.write(row, 16, setup.weeks, _style(CELL, y))
    ws.write(row, 17, r.kw, _style(NUM, y))
    ws.write(row, 18, None, _style(CELL, y))
    if metered and r.first:
        trip = em.amps(p.breaker)
        ct = em.ct_size(trip)
        ws.write(row, 19, (u"%gA" % trip) if trip else u"TBC", _style(CELL, y))
        ws.write(row, 20, (u"%d/5A" % ct) if ct else u"TBC", _style(CELL, y))
        ws.write(row, 21, setup.model(ct), _style(CELL, y))
        ws.write(row, 22, 1, _style(CELL, y))
    else:
        for col in (19, 20, 21, 22):
            ws.write(row, col, None, _style(CELL, y))


def build(schedule, setup, notes=()):
    wb = Workbook()
    ws = wb.add_sheet(u"Metering Strategy")
    for col, width in WIDTHS.items():
        ws.widths[col] = width
    total_kwh = schedule.metered_kwh + schedule.non_kwh
    ws.merge(2, 2, 2, 22, u"PROJECT NAME : %s" % (setup.project or u""), TITLE)
    ws.merge(3, 2, 3, 22, u"SET OUT METERING SCHEDULE", TITLE)
    ws.merge(4, 2, 5, 4, u"Total estimated  |   incoming fuel", BOLD)
    first = 12
    met_last = first + len(schedule.metered_rows) - 1
    met_total = met_last + 1
    non_first = met_total + 2
    non_last = non_first + len(schedule.non_rows) - 1
    non_total = non_last + 1
    ws.merge(4, 5, 5, 8, Formula(u'TEXT(%s+%s,"#,##0")&" KWH/yr"' % (
        ref(met_total, 8), ref(non_total, 8)), u"{:,.0f} KWH/yr".format(total_kwh)), BOLD)
    ws.merge(4, 11, 5, 17, u"Actual consumption (to be completed by the building operator)",
             BOLD)
    for c1, c2, text in ((2, 4, u"Energy"), (5, 6, u"Meters"), (7, 8, u"Method"),
                         (9, 10, u"Meter Location"),
                         (11, 13, u"Year\u2014\u2014\u2014\u2014   From\u2014\u2014\u2014 (date)"
                                  u"     To \u2014\u2014\u2014 (date)"),
                         (14, 17, u"Annual KWhs Estimation")):
        ws.merge(7, c1, 7, c2, text, HEAD)
    for col, text in enumerate(HEADERS, 1):
        ws.write(8, col, text, HEAD)
    ws.heights[8] = 60
    ws.write(9, 2, u"Electricity", BOLD)
    ws.write(10, 2, u"METERED LOADS", BOLD)
    ws.write(11, 12, u"Qty", CELL)
    ws.freeze = (9, 1)
    ws.print_rows = (7, 8)

    row = first
    for r in schedule.metered_rows:
        _row(ws, row, r, setup, True)
        row += 1
    met_kw = sum(r.kw for r in schedule.metered_rows)
    non_kw = sum(r.kw for r in schedule.non_rows)
    ws.write(met_total, 3, u"Total Electricity metered", BOLD)
    ws.write(met_total, 8, Formula(u"SUM(%s:%s)" % (ref(first, 8), ref(max(met_last, first), 8)),
                                   schedule.metered_kwh), BOLD_KWH)
    ws.write(met_total, 17, Formula(u"SUM(%s:%s)" % (ref(first, 17),
                                                     ref(max(met_last, first), 17)), met_kw),
             BOLD_NUM)
    row = non_first
    for r in schedule.non_rows:
        _row(ws, row, r, setup, False)
        row += 1
    ws.write(non_total, 3, u"Total Electricity non metered", BOLD)
    ws.write(non_total, 8, Formula(u"SUM(%s:%s)" % (ref(non_first, 8),
                                                    ref(max(non_last, non_first), 8)),
                                   schedule.non_kwh), BOLD_KWH)
    ws.write(non_total, 17, Formula(u"SUM(%s:%s)" % (ref(non_first, 17),
                                                     ref(max(non_last, non_first), 17)), non_kw),
             BOLD_NUM)
    pct_row = non_total + 2
    ws.write(pct_row, 3, u"Metering Percentage", BOLD)
    ws.write(pct_row, 8, Formula(u"%s/(%s+%s)" % (ref(met_total, 8), ref(met_total, 8),
                                                  ref(non_total, 8)), schedule.percent), PERCENT)

    row = pct_row + 2
    ws.write(row, 2, u"Summary", SUB)
    lines = (
        (u"Total annual consumption calculated based on demand load, %g hours a day, %g days a "
         u"week & %g weeks." % (setup.hours, setup.days, setup.weeks),
         Formula(u"%s+%s" % (ref(met_total, 8), ref(non_total, 8)), total_kwh), BOLD_KWH),
        (u"Total directly metered load (kWh/yr)", Formula(ref(met_total, 8),
                                                          schedule.metered_kwh), BOLD_KWH),
        (u"Total non metered load (kWh/yr)", Formula(ref(non_total, 8), schedule.non_kwh),
         BOLD_KWH),
    )
    top = row + 1
    for text, value, style in lines:
        row += 1
        ws.merge(row, 2, row, 10, text, LEFT)
        ws.write(row, 12, value, style)
    row += 1
    ws.merge(row, 2, row, 10, u"% Metering load = metered / total", LEFT)
    ws.write(row, 12, Formula(u"%s/%s" % (ref(top + 1, 12), ref(top, 12)), schedule.percent),
             PERCENT)
    pct = row
    row += 1
    ws.merge(row, 2, row, 10, u"Estidama minimum requirement as per RE-R2: Energy Monitoring & "
             u"Reporting", LEFT)
    ws.write(row, 12, setup.target, PERCENT)
    target = row
    row += 1
    passes = schedule.percent >= setup.target - 1e-9
    ws.merge(row, 2, row, 10, u"Metering Strategy Result", BOLD)
    ws.write(row, 12, Formula(u'IF(%s>=%s,"PASS","FAIL")' % (ref(pct, 12), ref(target, 12)),
                              u"PASS" if passes else u"FAIL"),
             Style(bold=True, size=FONT_SIZE, halign="center",
                   color="006100" if passes else "9C0006", fill="C6EFCE" if passes else "FFC7CE"))
    row += 2
    ws.write(row, 2, u"NOTES", SUB)
    for i, text in enumerate(notes, 1):
        row += 1
        ws.write(row, 2, u"%d. %s" % (i, text), NOTE)

    pvt = wb.add_sheet(u"CT models")
    pvt.widths[1] = 30
    pvt.widths[2] = 12
    pvt.write(1, 1, u"PROJECT NAME : %s" % (setup.project or u""), BOLD)
    pvt.write(3, 1, u"Model No.", HEAD)
    pvt.write(3, 2, u"Sum of Qty", HEAD)
    r = 4
    counts = schedule.ct_counts(setup)
    for model, n in counts:
        pvt.write(r, 1, model, LEFT)
        pvt.write(r, 2, n, CELL)
        r += 1
    pvt.write(r, 1, u"Total Result", BOLD)
    pvt.write(r, 2, Formula(u"SUM(B4:B%d)" % max(r - 1, 4), sum(n for _, n in counts)), BOLD_NUM)
    pvt.landscape = False
    return wb


def notes(schedule, setup):
    out = [
        u"Demand loads = each board's Total Demand from the Revit model, followed from the main "
        u"boards down to every final board and to the loads fed straight from main / sub-main "
        u"boards.",
        u"Loads below %g kW are non-metered (a board is judged as a whole)." % setup.limit_kw +
        (u" Metering was %.1f%% so the largest non-metered loads were moved to metered until "
         u">= %g%% (yellow rows, 'added to reach %g%%')." % (schedule.percent_before * 100,
                                                   setup.target * 100, setup.target * 100) if any(
             p.added for p in schedule.points) else u""),
        u"Boards serving more than one load type are split into one row per type (MULTIMETERED, "
        u"one meter code per type): each type's connected load times its D.F (PanelPro Setup), "
        u"the rest of the board's demand added to its largest part. CT / model shown once per "
        u"board (one multi-channel meter).",
        u"Operating hours %g h/day, %g days/week, %g weeks/year for all loads (%g h/yr)." % (
            setup.hours, setup.days, setup.weeks, setup.hours_year),
        u"Loads named %s, spares and loads with no demand are excluded." % u", ".join(
            setup.leave_out),
        u"CT = next standard size at or above the breaker rating (the board's "
        u"Upstream_Protection_Rating_A, else the circuit rating). Model No. 'TBC' = no matching "
        u"model in the list; confirm with supplier.",
        u"Metering percentage = metered kWh / (metered + non-metered kWh).",
    ]
    return out


def save(schedule, setup, path):
    build(schedule, setup, notes(schedule, setup)).save(path)
    return path
