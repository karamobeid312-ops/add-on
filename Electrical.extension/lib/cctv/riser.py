# -*- coding: utf-8 -*-
"""CCTV riser layout (pure Python, no Revit), in the office format:

- floors bottom to top as horizontal lines, the floor name in red above
  each line ('FIRST FLOOR/T1');
- each tower is a column; columns are split left and right of the server
  room, the right ones drawn mirrored;
- in a column, every IDF's cameras stand on their own floors as circle
  symbols with the type code ('R'), wired to the IDF's bus, which runs to
  the IDF box (magenta) on the IDF's floor;
- every IDF is wired to the 42U Security Rack in the Server Room, its
  line entering the rack from above (or below). The furthest IDF takes the
  lane nearest the rack's middle, so the lines never cross;
- the KEZAD integration line and note, and a legend of the codes.

Rows of one floor are shared out between the columns of one side, so a
line from an outer column to the rack never runs along a line of an
inner column. All sizes in millimetres on paper; drawn 1:1.
"""
from __future__ import division

from sld.geometry import CENTER, LEFT, MIDDLE, RIGHT, TOP, Drawing, text_width
from cctv.model import code_order, floor_label

WIRING = "CCTV Wiring"
SYMBOLS = "CCTV Symbols"
BOXES = "CCTV IDF"              # magenta
FLOORS = "CCTV Floor Lines"
ROOMS = "CCTV Rooms"
STYLES = {WIRING: (0, 0, 0), SYMBOLS: (0, 0, 0), BOXES: (255, 0, 255), FLOORS: (0, 0, 0),
          ROOMS: (0, 0, 0)}
RED = (255, 0, 0)

TEXT_FLOOR = 2.5
TEXT_CODE = 1.3
TEXT_COUNT = 1.8
TEXT_BOX = 1.8
TEXT_ROOM = 1.8
TEXT_NOTE = 1.8

R = 4.0                 # symbol radius
ROW = 10.0              # row pitch
PAD_TOP = 6.0
PAD_BOTTOM = 7.0
MIN_ROWS = 1
LABEL_GAP = 8.0
COUNT_W = 14.0          # '12 NOS' left of a symbol
BUS_GAP = 10.0          # symbol -> first IDF bus
LANE = 3.0              # between buses / rack lanes
BOX_GAP = 8.0
BOX_W, BOX_H = 40.0, 5.0
COLUMN_GAP = 25.0
RACK_H = 18.0
RACK_MIN_W = 46.0
ROOM_PAD = 6.0
SERVER_H = RACK_H + 2 * ROOM_PAD + 6.0
SIDE_GAP = 30.0         # columns -> server room


class Texts(object):
    """What the boxes and notes say (Setup)."""

    def __init__(self, security=u"42U CABINET\n800x800x2100mm\nSECURITY RACK",
                 server=u"42U CABINET\n800x1070x2100mm\nSERVER RACK",
                 telephone=u"42U CABINET\n800x800x2100mm\nRACK-2",
                 note=u"CCTV SYSTEM SHALL BE INTERFACED TO KEZAD ONE EXISTING CCTV\n"
                      u"SYSTEM (MILESTONE XPROTECT CORPORATE)",
                 link=u"CONNECTED/INTEGRATED TO\nKEZAD ONE BUILDING",
                 server_room=u"SERVER ROOM", telephone_room=u"MAIN TELEPHONE ROOM",
                 other_racks=True):
        self.security, self.server, self.telephone = security, server, telephone
        self.note, self.link = note, link
        self.server_room, self.telephone_room = server_room, telephone_room
        self.other_racks = other_racks


class Riser(object):
    def __init__(self):
        self.drawing = Drawing()
        self.drawing.styles = dict(STYLES)
        self.red = []           # red texts (floor names), drawn with their own text type
        self.idfs = 0
        self.cameras = 0
        self.skipped = 0        # cameras with no IDF


class _Group(object):
    """One IDF: its box and its cameras per floor."""

    def __init__(self, name):
        self.name = name
        self.floor = None
        self.tower = u""
        self.rows = {}          # floor -> [(code, count)]
        self.box_y = None
        self.lane = None        # bus x
        self.ys = []
        self.side = 0
        self.column = None


class _Pen(object):
    """Draws a column in its own frame (x grows towards the rack); right
    side columns are mirrored."""

    def __init__(self, drawing, origin, flip):
        self.d, self.o, self.f = drawing, origin, flip

    def x(self, x):
        return self.o - x if self.f else self.o + x

    def line(self, x1, y1, x2, y2, style):
        self.d.line(self.x(x1), y1, self.x(x2), y2, style)

    def rect(self, x1, y1, x2, y2, style):
        a, b = sorted((self.x(x1), self.x(x2)))
        self.d.rect(a, y1, b, y2, style)

    def align(self, a):
        if not self.f:
            return a
        return {LEFT: RIGHT, RIGHT: LEFT}.get(a, a)


def _symbol(d, cx, cy, code, style=SYMBOLS):
    """Circle with a camera inside (body + lens) and the code in the body."""
    d.circle(cx, cy, R, style)
    bx0, bx1, by0, by1 = cx - 1.6, cx + 2.8, cy - 1.3, cy + 1.3
    d.rect(bx0, by0, bx1, by1, style)
    d.polyline([(bx0, cy - 0.5), (cx - 3.0, cy - 1.4), (cx - 3.0, cy + 1.4), (bx0, cy + 0.5)],
               style)
    d.text((bx0 + bx1) / 2, cy, code, TEXT_CODE if len(code) < 3 else TEXT_CODE * 0.8,
           align=CENTER, valign=MIDDLE)


def riser_layout(floors, cameras, idfs, rack_floor, per_camera=False, texts=None,
                 codes=None):
    """floors: [(level name, elevation)]; cameras: [model.Camera];
    idfs: [model.Idf] in the model; rack_floor: level name of the server
    room. Returns a Riser."""
    texts = texts or Texts()
    out = Riser()
    d = out.drawing
    elevation = dict(floors)

    # ---- groups
    groups = {}
    for c in cameras:
        if not c.idf:
            out.skipped += 1
            continue
        g = groups.setdefault(c.idf, _Group(c.idf))
        g.rows.setdefault(c.floor, {}).setdefault(c.code, 0)
        g.rows[c.floor][c.code] += 1
        out.cameras += 1
    by_name = dict((i.name, i) for i in idfs)
    for name, g in groups.items():
        idf = by_name.get(name)
        cams = [c for c in cameras if c.idf == name]
        if idf is not None:
            g.floor, g.tower = idf.floor, idf.tower
        else:
            counts = {}
            for c in cams:
                counts[c.floor] = counts.get(c.floor, 0) + 1
            g.floor = sorted(counts, key=lambda f: (-counts[f], elevation.get(f, 0)))[0]
        if not g.tower:                 # the IDF is in no tower: its cameras' tower
            towers = {}
            for c in cams:
                towers[c.tower] = towers.get(c.tower, 0) + 1
            g.tower = sorted(towers, key=lambda t: (-towers[t], t))[0]
    if not groups:
        return out
    out.idfs = len(groups)
    all_codes = code_order(set(k for g in groups.values() for f in g.rows.values() for k in f),
                           codes) if codes else sorted(set(
                               k for g in groups.values() for f in g.rows.values() for k in f))

    # floors used, low to high
    used = set([rack_floor]) if rack_floor in elevation else set()
    for g in groups.values():
        used.add(g.floor)
        used.update(g.rows)
    order = sorted((f for f in used if f in elevation), key=lambda f: elevation[f])
    if rack_floor not in elevation:
        rack_floor = order[0]

    # ---- columns and sides
    towers = sorted(set(g.tower for g in groups.values()), key=lambda t: (t != u"", t))
    if len(towers) == 1:
        sides = [towers, []]
    else:
        half = (len(towers) + 1) // 2
        sides = [towers[:half], towers[half:]]
    side_of = {}
    for s, cols in enumerate(sides):
        for t in cols:
            side_of[t] = s

    def group_rows(g, floor):
        items = sorted(g.rows.get(floor, {}).items(),
                       key=lambda kv: (all_codes.index(kv[0]) if kv[0] in all_codes else 99))
        if per_camera:
            return [(code, 1) for code, n in items for _ in range(n)]
        return items

    # rows per side and floor: outer column first, then inner
    rows_needed = {}
    plan = {}       # (side, floor) -> [(tower, group, [(code, n)], has_box)]
    for s, cols in enumerate(sides):
        for floor in order:
            entries, n = [], 0
            for t in cols:              # outer first
                for g in sorted((g for g in groups.values() if g.tower == t),
                                key=lambda g: g.name):
                    rows = group_rows(g, floor)
                    has_box = g.floor == floor
                    if not rows and not has_box:
                        continue
                    entries.append((t, g, rows, has_box))
                    n += max(len(rows), 1)
            plan[(s, floor)] = entries
            rows_needed[(s, floor)] = n

    # ---- floor bands (bottom of the band = the floor line)
    band_y, band_h = {}, {}
    y = 0.0
    for floor in order:
        n = max([rows_needed.get((s, floor), 0) for s in (0, 1)] + [MIN_ROWS])
        h = PAD_TOP + n * ROW + PAD_BOTTOM
        if floor == rack_floor:
            h += SERVER_H + 6.0
        band_y[floor], band_h[floor] = y, h
        y += h
    top = y

    # ---- column widths (in the column's own frame)
    def side_label(s, floor):
        """'FIRST FLOOR/T1' for the towers of side s with something on the floor."""
        names = []
        for t in sides[s]:
            if t and any(e[0] == t for e in plan[(s, floor)]) and t not in names:
                names.append(t)
        return floor_label(floor, u"/".join(names))

    labels = {}
    for s in (0, 1):
        for k, t in enumerate(sides[s]):
            # the floor names stand in the outer column's margin
            labels[t] = (max(text_width(side_label(s, f), TEXT_FLOOR) for f in order)
                         if k == 0 else 0.0)
    col_groups = {}
    for t in towers:
        col_groups[t] = sorted((g for g in groups.values() if g.tower == t), key=lambda g: g.name)

    def col_frame(t):
        sym = labels[t] + LABEL_GAP + COUNT_W + R
        bus0 = sym + R + BUS_GAP
        box0 = bus0 + LANE * (len(col_groups[t]) - 1) + BOX_GAP
        return sym, bus0, box0, box0 + BOX_W

    # ---- server room in the middle
    lanes = [len([g for g in groups.values() if side_of[g.tower] == s]) for s in (0, 1)]
    rack_w = max(RACK_MIN_W, (lanes[0] + lanes[1]) * LANE + 16.0,
                 text_width(texts.security.split(u"\n")[-1], TEXT_BOX) + 8)
    other_w = RACK_MIN_W if texts.other_racks else 0.0
    left_w = sum(col_frame(t)[3] for t in sides[0]) + COLUMN_GAP * max(len(sides[0]) - 1, 0)
    tel_w = (other_w + 2 * ROOM_PAD + 10.0) if texts.other_racks else 0.0
    server_x0 = left_w + SIDE_GAP + tel_w
    rack_x0 = server_x0 + ROOM_PAD
    rack_x1 = rack_x0 + rack_w
    server_x1 = rack_x1 + (ROOM_PAD + other_w if texts.other_racks else 0.0) + ROOM_PAD
    right_x0 = server_x1 + SIDE_GAP
    right_w = sum(col_frame(t)[3] for t in sides[1]) + COLUMN_GAP * max(len(sides[1]) - 1, 0)
    width = right_x0 + right_w if sides[1] else server_x1 + SIDE_GAP

    ry = band_y[rack_floor] + 5.0
    room_y0, room_y1 = ry, ry + SERVER_H
    rack_y0 = room_y0 + ROOM_PAD
    rack_y1 = rack_y0 + RACK_H

    # ---- columns
    pens = {}
    x = 0.0
    for t in sides[0]:
        pens[t] = _Pen(d, x, False)
        x += col_frame(t)[3] + COLUMN_GAP
    x = width
    for t in sides[1]:
        pens[t] = _Pen(d, x, True)
        x -= col_frame(t)[3] + COLUMN_GAP

    # row y's per side and floor
    for s in (0, 1):
        for floor in order:
            row_top = band_y[floor] + band_h[floor] - PAD_TOP - ROW / 2
            i = 0
            for t, g, rows, has_box in plan[(s, floor)]:
                ys = [row_top - (i + k) * ROW for k in range(max(len(rows), 1))]
                i += max(len(rows), 1)
                g.column = t
                g.side = s
                g.ys += ys[:len(rows)]
                g.rows_at = getattr(g, "rows_at", {})
                g.rows_at[floor] = list(zip(ys, rows))
                if has_box:
                    g.box_y = (ys[0] + ys[-1]) / 2

    # floor lines and names
    for floor in order:
        yb = band_y[floor]
        d.line(-10.0, yb, width + 10.0, yb, FLOORS)
        for s in (0, 1):
            if not sides[s]:
                continue
            if s == 1 and not plan[(1, floor)]:
                continue
            pen = pens[sides[s][0]]
            out.red.append((pen.x(0.0), yb + 1.5, side_label(s, floor), TEXT_FLOOR,
                            pen.align(LEFT)))

    # cameras, buses, boxes
    for t in towers:
        pen = pens[t]
        sym, bus0, box0, box1 = col_frame(t)
        for k, g in enumerate(col_groups[t]):
            g.lane = bus0 + k * LANE
            ys = []
            for floor, items in getattr(g, "rows_at", {}).items():
                for yy, (code, n) in items:
                    cx = pen.x(sym)
                    _symbol(d, cx, yy, code)
                    if n > 1 or not per_camera:
                        d.text(pen.x(sym - R - 1.5), yy, u"%d NOS" % n, TEXT_COUNT,
                               align=pen.align(RIGHT), valign=MIDDLE)
                    pen.line(sym + R, yy, g.lane, yy, WIRING)
                    ys.append(yy)
            if g.box_y is None:         # cannot happen: the box floor is planned
                continue
            ys.append(g.box_y)
            pen.line(g.lane, min(ys), g.lane, max(ys), WIRING)
            pen.line(g.lane, g.box_y, box0, g.box_y, WIRING)
            pen.rect(box0, g.box_y - BOX_H / 2, box1, g.box_y + BOX_H / 2, BOXES)
            d.text(pen.x((box0 + box1) / 2), g.box_y, g.name, TEXT_BOX, align=CENTER,
                   valign=MIDDLE)

    # ---- IDFs to the security rack
    rack_mid = (rack_y0 + rack_y1) / 2
    for s in (0, 1):
        mine = [g for g in groups.values() if g.side == s and g.box_y is not None]
        mine.sort(key=lambda g: (abs(g.box_y - rack_mid), g.name))
        for k, g in enumerate(mine):
            lx = rack_x0 + 8.0 + k * LANE if s == 0 else rack_x1 - 8.0 - k * LANE
            pen = pens[g.column]
            _, _, box0, box1 = col_frame(g.column)
            edge = pen.x(box1)
            if rack_y0 <= g.box_y <= rack_y1:
                end = rack_x0 if s == 0 else rack_x1
                d.line(edge, g.box_y, end, g.box_y, WIRING)
                continue
            ey = rack_y1 if g.box_y > rack_y1 else rack_y0
            d.line(edge, g.box_y, lx, g.box_y, WIRING)
            d.line(lx, g.box_y, lx, ey, WIRING)

    # ---- server room, racks, telephone room
    d.rect(server_x0, room_y0, server_x1, room_y1, ROOMS)
    d.text(server_x0 + 1.5, room_y1 - 1.5, texts.server_room, TEXT_ROOM, valign=TOP)
    d.rect(rack_x0, rack_y0, rack_x1, rack_y1, BOXES)
    d.text((rack_x0 + rack_x1) / 2, rack_mid, texts.security, TEXT_BOX, align=CENTER,
           valign=MIDDLE)
    if texts.other_racks:
        sx0 = rack_x1 + ROOM_PAD
        d.rect(sx0, rack_y0, sx0 + other_w, rack_y1, BOXES)
        d.text(sx0 + other_w / 2, rack_mid, texts.server, TEXT_BOX, align=CENTER,
               valign=MIDDLE)
        tx1 = server_x0 - 10.0
        tx0 = tx1 - other_w - 2 * ROOM_PAD
        d.rect(tx0, room_y0, tx1, room_y1, ROOMS)
        d.text(tx0 + 1.5, room_y1 - 1.5, texts.telephone_room, TEXT_ROOM, valign=TOP)
        d.rect(tx0 + ROOM_PAD, rack_y0, tx1 - ROOM_PAD, rack_y1, BOXES)
        d.text((tx0 + tx1) / 2, rack_mid, texts.telephone, TEXT_BOX, align=CENTER,
               valign=MIDDLE)

    # ---- KEZAD link, note, legend
    bottom = -12.0
    if texts.link:
        lx = (rack_x0 + rack_x1) / 2
        d.line(lx, rack_y0, lx, bottom, WIRING)
        d.line(lx, bottom, lx + 40.0, bottom, WIRING)
        d.text(lx + 1.0, bottom + 0.8, texts.link, TEXT_NOTE)
    y = bottom - 10.0
    if texts.note:
        d.text(0.0, y, texts.note, TEXT_NOTE, valign=TOP)
        y -= 6.0 * (texts.note.count(u"\n") + 1) + 4.0
    d.text(0.0, y, u"LEGEND", TEXT_FLOOR, valign=TOP)
    y -= 10.0
    names = {}
    for c in cameras:
        names.setdefault(c.code, c.type_name)
    for code in all_codes:
        _symbol(d, R, y, code)
        d.text(2 * R + 4.0, y, u"%s - %s" % (code, (names.get(code) or u"").replace(u"_", u" ").upper()),
               TEXT_NOTE, valign=MIDDLE)
        y -= ROW
    out.top = top
    return out
