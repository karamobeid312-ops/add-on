# -*- coding: utf-8 -*-
from circuitdesc.spares import (
    SECTION_100MA as S1, SECTION_30MA as S2, BoardPlan, Item, rcd_text, spares_needed, ways_for,
)


def board(items, spares=(), spaces=(), max_slots=42, rcds=None):
    return BoardPlan(None, u"DB", items, spares, spaces, max_slots, 3, rcds)


def singles(sections, load=1000.0):
    """Single-pole circuits in slots 1, 2, 3... of the given sections."""
    return [Item(i + 1, i + 1, 1, s, load) for i, s in enumerate(sections)]


def test_spares_ten_percent_rounded_up():
    assert [spares_needed(n) for n in (0, 1, 10, 11, 29)] == [0, 1, 1, 2, 3]


def test_ways_twelve_then_by_six():
    assert ways_for(3) == 12 and ways_for(12) == 12 and ways_for(13) == 18
    assert ways_for(25) == 30 and ways_for(32) == 36 and ways_for(36) == 36
    assert ways_for(37) == 42 and ways_for(43) == 48


def test_board_bigger_than_42_ways_is_flagged():
    plan = board(singles([S2] * 40))
    assert plan.ways == 48 and plan.too_big and u"SPLIT THE BOARD" in plan.text()


def test_rcd_from_the_section_load():
    assert rcd_text(10000, S1) == u"RCCB 25A 4P 100mA"          # 14.4 A
    assert rcd_text(20000, S2) == u"RCCB 40A 4P 30mA"           # 28.9 A
    assert rcd_text(40000, S2) == u"RCCB 63A 4P 30mA"           # 57.7 A
    assert rcd_text(9000, S1, per_way=1) == u"RCCB 40A 2P 100mA"  # 39.1 A single phase
    assert rcd_text(500000, S2) == u"RCCB 125A 4P 30mA"         # biggest there is


def test_lighting_and_fcu_first_then_power_on_a_new_way():
    # slots 1..7: power, light, power, light, light, power, fcu
    plan = board(singles([S2, S1, S2, S1, S1, S2, S1]))
    t = plan.targets
    assert sorted(t[k] for k in (2, 4, 5, 7)) == [1, 2, 3, 4]   # section 1 first
    assert plan.spare_slots[S1] == [5]                          # 1 spare for 4 circuits
    assert sorted(t[k] for k in (1, 3, 6)) == [7, 8, 9]         # section 2 on a new way
    assert plan.spare_slots[S2] == [10]
    assert plan.ways == 12 and plan.slots == 12
    assert plan.spaces == [6, 11, 12]
    assert plan.changed and len(plan.moved) == 7


def test_section_rcds_and_text():
    plan = board(singles([S1] * 3 + [S2] * 3, load=5000.0))
    assert plan.rcds == {S1: u"RCCB 25A 4P 100mA", S2: u"RCCB 25A 4P 30mA"}
    assert plan.text() == (u"12 ways (was 42), RCCB 25A 4P 100mA: 3 circuits + 1 spare, "
                           u"RCCB 25A 4P 30mA: 3 circuits + 1 spare, 4 spaces, "
                           u"R/Y/B 10.0/10.0/10.0 kVA, 3 circuits moved")


def test_three_pole_circuit_starts_on_a_way():
    items = [Item(1, 1, 1, S2), Item(2, 2, 3, S2), Item(3, 5, 1, S2)]
    plan = board(items)
    assert plan.targets[2] == 1                     # the 3-pole one on the first row
    assert sorted([plan.targets[1], plan.targets[3]]) == [4, 5]
    assert plan.spare_slots[S2] == [6]


def test_only_power():
    plan = board(singles([S2] * 29))
    assert S1 not in plan.rcds
    assert plan.spare_slots[S2] == [30, 31, 32] and plan.ways == 36
    assert plan.spaces == [33, 34, 35, 36] and not plan.moved


def test_nothing_to_do_twice():
    first = board(singles([S2, S1, S2, S1]))
    items = [Item(i.key, first.targets[i.key], 1, i.section, i.load_va) for i in first.items]
    again = BoardPlan(None, u"DB", items, first.new_spares, first.spaces, first.slots, 3,
                      first.rcds)
    assert not again.changed


def test_empty_board_left_alone():
    assert not board([]).changed


def test_a_section_takes_at_least_six_slots():
    plan = board(singles([S1, S1, S2, S2]))
    assert sorted([plan.targets[1], plan.targets[2]]) == [1, 2]
    assert plan.spare_slots[S1] == [3]
    assert min(plan.targets[3], plan.targets[4]) >= 7       # section 2 from way 7
    assert len(plan.spare_slots[S2]) == 1 and plan.spare_slots[S2][0] >= 7


def test_a_long_section_is_not_padded():
    plan = board(singles([S1] * 8 + [S2]))
    assert plan.spare_slots[S1] == [9]
    assert plan.targets[9] >= 10 and plan.targets[9] <= 12  # right after section 1


def test_phases_balanced():
    loads = [3000, 1000, 1000, 1000, 500, 500]
    items = [Item(i + 1, i + 1, 1, S2, va) for i, va in enumerate(loads)]
    plan = board(items)
    assert plan.phase_loads == [3000.0, 2000.0, 2000.0]
    assert (plan.targets[1] - 1) % 3 == 0           # the 3 kW circuit alone on R


def test_balanced_with_six_circuits_on_a_three_phase_board():
    plan = board(singles([S2] * 6, load=1000.0))
    assert plan.phase_loads == [2000.0, 2000.0, 2000.0]


def test_spares_dropped_to_fit_42_ways():
    from circuitdesc.spares import BoardPlan, Item, fitted, SECTION_100MA as A, SECTION_30MA as B
    items = [Item(i, i, 1, A, 100) for i in range(1, 21)] + \
        [Item(100 + i, 20 + i, 1, B, 100) for i in range(1, 19)]
    plain = BoardPlan(None, "x", items, [], [], 42, 3, {}, balance=False)
    assert plain.too_big
    plan = fitted(lambda cut: BoardPlan(None, "x", items, [], [], 42, 3, {}, balance=False,
                                        spare_cut=cut))
    assert not plan.too_big and plan.ways == 42
    assert u"dropped to fit 42" in plan.text()


def test_board_too_big_even_without_spares_stays_too_big():
    from circuitdesc.spares import BoardPlan, Item, fitted, SECTION_30MA as B
    items = [Item(i, i, 1, B, 100) for i in range(1, 46)]
    plan = fitted(lambda cut: BoardPlan(None, "x", items, [], [], 42, 3, {}, spare_cut=cut))
    assert plan.too_big and not plan.new_spares
