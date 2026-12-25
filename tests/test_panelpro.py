# -*- coding: utf-8 -*-
import xml.dom.minidom
import os

from circuitdesc.describe import LIGHTING, POWER, Circuit
from circuitdesc.spares import SECTION_30MA, SECTION_100MA, BoardPlan, Item
from panelpro import feeder, fill, loadtypes as lt


def _circuit(kind=POWER, old_wiring=None, feeder_=False, labels=("012 ROOM",)):
    wiring = {"MCB": "16", "Circuit_Wire_Size_mm2": "2.5", "DF": "0.5"} \
        if old_wiring is None else old_wiring
    return Circuit(None, "DB-1", "R1", 1, "OLD", list(labels), feeder_,
                   [("SOCKET", 100.0)], None, kind, wiring)


# ---------------------------------------------------------------- load types

def test_classify_lighting_fcu_power():
    types = lt.defaults()
    assert lt.classify(types, True, ["LED"]).name == lt.LIGHTING
    assert lt.classify(types, False, ["Socket", "FCU Isolator"]).name == "AC"
    assert lt.classify(types, False, ["Electric Water Heater"]).name == "WH"
    assert lt.classify(types, False, ["Booster Pump"]).name == "Motor"
    assert lt.classify(types, False, ["Hand Dryer"]).name == "MISC"
    assert lt.classify(types, False, ["Duplex Socket"]).name == lt.POWER


def test_office_df_defaults():
    assert [(t.name, t.df) for t in lt.defaults()] == [
        ("LTG", "0.9"), ("AC", "0.9"), ("WH", "0.7"), ("Motor", "0.7"), ("MISC", "0.7"),
        ("SO", "0.7")]


def test_revit_load_classification_first():
    types = lt.defaults()
    assert lt.classify(types, False, ["Duplex Socket"], ["WH"]).name == "WH"
    assert lt.classify(types, False, ["FCU"], ["Power", "Power"]).name == "AC"
    assert lt.classify(types, False, [], ["LTG; SO"]).name == "SO"   # two: by fixtures


def test_first_matching_type_wins():
    types = [lt.LoadType("A", ["PUMP"], "0.5"), lt.LoadType("B", ["PUMP"], "0.8")]
    assert lt.classify(types, False, ["pump 1"]).name == "A"


def test_dump_load_round_trip_and_complete():
    types = [lt.LoadType("Pumps", ["PUMP", "BOOSTER"], "0.85")]
    back = lt.load(lt.dump(types))
    assert [t.name for t in back] == [lt.LIGHTING, "Pumps", lt.POWER]
    assert back[1].words == ["PUMP", "BOOSTER"] and back[1].df == "0.85"
    assert lt.load(u"")[0].df == "0.9"


def test_df_text():
    assert lt.df_text("0,7") == "0.7"
    assert lt.df_text(".75") == "0.75"
    assert lt.df_text("1") == "1.0"
    assert lt.df_text("abc") == "1.0"
    assert lt.df_text("2") == "1.0"


# ---------------------------------------------------------------- fill boxes

def test_unticked_parts_stay():
    c = fill.apply(_circuit(), {fill.NAME: False, fill.LOADS: False, fill.DFS: False,
                                fill.WIRES: False}, lt.defaults()[-1])
    assert c.new == "OLD"
    assert not fill.changes(c)


def test_df_only():
    c = fill.apply(_circuit(), {fill.DFS: True}, lt.defaults()[-1])
    assert c.wiring == {"MCB": "16", "Circuit_Wire_Size_mm2": "2.5", "DF": "0.7"}
    assert fill.changes(c) == ["D.F 0.7"]


def test_wiring_without_df():
    c = fill.apply(_circuit(), {fill.WIRES: True}, lt.defaults()[-1])
    assert c.wiring["MCB"] == "20" and c.wiring["Circuit_Wire_Size_mm2"] == "4"
    assert c.wiring["DF"] == "0.5"


def test_only_parameters_on_the_circuit_are_written():
    c = fill.apply(_circuit(old_wiring={"MCB": "16"}), {fill.WIRES: True, fill.DFS: True},
                   lt.defaults()[-1])
    assert c.wiring == {"MCB": "20"}


def test_feeder_circuit_kept():
    c = fill.apply(_circuit(feeder_=True), dict(fill.DEFAULT_BOXES), lt.defaults()[-1])
    assert fill.status(c)[0].startswith("Feeds")
    assert c.wiring["DF"] == "0.5"


def test_boxes_text_round_trip():
    boxes = {fill.NAME: True, fill.DFS: True}
    back = fill.boxes_from(fill.boxes_text(boxes))
    assert back[fill.NAME] and back[fill.DFS] and not back[fill.LAYOUT]
    assert not any(fill.boxes_from("none").values())
    assert fill.boxes_from("") == fill.DEFAULT_BOXES


# ---------------------------------------------------------------- board layout options

def _items():
    return [Item(1, 1, 1, SECTION_100MA, 500), Item(2, 2, 1, SECTION_30MA, 2000),
            Item(3, 3, 1, SECTION_30MA, 1500), Item(4, 4, 1, SECTION_30MA, 100)]


def test_no_rcd_means_one_section_and_rcd_not_written():
    p = BoardPlan(None, "DB", _items(), [], [], 12, 3, {1: "X", 2: "Y"}, rcd=False)
    assert set(p.counts) == {SECTION_30MA}
    assert not p.write_rcd


def test_no_balance_keeps_order():
    p = BoardPlan(None, "DB", _items(), [], [], 12, 3, {}, rcd=False, balance=False)
    assert [p.targets[k] for k in (1, 2, 3, 4)] == [1, 2, 3, 4]


# ---------------------------------------------------------------- feeders

def test_feeder_sized_from_table():
    r = feeder.FeederRow(1, "DB-GF-01", 12.0)
    assert r.size.startswith(u"(4X10)") and r.type == "CU/XLPE/SWA/PVC"
    assert r.breaker == "40AT/100AF" and r.can and r.state == feeder.WARN


def test_feeder_same_and_locked():
    r = feeder.FeederRow(1, "DB-1", 12.0)
    same = feeder.FeederRow(1, "DB-1", 12.0, r.size, r.type, r.breaker, r.device)
    assert same.same and not same.can and same.state == feeder.OK
    locked = feeder.FeederRow(1, "DB-1", 12.0, locked=True)
    assert not locked.can


def test_main_board_and_no_load_not_sized():
    assert not feeder.FeederRow(1, "MDB-01", 300.0).can
    assert feeder.FeederRow(1, "SMDB-01", 300.0).can
    assert feeder.FeederRow(1, "DB-1", None).state == feeder.BAD
    assert feeder.FeederRow(1, "DB-1", 5000.0).state == feeder.BAD


# ---------------------------------------------------------------- window

def _window_doc(fonts=None):
    from panelpro import window_ui
    text = window_ui.window_xaml(fonts)
    assert "__FONTS__" not in text and "PANELPRO-THEME" not in text
    return text, xml.dom.minidom.parseString(text.encode("utf-8"))


def test_window_xaml_is_valid_xml_with_every_name():
    from panelpro import window_ui
    for fonts in (None, False):
        _, doc = _window_doc(fonts)
        # names inside templates (box, tick, PART_Track...) belong to the template
        names = [e.getAttribute("x:Name") for e in doc.getElementsByTagName("*")
                 if e.getAttribute("x:Name")[:1].isupper() and
                 not e.getAttribute("x:Name").startswith("PART_")]
        assert len(names) == len(set(names))            # each window name once
        assert not [n for n in window_ui.NAMES if n not in names]


def test_window_static_resources_are_defined_before_use():
    """XamlReader finds a StaticResource only when its key comes earlier in
    the window (theme.xaml first, then the window's own templates)."""
    import re
    text, _ = _window_doc()
    keys = [(m.start(), m.group(1)) for m in re.finditer(r'x:Key="([^"]+)"', text)]
    implicit = set(m.group(1) for m in re.finditer(
        r'<Style TargetType="([A-Za-z]+)"(?![^>]*x:Key)', text))
    for m in re.finditer(r"\{StaticResource ([^}]+)\}", text):
        key = m.group(1).strip()
        if key.startswith("{x:Type"):
            assert key[len("{x:Type"):].strip() in implicit, key
            continue
        assert any(pos < m.start() and k == key for pos, k in keys), key


def test_window_fonts_come_from_the_bundled_folder():
    from panelpro import window_ui
    names = sorted(os.listdir(window_ui.FONTS_DIR))
    assert "OFL.txt" in names and len([n for n in names if n.endswith(".ttf")]) == 5
    uri = window_ui.folder_uri(window_ui.FONTS_DIR)
    assert uri.startswith("file:///") and uri.endswith("/")
    text, _ = _window_doc(window_ui.FONTS_DIR)
    assert ('FontFamily="%s#Barlow, Segoe UI"' % uri) in text
    plain, _ = _window_doc(False)
    assert "file:" not in plain and 'FontFamily="Barlow, Segoe UI"' in plain


def test_tab_three_is_called_rcd_labels():
    _, doc = _window_doc()
    tabs = [t.getAttribute("Text") for t in doc.getElementsByTagName("TextBlock")
            if t.getAttribute("Style") == "{StaticResource TabText}"]
    assert tabs == ["Fill", "Sizing", "RCD labels", "Results"]


def test_preview_shows_every_row_and_the_fill_page_scrolls():
    _, doc = _window_doc()
    grid = [g for g in doc.getElementsByTagName("DataGrid")
            if g.getAttribute("x:Name") == "PreviewGrid"][0]
    assert grid.getAttribute("VerticalScrollBarVisibility") == "Disabled"
    parent, chain = grid.parentNode, []
    while parent is not None and parent.nodeType == parent.ELEMENT_NODE:
        chain.append(parent.getAttribute("x:Name") or parent.tagName)
        parent = parent.parentNode
    assert "FillScroll" in chain
    button = [b for b in doc.getElementsByTagName("Button")
              if b.getAttribute("x:Name") == "FillButton"][0]
    parent, chain = button.parentNode, []
    while parent is not None and parent.nodeType == parent.ELEMENT_NODE:
        chain.append(parent.getAttribute("x:Name") or parent.tagName)
        parent = parent.parentNode
    assert "FillScroll" not in chain                    # the button stays put


def test_progress_text():
    from panelpro import window_ui
    assert window_ui.progress_text(0.0, 0.0) == u"0 %"
    assert window_ui.progress_text(0.5, 1.0) == u"50 %"          # too soon to tell
    assert window_ui.progress_text(0.5, 20.0) == u"50 %, about 20 s left"
    assert window_ui.progress_text(0.25, 60.0) == u"25 %, about 3 min left"
    assert window_ui.progress_text(1.0, 60.0) == u"100 %"


def test_phase_of_circuit_number():
    from panelpro import window_ui
    assert [window_ui.phase_of(n) for n in (u"R1", u"y12", u"B3", u"12", u"R1,Y1,B1", u"", None)] \
        == [u"R", u"Y", u"B", u"", u"", u"", u""]


def test_board_strip_fields():
    from panelpro import window_ui
    items = [Item(1, 1, 1, SECTION_100MA, 500), Item(2, 2, 1, SECTION_30MA, 2000),
             Item(3, 3, 1, SECTION_30MA, 1500), Item(4, 4, 1, SECTION_30MA, 100)]
    p = BoardPlan(None, "DB", items, [], [], 42, 3, {})
    fields, phases = window_ui.board_fields(p)
    labels = [l for l, _ in fields]
    assert labels[0] == u"Board" and fields[0][1] == u"%d ways (was 42)" % p.ways
    assert labels[1:3] == [u"RCD 1", u"RCD 2"]
    assert fields[1][1].startswith(u"100 mA, ") and fields[1][1].endswith(u": 1 + 1 spare")
    assert fields[2][1].startswith(u"30 mA, ") and fields[2][1].endswith(u": 3 + 1 spare")
    assert (u"Spaces", u"%d" % len(p.spaces)) in fields
    assert [ph for ph, _ in phases] == [u"R", u"Y", u"B"]
    one = BoardPlan(None, "DB", _items(), [], [], 12, 3, {}, rcd=False, balance=False)
    fields, phases = window_ui.board_fields(one)
    assert [l for l, _ in fields][:2] == [u"Board", u"Circuits"] and not phases
    assert window_ui.short_rcd(u"RCCB 40A 4P 100mA") == u"100 mA, 40 A 4P"
    assert window_ui.short_rcd(u"odd") == u"odd"


def test_thousands():
    from panelpro import window_ui
    assert [window_ui.thousands(n) for n in (0, 12, 999, 1000, 2040, 1234567)] == \
        [u"0", u"12", u"999", u"1,000", u"2,040", u"1,234,567"]


def test_links_field():
    from panelpro import window_ui
    assert window_ui.links_text(None) == u""
    assert window_ui.links_text(0) == u"None"
    assert window_ui.links_text(1) == u"1 model"
    assert window_ui.links_text(3) == u"3 models"


def test_shift_click_ticks_the_range_between_two_boxes():
    from panelpro import window_ui
    keys = [10, 11, 12, 13, 14]
    assert window_ui.shift_range(keys, 11, 13) == [11, 12, 13]
    assert window_ui.shift_range(keys, 14, 12) == [12, 13, 14]
    assert window_ui.shift_range(keys, None, 12) == [12]
    assert window_ui.shift_range(keys, 99, 12) == [12]   # anchor filtered out
    assert window_ui.shift_range(keys, 12, 12) == [12]


def test_no_room_only_reported_when_load_name_ticked():
    c = fill.apply(_circuit(labels=(None,)), {fill.NAME: False}, lt.defaults()[-1])
    assert fill.status(c) == (u"Same", "ok")
    c = fill.apply(_circuit(labels=(None,)), {fill.NAME: True}, lt.defaults()[-1])
    assert fill.status(c)[1] == "warn" and c.new == "OLD"


def test_pick_cable_and_breaker_by_hand():
    r = feeder.FeederRow(1, "DB-1", 5.0)
    assert r.cable_choice() in feeder.cable_options()
    assert r.breaker_choice() in feeder.breaker_options()
    r.choose(cable=u"(4X25)mm² +(1X16)mm²", breaker=feeder.breaker_option(63))
    assert r.size == u"(4X25)mm² +(1X16)mm²" and r.breaker == "63AT/100AF"
    assert r.manual and r.can and r.cable_text.startswith(u"(4X25)")


def test_pick_by_hand_with_no_load_needs_both():
    r = feeder.FeederRow(1, "DB-1", None)
    r.choose(breaker=feeder.breaker_option(32))
    assert not r.can
    r.choose(cable=feeder.cable_options()[0])
    assert r.can


def test_locked_row_shows_what_it_has_and_main_board_not_editable():
    r = feeder.FeederRow(1, "DB-1", 5.0, u"(4X25)mm²", u"CU/XLPE/SWA/PVC", u"63AT/100AF",
                         u"MCCB", locked=True)
    assert r.size == u"(4X25)mm²" and r.breaker == "63AT/100AF" and not r.can
    m = feeder.FeederRow(1, "MDB-1", 300.0)
    m.choose(cable=feeder.cable_options()[0])
    assert not m.can and not m.editable


def _wired(watts, kind=POWER, loads=2):
    c = _circuit(kind=kind, labels=("012 ROOM",) * loads, old_wiring={"MCB": "", "Circuit_Wire_Size_mm2": "",
                                        "Earth_Wire_Size_mm2": "", "Circuit_Type": "",
                                        "Circuit_Wire_Rating": "", "DF": ""})
    c.watts = watts
    return c


def test_ring_above_the_limit():
    c = fill.apply(_wired(1800.0), {fill.WIRES: True}, lt.defaults()[-1], 1600.0)
    assert c.wiring["MCB"] == "32" and c.wiring["Circuit_Type"] == "RING"
    assert c.wiring["Circuit_Wire_Size_mm2"] == "2X4" and c.wiring["Circuit_Wire_Rating"] == "41.7(8.1)"
    c = fill.apply(_wired(1600.0), {fill.WIRES: True}, lt.defaults()[-1], 1600.0)
    assert c.wiring["MCB"] == "20" and c.wiring["Circuit_Type"] == "RAD"
    c = fill.apply(_wired(5000.0, LIGHTING), {fill.WIRES: True}, lt.defaults()[0], 1600.0)
    assert c.wiring["Circuit_Type"] == "RAD"          # lighting is never a ring
    c = fill.apply(_wired(3640.0, loads=1), {fill.WIRES: True}, lt.defaults()[-1], 1600.0)
    assert c.wiring["MCB"] == "20" and c.wiring["Circuit_Type"] == "RAD"   # one load


def test_ring_limit_text():
    assert fill.ring_limit("2000") == 2000.0
    assert fill.ring_limit("abc") == fill.RING_ABOVE_W
