# -*- coding: utf-8 -*-
import os
import xml.dom.minidom
import zipfile

from estidama import em, em_xlsx, lpd, lpd_xlsx, store

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "..", "Electrical.extension", "lib", "estidama")


# ---------------------------------------------------------------- store

def test_pack_round_trip():
    rows = [[u"Restroom", u"AR,TOILET"], [u"a|b;c\\d", u"caf\u00e9 \u0645"]]
    text = store.pack(rows)
    text.encode("ascii")
    assert store.unpack(text) == rows


# ---------------------------------------------------------------- LPD names

def test_kezad_room_names():
    rules = lpd.RULES
    want = {
        u"Elec. Room": u"Electrical/Mechanical Room", u"FTR": u"Electrical/Mechanical Room",
        u"Fire Fighting Pump Room": u"Electrical/Mechanical Room",
        u"FCC/BMS/Security": u"Electrical/Mechanical Room",
        u"SECURITY RM SERVICE BUILDING": u"Electrical/Mechanical Room",
        u"Service Corridor": u"Corridors", u"Lift Lobby": u"Lobby",
        u"Male Prayer Lobby": u"Lobby", u"Air Lock": u"Lobby",
        u"Main Entrance Lobby": u"Lobby", u"AR": u"Restroom", u"Male Toilets": u"Restroom",
        u"W.C": u"Restroom", u"Toilet Guard House": u"Restroom", u"ADA Fem.": u"Restroom",
        u"Ablution": u"Restroom", u"Guard Room 01": u"Office", u"Office 7": u"Office",
        u"Jan.": u"Storage", u"Waste Room": u"Storage", u"Trash Room": u"Storage",
        u"Pantry": u"Food Preparation Area", u"ST01": u"Stairway", u"Stair 1 (T1)": u"Stairway",
        u"Female Prayer Room": u"Religious Worship", u"Lift": lpd.EXCLUDED,
        u"Green Canopy": lpd.EXCLUDED, u"Terrace": lpd.EXCLUDED, u"Shell & Core": lpd.EXCLUDED,
        u"Meeting": lpd.NOT_SET,
    }
    for name, space_type in want.items():
        assert lpd.classify(name, rules) == space_type, name


def test_emergency_by_name_and_mark():
    words, marks = lpd.EMERGENCY_WORDS, lpd.EMERGENCY_MARKS
    assert lpd.is_emergency(lpd.Light(1, 0, 0, 0, u"Exit Sign", u"Ceiling"), words, marks)
    assert lpd.is_emergency(lpd.Light(1, 0, 0, 0, u"Downlight", u"LED", u"S15"), words, marks)
    assert lpd.is_emergency(lpd.Light(1, 0, 0, 0, u"Downlight_EM", u"LED", u"L1"), words, marks)
    assert not lpd.is_emergency(lpd.Light(1, 0, 0, 0, u"Downlight", u"LED", u"L1"), words, marks)
    assert not lpd.is_emergency(lpd.Light(1, 0, 0, 0, u"Spot", u"LED", u"SP1"), words, marks)


# ---------------------------------------------------------------- LPD rooms

def _square(x0, y0, size):
    return [[(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size)]]


def test_lights_go_to_smallest_room_on_their_storey():
    office = lpd.Room(u"o", u"L2-07", u"Office 7", u"Level 2", 30.0, 50.0, _square(0, 0, 30))
    store_ = lpd.Room(u"s", u"L2-08", u"Store", u"Level 2", 30.0, 5.0, _square(5, 5, 5))
    above = lpd.Room(u"a", u"L3-07", u"Office 7", u"Level 3", 45.0, 50.0, _square(0, 0, 30))
    lights = [lpd.Light(1, 1, 1, 39.0), lpd.Light(2, 7, 7, 39.0), lpd.Light(3, 1, 1, 44.5),
              lpd.Light(4, 50, 50, 39.0), lpd.Light(5, 1, 1, 46.0)]
    found, lonely = lpd.assign(lights, [office, store_, above])
    assert [l.key for l in found[u"o"]] == [1, 3]     # 44.5 is just under level 3
    assert [l.key for l in found[u"s"]] == [2]
    assert [l.key for l in found[u"a"]] == [5]
    assert [l.key for l in lonely] == [4]


def test_rows_summary_and_multiplier():
    setup = lpd.Setup()
    rooms = [lpd.Room(u"r1", u"L3-01", u"Male Toilets", u"Level 3", 0, 10.0, _square(0, 0, 3)),
             lpd.Room(u"r2", u"L3-02", u"Office 1", u"Level 3", 0, 20.0, _square(5, 0, 3)),
             lpd.Room(u"r3", u"L3-03", u"Lift", u"Level 3", 0, 5.0, _square(9, 0, 3)),
             lpd.Room(u"r4", u"L3-04", u"Meeting", u"Level 3", 0, 5.0, _square(13, 0, 3)),
             lpd.Room(u"r5", u"L3-05", u"Store", u"Level 3", 0, 5.0, _square(17, 0, 3))]
    found = {u"r1": [lpd.Light(i, 1, 1, 1, u"DL", u"LED", u"L1") for i in range(4)] +
             [lpd.Light(9, 1, 1, 1, u"DL", u"LED", u"S1")],
             u"r2": [lpd.Light(10 + i, 6, 1, 1, u"Panel", u"600", u"L4") for i in range(6)],
             u"r3": [lpd.Light(20, 10, 1, 1)], u"r4": [lpd.Light(21, 14, 1, 1)]}
    rows = lpd.rows(rooms, found, setup, multipliers={u"Level 3": 2})
    by = dict((r.room.key, r) for r in rows)
    assert by[u"r1"].count == 4 and by[u"r1"].emergency == 1
    assert by[u"r1"].watts == 120 and abs(by[u"r1"].lpd - 12.0) < 1e-9
    assert by[u"r1"].state == lpd.WARN                 # 12 > 9.7
    assert by[u"r3"].counted is False and by[u"r3"].space_type == lpd.EXCLUDED
    assert by[u"r4"].state == lpd.BAD                  # no space type
    assert by[u"r5"].counted is False                  # no lights
    assert by[u"r1"].area_total == 20.0 and by[u"r1"].watts_total == 240
    totals, whole = lpd.summary(rows, setup)
    assert [(t.space_type, t.area, t.watts) for t in totals] == [
        (u"Restroom", 20.0, 240), (u"Office", 40.0, 360)]
    assert not totals[0].passes and totals[1].passes
    assert abs(whole.limit - (20 * 9.7 + 40 * 11.84) / 60) < 1e-9
    # picked by hand and ticked out
    rows = lpd.rows(rooms, found, setup, chosen_types={u"r4": u"Office"}, excluded={u"r2"})
    by = dict((r.room.key, r) for r in rows)
    assert by[u"r4"].space_type == u"Office" and by[u"r4"].counted
    assert not by[u"r2"].counted
    # code watts
    setup = lpd.Setup(code_watts={u"l4": 50})
    rows = lpd.rows(rooms, found, setup)
    assert dict((r.room.key, r) for r in rows)[u"r2"].watts == 300


def test_lpd_workbook_is_valid():
    setup = lpd.Setup(project=u"KEZAD Two")
    rooms = [lpd.Room(u"r1", u"GF-01", u"AR", u"GF", 0, 10.0, _square(0, 0, 3)),
             lpd.Room(u"r2", u"GF-02", u"Office 1", u"GF", 0, 20.0, _square(5, 0, 3))]
    found = {u"r1": [lpd.Light(1, 1, 1, 1, u"DL", u"LED", u"L1"),
                     lpd.Light(2, 1, 1, 1, u"DL", u"LED", u"L2")],
             u"r2": [lpd.Light(3, 6, 1, 1, u"DL", u"LED", u"L4")]}
    rows = lpd.rows(rooms, found, setup)
    wb = lpd_xlsx.build(rows, setup, lpd_xlsx.notes(setup, {}, u"ARCH"))
    sheet = wb.sheets[0]
    assert sheet.value(4, 1) == u"Restroom"
    assert sheet.value(4, 5) == u"L1" and sheet.value(5, 5) == u"L2"
    assert u"B4:B5" in sheet.merges and u"D4:D5" in sheet.merges
    _check_xlsx(wb)


def _check_xlsx(wb, tmp=os.path.join(HERE, "_estidama_test.xlsx")):
    wb.save(tmp)
    try:
        with zipfile.ZipFile(tmp) as z:
            for name in z.namelist():
                if name.endswith(".xml"):
                    xml.dom.minidom.parseString(z.read(name))
    finally:
        os.remove(tmp)


# ---------------------------------------------------------------- EM

def _model():
    b = em.Board
    boards = [b(u"m1", u"MDB-1", 600, 700), b(u"s1", u"SMDB-T/1-F2", 40, 60, u"160AT/250AF"),
              b(u"d1", u"DB-T1-F2-01", 12.5, 20, u"63AT/100AF"),
              b(u"d2", u"DB-T1-F2-03", 7.0, 6, u"32A"),
              b(u"d3", u"LDB-T/1-F2", 8.0, 9, u"40A"),
              b(u"x", u"USMDB-GF", 10, 10, u"", u"EMDB-5")]
    c = em.Circuit
    circuits = [
        c(u"c1", u"m1", u"1", 558, u"T1-CH-01", u"1600A", slot=1),
        c(u"c2", u"m1", u"2", 21, u"T1-CHWP-01 (DUTY)", u"80A", slot=2),
        c(u"c3", u"m1", u"3", 0, u"T1-CHWP-02 (STANDBY)", u"80A", slot=3),
        c(u"c4", u"m1", u"4", 50, u"", u"250A", fed_keys=[u"s1"], slot=4),
        c(u"c5", u"s1", u"1", 20, u"", u"20A", fed_keys=[u"d1"], slot=1),
        c(u"c6", u"s1", u"2", 6, u"", u"20A", fed_keys=[u"d2"], slot=2),
        c(u"c7", u"s1", u"3", 9, u"", u"20A", fed_keys=[u"d3"], slot=3),
        c(u"c8", u"s1", u"4", 9, u"", u"20A", fed_keys=[u"d3"], slot=4),     # fed twice
        c(u"c9", u"m1", u"5", 7.7, u"Jockey Pump", u"32A", slot=5),
        c(u"d1a", u"d1", u"1", 10, u"Sockets", classes=[u"Power"]),
        c(u"d1b", u"d1", u"2", 2, u"Lights", all_lighting=True),
        c(u"d1c", u"d1", u"3", 0.5, u"FCU", names=[u"FCU Isolator"]),
        c(u"d2a", u"d2", u"1", 6, u"Sockets"),
        c(u"d3a", u"d3", u"1", 9, u"Lights", all_lighting=True),
        c(u"xa", u"x", u"1", 10, u"UDB-T/1-G"),
    ]
    return boards, circuits


def test_em_walk_split_and_numbering():
    boards, circuits = _model()
    setup = em.Setup(target=0.0)
    s = em.build(boards, circuits, setup)
    names = [p.name for p in s.points]
    assert names == [u"T1-CH-01", u"T1-CHWP-01 (DUTY)", u"DB-T1-F2-01", u"DB-T1-F2-03",
                     u"LDB-T/1-F2", u"Jockey Pump", u"USMDB-GF"]
    db = s.points[2]
    assert db.parent == u"SMDB-T/1-F2" and db.kw == 12.5 and db.multi
    assert [g for g, _ in db.parts] == [em.LIGHTING, em.POWER, em.AC]
    assert abs(sum(v for _, v in db.parts) - 12.5) < 0.02
    assert s.points[0].parts == [(em.AC, 558)] and s.points[1].parts == [(u"PUMP", 21)]
    # 10 kW rule on the whole board
    assert [r.code for r in s.metered_rows] == [u"EM-01", u"EM-02", u"EM-03", u"EM-04",
                                                u"EM-05", u"EM-06"]
    assert s.metered_rows[2].method == em.MULTI and s.metered_rows[2].first
    assert not s.metered_rows[3].first
    assert [r.point.name for r in s.non_rows] == [u"DB-T1-F2-03", u"LDB-T/1-F2", u"Jockey Pump"]
    checks = u" ".join(c[1] for c in s.checks)
    assert u"Fed from 2 ways" in checks
    assert u"Demand mismatch" in checks          # DB-T1-F2-03: 7 kW on a 6 kW way
    assert s.points[-1].parent == u"EMDB-5"           # stand-in from Fed_By
    assert s.points[-1].kw == 10


def test_em_reaches_target_largest_first():
    boards, circuits = _model()
    setup = em.Setup(target=0.97)
    s = em.build(boards, circuits, setup)
    assert abs(s.percent_before - 601.5 / 624.2) < 1e-9
    assert [p.name for p in s.points if p.added] == [u"LDB-T/1-F2"]     # 8 kW, the largest
    assert s.percent >= 0.97
    assert all(r.method.endswith(u"(added to reach 97%)") for r in s.metered_rows
               if r.point.added)
    hours = setup.hours_year
    assert abs(s.metered_kwh - sum(r.kw for r in s.metered_rows) * hours) < 1e-6


def test_ct_and_models():
    assert em.ct_size(em.amps(u"63AT/100AF")) == 75
    assert em.ct_size(em.amps(u"40A")) == 40
    assert em.ct_size(em.amps(u"160A")) == 200
    assert em.ct_size(em.amps(u"80 A")) == 100
    setup = em.Setup()
    assert setup.model(75) == u"LCTB 5021300075A51"
    assert setup.model(200) == em.TBC and setup.model(None) == em.TBC


def test_em_workbook_is_valid():
    boards, circuits = _model()
    setup = em.Setup(project=u"KEZAD Two")
    s = em.build(boards, circuits, setup)
    wb = em_xlsx.build(s, setup, em_xlsx.notes(s, setup))
    sheet = wb.sheets[0]
    assert sheet.value(12, 5) == u"EM-01" and sheet.value(12, 6) == u"T1-CH-01"
    non_g = [sheet.value(r, 7) for r in range(12, 60) if sheet.value(r, 7)]
    assert any(u"NON" in g for g in non_g)
    _check_xlsx(wb)


def test_window_xaml_parses():
    for name in os.listdir(LIB):
        if name.endswith(".xaml"):
            with open(os.path.join(LIB, name), "rb") as f:
                xml.dom.minidom.parseString(f.read())
