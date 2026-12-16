# -*- coding: utf-8 -*-
import os

from lod import keyplan, placeviews, project, studio, table


def test_rule_rows_round_trip():
    for rule in keyplan.DEFAULT_RULES:
        assert keyplan.row_rule(keyplan.rule_row(rule)) == rule


def test_row_without_words_or_name_is_dropped():
    assert keyplan.row_rule({"parameter": "KP A", "on": "", "also": "", "off": ""}) is None
    assert keyplan.row_rule({"parameter": "", "on": "Tower 1"}) is None
    assert keyplan.row_rule({"parameter": "North", "always": True}) == \
        {"parameter": "North", "always": True}
    assert keyplan.row_rule({"parameter": "KP A", "on": "Block A, Block 1", "off": "Roof"}) == \
        {"parameter": "KP A", "on_if_any": ["Block A", "Block 1"], "off_if_any": ["Roof"]}


def test_seed_keeps_rules_of_the_title_block_and_adds_its_other_parameters():
    rows = keyplan.seed_rows(keyplan.DEFAULT_RULES, ["North Sign", "KP Villa A"])
    assert [r["parameter"] for r in rows] == ["North Sign", "KP Villa A"]
    assert rows[0]["always"] and not rows[1]["on"]


def test_empty_rules_stay_empty():
    assert keyplan.parse_rules(keyplan.dump_rules([])) == []


def test_scope_rules():
    rules = [(u"Block A", u"SB-A"), (u"Part 1, Part 01", u"SB-P1")]
    assert studio.scope_box_for(u"Power Plan - Block A - GF", rules) == u"SB-A"
    assert studio.scope_box_for(u"Lighting - Part 01", rules) == u"SB-P1"
    assert studio.scope_box_for(u"Lighting - Part 12", rules) is None
    assert studio.parse_scope_rules(studio.dump_scope_rules(rules)) == rules
    assert studio.parse_scope_rules(u"") == studio.DEFAULT_SCOPE_RULES
    assert studio.parse_scope_rules(u"[]") == []
    # KEZAD defaults unchanged
    assert studio.scope_box_for(u"Power Plan - Tower 1 - 3rd Floor") == u"Building 1"


def test_place_views_project_words():
    placeviews.configure(u"Clubhouse", u"Villa", u"Palm Project - ")
    a = placeviews.fingerprint(u"Palm Project - Villa 3 - Power Plan - Ground Floor")
    b = placeviews.fingerprint(u"Power Layout Villa 3 Ground Floor Plan")
    c = placeviews.fingerprint(u"Power Layout Villa 4 Ground Floor Plan")
    assert a == b and a != c
    assert placeviews.fingerprint(u"Clubhouse Power Plan")[0] == u"clubhouse"
    placeviews.configure()


def test_custom_headings():
    rows = [[u"No", u"Dwg Ref", u"Drawing Name", u"Issue"],
            [1, u"P-100-01", u"Ground floor power", 2]]
    t = table.read_rows(rows, u"x", {"number": u"Dwg Ref", "title": u"Drawing Name",
                                     "rev": u"Issue"})
    assert [(d.number, d.title, d.rev) for d in t.drawings] == [(u"P-100-01",
                                                                 u"Ground floor power", u"002")]


def test_project_file_round_trip(tmp_path):
    lod = os.path.join(str(tmp_path), u"My LOD.xlsx")
    assert project.load(lod) is None
    path = project.save(lod, {"title_prefix": u"Palm - ", "keyplan_rules": u"[]",
                              "lod_path": u"ignored"})
    assert path.endswith(u"My LOD.lodstudio.json")
    merged, found = project.merged({"title_prefix": u"KEZAD", "rev_param": u"X"}, lod)
    assert found and merged["title_prefix"] == u"Palm - " and merged["rev_param"] == u""
    assert project.path_for(u"") == u""
