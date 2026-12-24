from revclouds import clouds as rc


def revs():
    return [rc.Rev(1, 1, u"001", u"Issued for Approval / CD", u"01.10.26", issued=True),
            rc.Rev(2, 2, u"002", u"Issued for Approval / DD", u"20.12.26"),
            rc.Rev(3, 3, u"003", u"For Construction")]


def clouds():
    return [
        rc.Cloud(10, 1, 100, u"E-101 - Power", True, [(u"E-101", u"Power")], u"old"),
        rc.Cloud(11, 2, 200, u"Level 1 Lighting", False, [(u"E-102", u"Lighting")]),
        rc.Cloud(12, 2, 300, u"Working view", False, []),
        rc.Cloud(13, 3, 100, u"E-101 - Power", True, [(u"E-101", u"Power")], grouped=True),
    ]


def keys(items):
    return [c.key for c in items]


def test_scopes():
    cs = clouds()
    assert len(rc.pick(cs)) == 4
    assert sorted(keys(rc.pick(cs, rc.ON_SHEETS))) == [10, 13]
    assert sorted(keys(rc.pick(cs, rc.IN_VIEWS))) == [11, 12]
    assert sorted(keys(rc.pick(cs, rc.THIS_SHEET, active_view=100, active_sheet=u"E-101"))) \
        == [10, 13]
    # a sheet also shows the clouds of the views placed on it
    assert keys(rc.pick(cs, rc.THIS_SHEET, active_view=999, active_sheet=u"E-102")) == [11]
    assert keys(rc.pick(cs, rc.SELECTED, selected={12})) == [12]
    assert sorted(keys(rc.pick(cs, rev_key=2))) == [11, 12]
    assert keys(rc.pick(cs, text=u"lighting")) == [11]
    assert keys(rc.pick(cs, text=u"OLD")) == [10]


def test_plan_moves_to_newest_and_unlocks_issued():
    ch = dict((c.cloud.key, c) for c in rc.plan(clouds(), revs(), 3))
    assert ch[13].status == u"Already like this" and not ch[13].needed
    assert ch[10].needed and ch[10].state == rc.WARN      # rev 1 is issued
    assert ch[11].needed and ch[11].state == rc.OK
    assert rc.unlock_list(list(ch.values()), revs()) == [1]


def test_plan_without_unlock_leaves_issued_alone():
    ch = dict((c.cloud.key, c) for c in rc.plan(clouds(), revs(), 3, unlock=False))
    assert ch[10].state == rc.BAD and not ch[10].needed
    assert u"issued" in ch[10].status


def test_plan_to_issued_revision_needs_unlock():
    ch = dict((c.cloud.key, c) for c in rc.plan(clouds(), revs(), 1, unlock=False))
    assert ch[11].state == rc.BAD
    ch = rc.plan(clouds(), revs(), 1)
    assert rc.unlock_list(ch, revs()) == [1]


def test_comments_only_keeps_revision():
    ch = dict((c.cloud.key, c) for c in rc.plan(clouds(), revs(), None, comments=u"old"))
    assert not ch[10].needed            # already 'old'
    assert ch[11].needed and ch[11].rev_key == 2
    assert ch[13].state == rc.WARN       # grouped


def test_nothing_to_change():
    assert not any(c.needed for c in rc.plan(clouds(), revs(), None))


def test_rev_label():
    assert revs()[0].label == u"Seq 1  -  Rev 001  -  Issued for Approval / CD  (01.10.26)  [issued]"
    assert rc.Rev(5, 5).label == u"Seq 5"
