# -*- coding: utf-8 -*-
from cctv import model as m
from cctv.excel import workbook
from cctv.riser import BOXES, riser_layout


def cam(i, floor, elev, idf=u"", code_name=u"CCTV_Camera Recognition", tower=u"T1",
        mark=u"", x=0.0, y=0.0):
    return m.Camera(i, code_name, m.type_code(code_name), floor, elev, x, y, panel=idf,
                    mark=mark, tower=tower)


def test_type_codes():
    assert m.type_code(u"CCTV_Camera Recognition") == u"R"
    assert m.type_code(u"CCTV_Camera Detection") == u"D"
    assert m.type_code(u"CCTV Camera Identification WP") == u"I"
    assert m.type_code(u"Camera Xyz") == u"X"
    codes = m.parse_codes(u"recognition=REC\ndetection = DET")
    assert m.type_code(u"CCTV_Camera Recognition", codes) == u"REC"
    assert m.parse_codes(u"") == list(m.DEFAULT_CODES)


def test_floor_labels_and_towers():
    assert m.floor_name(u"GROUND FLOOR LVL") == u"GROUND FLOOR"
    assert m.floor_label(u"First Floor Level", u"T1") == u"FIRST FLOOR/T1"
    assert m.guess_tower(u"Building 1") == u"T1"
    assert m.guess_tower(u"Tower-02") == u"T2"
    assert m.guess_tower(u"Parts GF & 1st 01") == u""
    assert m.parse_towers(m.towers_text({u"Building 1": u"T1"})) == {u"Building 1": u"T1"}


def test_tower_at_uses_setup_then_name():
    square = [(0, 0), (10, 0), (10, 10), (0, 10)]
    boxes = [(u"Building 1", square)]
    assert m.tower_at(5, 5, boxes, {}) == u"T1"
    assert m.tower_at(5, 5, boxes, {u"Building 1": u""}) == u""
    assert m.tower_at(50, 5, boxes, {}) == u""


def test_idf_is_panel_then_mark():
    assert cam(1, u"L1", 0, idf=u"IDF-1", mark=u"IDF-2").idf == u"IDF-1"
    assert cam(1, u"L1", 0, mark=u"IDF-2").idf == u"IDF-2"


def test_counts_and_checks():
    idfs = [m.Idf(u"IDF-1ST-01", u"L1", 4.0, 0, 0, u"T1"), m.Idf(u"IDF-1ST-02", u"L1", 4.0, 100, 0)]
    cams = [cam(1, u"L1", 4.0, u"IDF-1ST-01"), cam(2, u"L1", 4.0, u"IDF-1ST-01"),
            cam(3, u"L1", 4.0, code_name=u"CCTV_Camera Detection", x=90),
            cam(4, u"L2", 8.0, u"IDF-1ST-01", mark=u"IDF-X")]
    rows = m.count_rows(cams)
    assert rows[0].floor == u"L2"
    assert [r.total for r in rows] == [1, 2, 1]
    assert m.totals(cams) == {u"R": 3, u"D": 1}
    checks = dict((k.camera.id, k) for k in m.checks(cams, idfs))
    assert checks[3].suggestion == u"IDF-1ST-02"          # nearest on its floor
    assert checks[4].suggestion == u"IDF-1ST-01"          # its circuit's panel
    assert 1 not in checks


def _sample():
    floors = [(u"GROUND FLOOR LVL", 0.0), (u"FIRST FLOOR LVL", 4.5), (u"SECOND FLOOR LVL", 8.0)]
    idfs = [m.Idf(u"IDF-1ST-01", u"FIRST FLOOR LVL", 4.5, 0, 0, u"T1"),
            m.Idf(u"IDF-1ST-02", u"FIRST FLOOR LVL", 4.5, 0, 0, u"T2"),
            m.Idf(u"IDF-SC-01", u"GROUND FLOOR LVL", 0.0, 0, 0, u"")]
    cams = []
    for t in (u"1", u"2"):
        for f, e in floors[1:]:
            for k in range(3):
                cams.append(cam(len(cams) + 1, f, e, u"IDF-1ST-0" + t, tower=u"T" + t))
    cams.append(cam(99, u"GROUND FLOOR LVL", 0.0, u"IDF-SC-01", tower=u""))
    cams.append(cam(100, u"GROUND FLOOR LVL", 0.0))       # no IDF
    return floors, cams, idfs


def test_riser_draws_every_idf_and_floor():
    floors, cams, idfs = _sample()
    r = riser_layout(floors, cams, idfs, u"GROUND FLOOR LVL", codes=m.DEFAULT_CODES)
    assert (r.idfs, r.cameras, r.skipped) == (3, 13, 1)
    texts = [t.text for t in r.drawing.texts]
    for name in (u"IDF-1ST-01", u"IDF-1ST-02", u"IDF-SC-01"):
        assert name in texts
    assert u"6 NOS" not in texts and u"3 NOS" in texts
    red = [t[2] for t in r.red]
    assert u"FIRST FLOOR/T1" in red and u"FIRST FLOOR/T2" in red and u"GROUND FLOOR" in red
    # 3 IDF boxes + security, server and telephone racks in magenta
    assert len([l for l in r.drawing.lines if l.style == BOXES]) == 6 * 4


def test_riser_per_camera_and_no_crossing_lanes():
    floors, cams, idfs = _sample()
    r = riser_layout(floors, cams, idfs, u"GROUND FLOOR LVL", per_camera=True)
    symbols = [t for t in r.drawing.texts if t.text == u"R"]
    assert len(symbols) >= 13                     # one per camera (+ the legend)
    vertical = [l for l in r.drawing.lines if l.style == u"CCTV Wiring" and l.x1 == l.x2]
    horizontal = [l for l in r.drawing.lines if l.style == u"CCTV Wiring" and l.y1 == l.y2]
    assert vertical and horizontal


def test_excel_count_sheet():
    floors, cams, idfs = _sample()
    wb = workbook(cams, m.DEFAULT_CODES)
    count = wb.sheets[0]
    assert count.value(3, 1) == u"Floor"
    last = max(r for r, c in count.cells)
    assert count.value(last, 1) == u"TOTAL"
    assert count.value(last, 5) == len(cams)


def test_hull_and_inside():
    outline = m.hull([(0, 0), (10, 0), (10, 10), (0, 10), (5, 5), (0, 0)])
    assert len(outline) == 4
    assert m.inside(outline, 5, 5) and not m.inside(outline, 11, 5)
    assert m.inside(outline, 10.3, 5, 0.5)


def test_riser_has_no_legend_or_note():
    floors, cams, idfs = _sample()
    texts = u" ".join(t.text for t in riser_layout(floors, cams, idfs, u"GROUND FLOOR LVL")
                      .drawing.texts)
    assert u"LEGEND" not in texts and u"MILESTONE" not in texts
