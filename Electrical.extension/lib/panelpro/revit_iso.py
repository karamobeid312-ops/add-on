# -*- coding: utf-8 -*-
"""Isolator + RCD cells written in each board's own panel schedule view
(the instance, never the template): the INCOMER RATING column is merged
over the whole circuit table and the BUSBAR SECTION / RCD column into one
block per RCD section, with vertical text. Nothing is written to any
parameter: only the cells of the schedule view change."""
from __future__ import division

from Autodesk.Revit.DB import SectionType, SubTransaction, Transaction

from circuitdesc import revit_desc, revit_spares
from circuitdesc.describe import LIGHTING
from circuitdesc.spares import SECTION_100MA, SECTION_30MA
from panelpro import isolator, revit_pp

VERTICAL = 900          # TextOrientation is degrees x 10


class CellError(Exception):
    """A step Revit refused, with the step's name."""


# ---------------------------------------------------------------- reading

def _slot_rows(view, slot):
    try:
        row, _ = revit_spares._cell(view, slot)
        return row
    except Exception:
        return None


def _main_text(board):
    from vdrop import revit_vd
    rating_name, _ = revit_vd.P_UPSTREAM
    text = revit_pp._text(board, rating_name)
    if not text:
        text = revit_pp._text(board, "Incomer_Rating_A")
    return text


def slot_labels(last_slot, per_way):
    """{slot: 'R1'} of a three phase board, {slot: '1'} of a single phase one."""
    if per_way != 3:
        return dict((s, u"%d" % s) for s in range(1, last_slot + 1))
    return dict((s, u"%s%d" % (u"RYB"[(s - 1) % 3], (s - 1) // 3 + 1))
                for s in range(1, last_slot + 1))


def _layout(board, circuits, boxes):
    """The board's RCD-section layout (PanelPro Fill's Spares + spaces + RCD),
    for a board whose lighting/FCU and power circuits are mixed."""
    info = dict((revit_desc.id_int(c.ref.Id), (revit_pp.section(c), c.watts or 0.0))
                for c in circuits)
    plan = revit_spares.plan(board.element, info, rcd=True,
                             balance=bool((boxes or {}).get("balance", True)))
    if plan.too_big:
        raise ValueError(u"needs %d ways, more than 42: split the board" % plan.ways)
    rows = [(i.section, plan.targets[i.key], i.poles, i.load_va) for i in plan.items]
    for section, slots in plan.spare_slots.items():
        rows += [(section, s, 1, 0.0) for s in slots]
    lighting = all(c.kind == LIGHTING for c in circuits
                   if revit_pp.section(c) == SECTION_100MA)
    plan.spare_amps = {SECTION_100MA: 16.0 if lighting else 20.0, SECTION_30MA: 20.0}
    return plan, rows


def read(board, values, boxes=None, progress=None):
    """BoardIso of a board: its circuits' RCD sections (as PanelPro lays them
    out) and its main breaker. A board whose sections are mixed gets the
    layout it would be given first (iso.layout), shown before writing.
    progress(done, total) is called before each circuit."""
    element = board.element
    per_way = revit_spares._per_way(element)
    last_slot = revit_spares._max_slots(element)
    main = _main_text(element)
    layout = None
    circuits = revit_desc.read(element, board.systems, [], values, progress)
    try:
        from panelpro import settings
        types = settings.load_types()
        for c in circuits:
            c.load_type = revit_pp.load_type(c, types)
    except Exception:
        pass
    rows = []
    for c in circuits:
        try:
            poles = max(c.ref.PolesNumber, 1)
        except Exception:
            poles = 1
        rows.append((revit_pp.section(c), c.slot, poles, c.watts or 0.0))
    try:
        block_list = isolator.blocks(rows, last_slot)
        error = None if block_list else u"No circuits in the board"
    except ValueError:
        try:
            layout, rows = _layout(board, circuits, boxes)
            last_slot = layout.slots
            block_list = isolator.blocks(rows, last_slot)
            error = None
        except Exception as e:
            block_list, error = [], u"Sections mixed, not laid out: %s" % e
    labels = slot_labels(max(last_slot, max([b.last for b in block_list] or [0])), per_way)
    iso = isolator.BoardIso(board.key, board.name, main, per_way == 3, block_list,
                            last_slot, labels, error)
    iso.layout = layout
    return iso


# ---------------------------------------------------------------- columns

def _texts(view, data, kind):
    r0, c0 = data.FirstRowNumber, data.FirstColumnNumber
    out = []
    for r in range(r0, data.LastRowNumber + 1):
        row = []
        for c in range(c0, data.LastColumnNumber + 1):
            try:
                row.append(view.GetCellText(kind, r, c) or u"")
            except Exception:
                row.append(u"")
        out.append(row)
    return out


def _widths(data):
    out = []
    for c in range(data.FirstColumnNumber, data.LastColumnNumber + 1):
        try:
            out.append(float(data.GetColumnWidth(c)))
        except Exception:
            out.append(0.0)
    return out


def columns(view):
    """(incomer column, RCD column) of the circuit table (body section),
    found by their headings in the header or body section."""
    table = view.GetTableData()
    body = table.GetSectionData(SectionType.Body)
    body_widths = _widths(body)
    found = {}
    for kind in (SectionType.Header, SectionType.Body):
        try:
            data = table.GetSectionData(kind)
        except Exception:
            continue
        if data is None or data.NumberOfRows < 1:
            continue
        texts = _texts(view, data, kind)
        widths = _widths(data)
        for key, words in (("incomer", isolator.INCOMER_WORDS), ("rcd", isolator.RCD_WORDS)):
            if key in found:
                continue
            at = isolator.find_column(texts, words)
            if at is None:
                continue
            col = at[1]
            if kind == SectionType.Body:
                found[key] = col + data.FirstColumnNumber
            else:
                c = isolator.column_at(widths, col, body_widths)
                if c is not None:
                    found[key] = c + body.FirstColumnNumber
    return found.get("incomer"), found.get("rcd")


# ---------------------------------------------------------------- writing

def _merged(data, row, col):
    try:
        m = data.GetMergedCell(row, col)
        return m.Top, m.Left, m.Bottom, m.Right
    except Exception:
        return row, col, row, col


def _unmerge(data, top, bottom, col):
    """Split every merged cell touching rows top..bottom of the column."""
    from Autodesk.Revit.DB import TableMergedCell
    seen = set()
    for r in range(top, bottom + 1):
        t, l, b, rr = _merged(data, r, col)
        if (t, l, b, rr) in seen or (t == b and l == rr):
            continue
        seen.add((t, l, b, rr))
        for mr in range(t, b + 1):
            for mc in range(l, rr + 1):
                single = TableMergedCell(mr, mc, mr, mc)
                try:
                    data.SetMergedCell(mr, mc, single)
                except Exception:
                    data.MergeCells(single)
    for r in range(top, bottom + 1):
        t, l, b, rr = _merged(data, r, col)
        if t != b or l != rr:
            raise CellError(u"unmerge refused (rows %d-%d stay merged)" % (t, b))


def _style(data, row, col):
    """Vertical, centred text; a black (template) background made white."""
    from Autodesk.Revit.DB import Color, TableCellStyle
    style = TableCellStyle(data.GetTableCellStyle(row, col))
    options = style.GetCellStyleOverrideOptions()
    style.TextOrientation = VERTICAL
    for name in ("TextOrientation",):
        try:
            setattr(options, name, True)
        except Exception:
            pass
    try:
        from Autodesk.Revit.DB import HorizontalAlignmentStyle, VerticalAlignmentStyle
        style.FontHorizontalAlignment = HorizontalAlignmentStyle.Center
        style.FontVerticalAlignment = VerticalAlignmentStyle.Middle
        options.HorizontalAlignment = True
        options.VerticalAlignment = True
    except Exception:
        pass
    try:
        bg = style.BackgroundColor
        if bg is not None and bg.IsValid and bg.Red < 40 and bg.Green < 40 and bg.Blue < 40:
            style.BackgroundColor = Color(255, 255, 255)
            options.BackgroundColor = True
    except Exception:
        pass
    style.SetCellStyleOverrideOptions(options)
    data.SetCellStyle(row, col, style)


def _set_border(data, row, col, sides, line):
    """Put `line` on these sides of one cell (an override of its style)."""
    from Autodesk.Revit.DB import TableCellStyle
    style = TableCellStyle(data.GetTableCellStyle(row, col))
    options = style.GetCellStyleOverrideOptions()
    for side in sides:
        setattr(style, side, line)
        setattr(options, side, True)
    style.SetCellStyleOverrideOptions(options)
    data.SetCellStyle(row, col, style)


def _thin_lines(doc):
    """The 'Thin Lines' line style (else any Lines style) of the model."""
    from Autodesk.Revit.DB import BuiltInCategory, FilteredElementCollector, GraphicsStyle
    best = None
    for gs in FilteredElementCollector(doc).OfClass(GraphicsStyle):
        try:
            cat = gs.GraphicsStyleCategory
            parent = cat.Parent
            if parent is None or revit_desc.id_int(parent.Id) != int(BuiltInCategory.OST_Lines):
                continue
            name = (cat.Name or u"").strip(u"<>").lower()
        except Exception:
            continue
        if name == u"thin lines":
            return gs.Id
        if best is None or name == u"medium lines":
            best = gs.Id
    return best


def _valid_line(element_id):
    try:
        value = element_id.IntegerValue
    except Exception:
        try:
            value = element_id.Value
        except Exception:
            return False
    return value > 0


def _line_style(doc, data, row, col):
    """The line the table is drawn with: a line of the cell next to it or
    of the cell itself, else the model's Thin Lines."""
    sides = ("BorderBottomLineStyle", "BorderTopLineStyle", "BorderLeftLineStyle",
             "BorderRightLineStyle")
    cells = []
    for c in (col + 1, col, col - 1):
        try:
            cells.append(data.GetTableCellStyle(row, c))
        except Exception:
            pass
    for cell in cells:
        for side in sides:
            try:
                line = getattr(cell, side)
            except Exception:
                continue
            if line is not None and _valid_line(line):
                return line
    try:
        return _thin_lines(doc)
    except Exception:
        return None


def _split_lines(doc, data, top, bottom, col):
    """A line above and below an RCD block, so the sections are split
    (user, 2026-12-20): on the block's first and last cells, before and
    after merging. Returns a note when Revit refused it."""
    line = _line_style(doc, data, top, col)
    if line is None:
        return u"no line style found for the split line"
    errors = []
    for row, sides in ((top, ("BorderTopLineStyle",)), (bottom, ("BorderBottomLineStyle",))):
        try:
            _set_border(data, row, col, sides, line)
        except Exception as e:
            errors.append(u"%s" % e)
    return (u"split line refused: %s" % errors[0]) if errors else None


def _block(doc, data, top, bottom, col, text):
    """Merge rows top..bottom of the column and put `text` in it. Returns
    notes of what Revit refused (vertical text, split line)."""
    from Autodesk.Revit.DB import TableMergedCell
    _unmerge(data, top, bottom, col)
    notes = []
    note = _split_lines(doc, data, top, bottom, col)
    if bottom > top:
        try:
            data.MergeCells(TableMergedCell(top, col, bottom, col))
        except Exception as e:
            raise CellError(u"merge refused: %s" % e)
        if _merged(data, top, col)[2] != bottom:
            raise CellError(u"merge did not stay (rows %d-%d)" % (top, bottom))
    try:
        data.ClearCell(top, col)
    except Exception:
        pass
    try:
        data.SetCellText(top, col, text)
    except Exception as e:
        raise CellError(u"text refused: %s" % e)
    try:
        _style(data, top, col)
    except Exception as e:
        notes.append(u"text not made vertical (%s)" % e)
    after = _split_lines(doc, data, top, top, col)      # the merged cell too
    if note and after:
        notes.append(note)
    return notes


def _rows(view, first, last):
    rows = [r for r in (_slot_rows(view, s) for s in range(first, last + 1)) if r is not None]
    if not rows:
        raise CellError(u"slots %d-%d not found in the schedule" % (first, last))
    return min(rows), max(rows)


def write_board(doc, board, iso):
    """Write one board's cells. Returns (text, state)."""
    view = revit_spares.schedule_view(board.element)
    incomer_col, rcd_col = columns(view)
    if incomer_col is None and rcd_col is None:
        raise CellError(u"no INCOMER / RCD column heading found in its schedule")
    locked = revit_spares._unlock(view, board.element)   # locked slots block edits
    data = view.GetTableData().GetSectionData(SectionType.Body)
    notes, done = [], []
    top = max(iso.last_slot, max([b.last for b in iso.blocks] or [0]))
    if incomer_col is not None and iso.isolator:
        first, last = _rows(view, 1, top)
        for note in _block(doc, data, first, last, incomer_col, iso.isolator):
            if note not in notes:
                notes.append(note)
        done.append(u"isolator")
    elif incomer_col is None:
        notes.append(u"no INCOMER column")
    if rcd_col is not None:
        for b in iso.blocks:
            if not b.text:
                continue
            first, last = _rows(view, b.first, b.last)
            for note in _block(doc, data, first, last, rcd_col, b.text):
                if note not in notes:
                    notes.append(note)
            done.append(u"RCD %s" % b.text)
    else:
        notes.append(u"no RCD column")
    revit_spares._relock(view, board.element, locked)
    doc.Regenerate()
    text = u"Written: " + u", ".join(done)
    if notes:
        return text + u"  (" + u"; ".join(notes) + u")", isolator.WARN
    return text, isolator.OK


def write(doc, items, progress=None):
    """Write [(board, BoardIso)] in one undo step; a board Revit refuses is
    left as it was. Returns [(panel, what, result, state)]. progress(done,
    total, text) is called before each board and before Revit saves."""
    results = []
    t = Transaction(doc, "PanelPro: isolator and RCD")
    t.Start()
    try:
        for i, (board, iso) in enumerate(items):
            if progress is not None:
                progress(i, len(items), u"Writing %s (%d of %d)..." % (board.name, i + 1, len(items)))
            sub = SubTransaction(doc)
            sub.Start()
            try:
                if getattr(iso, "layout", None) is not None:
                    revit_spares.apply(iso.layout, iso.layout.spare_amps)
                    doc.Regenerate()
                text, state = write_board(doc, board, iso)
                if getattr(iso, "layout", None) is not None:
                    text = u"Board laid out (%d circuits moved). %s" % (
                        len(iso.layout.moved), text)
                    iso.layout = None
                sub.Commit()
                iso.written = (text, state)
                results.append((board.name, u"RCD labels", text, state))
            except Exception as error:
                sub.RollBack()
                iso.written = (u"Not written: %s" % error, isolator.BAD)
                results.append((board.name, u"RCD labels", u"Not written: %s" % error,
                                isolator.BAD))
        if progress is not None:
            progress(len(items), len(items), u"Saving the changes in Revit...")
        t.Commit()
    except Exception:
        t.RollBack()
        raise
    return results


def _cell_text(view, row, col):
    try:
        return view.GetCellText(SectionType.Body, row, col) or u""
    except Exception:
        return u""


def was_written(board):
    """True when the board's schedule already has isolator / RCD cells."""
    view = revit_spares.schedule_view(board.element)
    incomer_col, rcd_col = columns(view)
    data = view.GetTableData().GetSectionData(SectionType.Body)
    for r in range(data.FirstRowNumber, data.LastRowNumber + 1):
        if incomer_col is not None and u"ISOLATOR" in _cell_text(view, r, incomer_col).upper():
            return True
        if rcd_col is not None and u"MA" in _cell_text(view, r, rcd_col).upper():
            return True
    return False


def rewrite(doc, board):
    """After Fill moved a board's circuits, Revit shortens or breaks its
    merged cells: write them again over the new rows (only when the board
    had them). Returns (text, state) or None."""
    if not was_written(board):
        return None
    iso = read(board, {"style": None, "upper": True})
    if not iso.can or iso.layout is not None:
        return None
    return write_board(doc, board, iso)
