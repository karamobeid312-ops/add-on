# -*- coding: utf-8 -*-
import pytest

from circuitdesc.spares import SECTION_30MA, SECTION_100MA
from panelpro import isolator as iso


def test_parse_amps():
    assert iso.parse_amps(u"63AT/100AF") == 63
    assert iso.parse_amps(u"MCCB 40AT") == 40
    assert iso.parse_amps(u"") is None
    assert iso.parse_amps(None) is None


def test_texts_like_office_schedule():
    assert iso.isolator_text(63, True) == u"63A, TP&N ISOLATOR"
    assert iso.isolator_text(40, False) == u"40A, DP ISOLATOR"
    assert iso.rcd_text(63, SECTION_30MA, True) == u"63A, 3ph, 30mA"
    assert iso.rcd_text(40, SECTION_100MA, True) == u"40A, 3ph, 100mA"


def test_rccb_rounds_up():
    assert iso.rccb_amps(63) == 63
    assert iso.rccb_amps(50) == 63
    assert iso.rccb_amps(160) == 160


def test_one_section_takes_the_whole_board():
    blocks = iso.blocks([(SECTION_30MA, 1, 1, 100), (SECTION_30MA, 5, 1, 100)], 30)
    assert [(b.section, b.first, b.last) for b in blocks] == [(SECTION_30MA, 1, 30)]


def test_two_sections_split_at_power_start():
    circuits = [(SECTION_100MA, 1, 1, 50), (SECTION_100MA, 2, 1, 50),
                (SECTION_30MA, 7, 1, 400), (SECTION_30MA, 8, 3, 400)]
    blocks = iso.blocks(circuits, 24)
    assert [(b.section, b.first, b.last) for b in blocks] == \
        [(SECTION_100MA, 1, 6), (SECTION_30MA, 7, 24)]


def test_mixed_sections_refused():
    with pytest.raises(ValueError):
        iso.blocks([(SECTION_100MA, 1, 1, 0), (SECTION_30MA, 2, 1, 0),
                    (SECTION_100MA, 3, 1, 0)], 12)


def test_board_iso_rcd_from_main_breaker():
    blocks = iso.blocks([(SECTION_100MA, 1, 1, 50), (SECTION_30MA, 7, 1, 400)], 24)
    b = iso.BoardIso(1, u"DB-1", u"63AT/100AF", True, blocks, 24)
    assert b.isolator == u"63A, TP&N ISOLATOR"
    assert [x.text for x in b.blocks] == [u"63A, 3ph, 100mA", u"63A, 3ph, 30mA"]
    b.set_text("rcd2", u"40A, 3ph, 30mA")
    assert b.blocks[1].text == u"40A, 3ph, 30mA" and b.edited


def test_board_iso_no_main_sizes_from_load():
    blocks = iso.blocks([(SECTION_30MA, 1, 1, 30000)], 12)
    b = iso.BoardIso(1, u"DB-1", u"", True, blocks, 12)
    assert b.isolator == u""
    assert b.blocks[0].text == u"63A, 3ph, 30mA"       # 43 A -> 63 A RCCB
    assert b.status()[1] == iso.WARN


def test_column_under_heading():
    # header columns are wider than the body ones: map by position
    assert iso.column_at([1.0, 1.0, 2.0], 1, [0.5, 0.5, 1.0, 1.0, 1.0]) == 2
    assert iso.column_at([1.0], 0, [1.0, 1.0]) == 0
    assert iso.find_column([[u"", u"INCOMER RATING", u"BUSBAR SECTION /RCD"]],
                           iso.RCD_WORDS) == (0, 2)
    assert iso.find_column([[u"INCOMING CABLE:"]], iso.INCOMER_WORDS) is None


def test_slot_text():
    labels = dict((s, u"%s%d" % (u"RYB"[(s - 1) % 3], (s - 1) // 3 + 1)) for s in range(1, 7))
    assert iso.Block(SECTION_30MA, 1, 6).slots_text(labels) == u"R1 - B2"
    assert iso.Block(SECTION_30MA, 1, 6).slots_text() == u"slots 1-6"


def test_mixed_board_laid_out_first_is_writable():
    class Plan(object):
        moved = [1, 2, 3]
    blocks = iso.blocks([(SECTION_100MA, 1, 1, 50), (SECTION_30MA, 7, 1, 400)], 24)
    b = iso.BoardIso(1, u"DB-SITE-01", u"63AT/100AF", True, blocks, 24)
    b.layout = Plan()
    text, state = b.status()
    assert b.can and state == iso.WARN and u"3 circuits move" in text
