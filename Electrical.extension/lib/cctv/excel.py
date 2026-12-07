# -*- coding: utf-8 -*-
"""CCTV camera count as an Excel workbook: a Count sheet (floor, tower,
IDF, one column per camera type, total, a totals row) and a Cameras sheet
(one row per camera). No Revit here."""
from __future__ import division

from vdrop.xlsx import Style, Workbook

from cctv.model import code_order, count_rows, totals

_TITLE = Style(bold=True, size=14, border=False)
_HEAD = Style(bold=True, fill="D9E1F2", halign="center", wrap=True)
_CELL = Style(halign="center")
_TEXT = Style(halign="left")
_SUM = Style(bold=True, fill="F2F2F2", halign="center")


def _put(sheet, row, col, value, style):
    """0-based row and column -> the workbook's 1-based cells."""
    sheet.write(row + 1, col + 1, value, style)


def workbook(cameras, codes, title=u"CCTV camera count"):
    names = {}
    for c in cameras:
        names.setdefault(c.code, c.type_name)
    order = code_order(set(c.code for c in cameras), codes)
    wb = Workbook()
    sheet = wb.add_sheet(u"Count")
    _put(sheet, 0, 0, title, _TITLE)
    head = [u"Floor", u"Tower", u"IDF"] + [u"%s\n%s" % (k, names.get(k, u"")) for k in order] + \
        [u"Total"]
    for col, text in enumerate(head):
        _put(sheet, 2, col, text, _HEAD)
    row = 3
    for r in count_rows(cameras):
        _put(sheet, row, 0, r.floor, _TEXT)
        _put(sheet, row, 1, r.tower, _CELL)
        _put(sheet, row, 2, r.idf, _TEXT)
        for k, code in enumerate(order):
            _put(sheet, row, 3 + k, r.counts.get(code, 0) or None, _CELL)
        _put(sheet, row, 3 + len(order), r.total, _SUM)
        row += 1
    all_counts = totals(cameras)
    _put(sheet, row, 0, u"TOTAL", _SUM)
    _put(sheet, row, 1, None, _SUM)
    _put(sheet, row, 2, None, _SUM)
    for k, code in enumerate(order):
        _put(sheet, row, 3 + k, all_counts.get(code, 0), _SUM)
    _put(sheet, row, 3 + len(order), len(cameras), _SUM)
    sheet.widths = {1: 26, 2: 8, 3: 20}
    for k in range(len(order) + 1):
        sheet.widths[4 + k] = 14
    sheet.freeze = (4, 4)

    cams = wb.add_sheet(u"Cameras")
    head = (u"Element Id", u"Family", u"Type", u"Code", u"Floor", u"Tower", u"Panel (circuit)",
            u"Mark", u"IDF")
    for col, text in enumerate(head):
        _put(cams, 0, col, text, _HEAD)
    for i, c in enumerate(sorted(cameras, key=lambda c: (-c.elevation, c.idf, c.code, c.id))):
        for col, value in enumerate((c.id, c.family, c.type_name, c.code, c.floor, c.tower,
                                     c.panel, c.mark, c.idf)):
            _put(cams, i + 1, col, value if value != u"" else None, _TEXT)
    cams.widths = {1: 12, 2: 30, 3: 30, 4: 7, 5: 24, 6: 8, 7: 18, 8: 18, 9: 18}
    cams.freeze = (2, 1)
    return wb
