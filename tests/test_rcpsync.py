# -*- coding: utf-8 -*-
from rcpsync import match as m

FA, LF, GM, COM = ("OST_FireAlarmDevices", "OST_LightingFixtures", "OST_GenericModel",
                   "OST_CommunicationDevices")


def fx(key, cat, family, x, y, z=9.0, floor=u"L1", type_name=u"T", angle=0.0, hosted=False):
    return m.Fixture(key, cat, cat, family, type_name, x, y, z, angle, floor, hosted)


def test_guess_by_name_and_group():
    host = {u"DM_EL_FA_Smoke Detector": FA, u"DM_EL_LF_Downlight": LF,
            u"DM_EL_COM_Ceiling Speaker": COM}
    assert m.guess_target(FA, u"Smoke Detector", u"Std", host) == u"DM_EL_FA_Smoke Detector"
    assert m.guess_target(LF, u"Downlight - Round", u"150", host) == u"DM_EL_LF_Downlight"
    assert m.guess_target(GM, u"Ceiling Speaker", u"", host) == u"DM_EL_COM_Ceiling Speaker"
    # an arch light with no name like yours: any of your lights
    assert m.guess_target(LF, u"Linear Profile", u"2400", host) == m.SAME
    # a generic model unlike any of yours is not used
    assert m.guess_target(GM, u"Access Panel", u"600", host) == m.SKIP
    # same family name: taken as it is
    assert m.guess_target(GM, u"DM_EL_LF_Downlight", u"x", host) == u"DM_EL_LF_Downlight"


def test_guess_map_keeps_valid_saved_choice():
    host = [fx(1, LF, u"Mine Downlight", 0, 0)]
    arch = [fx(10, LF, u"Downlight", 0, 0), fx(11, LF, u"Panel", 0, 0)]
    saved = {u"Downlight : T": m.SKIP, u"Panel : T": u"Gone family"}
    out = m.guess_map(arch, host, saved)
    assert out[u"Downlight : T"] == m.SKIP
    assert out[u"Panel : T"] in (m.SAME, u"Mine Downlight")
    assert m.parse_map(m.map_text(out)) == out


def test_pair_closest_first_one_to_one():
    host = [fx(1, LF, u"A", 0, 0), fx(2, LF, u"A", 5, 0)]
    arch = [fx(10, LF, u"X", 1, 0), fx(11, LF, u"X", 4, 0), fx(12, LF, u"X", 30, 0)]
    r = m.pair(host, arch, {u"X : T": u"A"}, radius=10.0)
    got = sorted((p.host.key, p.arch.key) for p in r.pairs)
    assert got == [(1, 10), (2, 11)]
    assert [a.key for a in r.lonely_arch] == [12]
    assert r.lonely_host == []


def test_pair_respects_floor_radius_and_map():
    host = [fx(1, LF, u"A", 0, 0, floor=u"L1"), fx(2, FA, u"SD", 0, 0, floor=u"L1"),
            fx(3, LF, u"A", 0, 0, floor=u"L2")]
    arch = [fx(10, LF, u"X", 2, 0, floor=u"L1"), fx(11, GM, u"Smoke", 1, 0, floor=u"L1"),
            fx(12, LF, u"X", 20, 0, floor=u"L2")]
    targets = {u"X : T": m.SAME, u"Smoke : T": u"SD"}
    r = m.pair(host, arch, targets, radius=10.0)
    got = sorted((p.host.key, p.arch.key) for p in r.pairs)
    assert got == [(1, 10), (2, 11)]
    assert [h.key for h in r.lonely_host] == [3]
    assert [a.key for a in r.lonely_arch] == [12]


def test_relevant_arch_by_category():
    host = [fx(1, LF, u"A", 0, 0), fx(2, FA, u"SD", 0, 0)]
    arch = [fx(10, LF, u"X", 0, 0), fx(11, GM, u"Smoke", 0, 0), fx(12, GM, u"Chair", 0, 0)]
    targets = {u"X : T": m.SAME, u"Smoke : T": u"SD", u"Chair : T": m.SKIP}
    assert [a.key for a in m.relevant_arch(arch, host, targets, {FA})] == [11]
    assert [a.key for a in m.relevant_arch(arch, host, targets, {FA, LF})] == [10, 11]


def test_turn_between():
    assert m.turn_between(0, 90) == 90
    assert m.turn_between(0, 180) == 0
    assert m.turn_between(10, 0) == -10
    assert m.turn_between(0, 270) == 90
    assert m.turn_between(350, 5) == 15


def test_moves_unhosted_and_hosted():
    tol = 10.0 / m.FT
    h = fx(1, LF, u"A", 0, 0, z=9.0)
    a = fx(10, LF, u"X", 1, 0, z=9.5)
    mv = m.Move(m.Pair(h, a, 1.0))
    assert mv.needed and mv.dx == 1 and mv.dz == 0.5 and mv.state == m.OK
    assert m.Move(m.Pair(h, a, 1.0), use_height=False).dz == 0.0
    # hosted: moves in plan only, flagged when the ceiling height changed
    hh = fx(2, LF, u"A", 0, 0, z=9.0, hosted=True)
    mv = m.Move(m.Pair(hh, a, 1.0))
    assert mv.dz == 0.0 and mv.dx == 1 and mv.state == m.WARN and u"+152" in mv.status
    # in place within 10 mm
    near = fx(11, LF, u"X", 0.5 * tol, 0, z=9.0)
    mv = m.Move(m.Pair(h, near, 0.0))
    assert not mv.needed and mv.status == u"In place"


def test_turn_only_same_family():
    h = fx(1, FA, u"Mine SD", 0, 0, angle=0.0)
    other = fx(10, FA, u"Arch Smoke", 1, 0, angle=37.0)
    same = fx(11, FA, u"Mine SD", 1, 0, angle=37.0)
    assert m.Move(m.Pair(h, other, 1.0)).turn == 0.0
    assert round(m.Move(m.Pair(h, same, 1.0)).turn) == 37
