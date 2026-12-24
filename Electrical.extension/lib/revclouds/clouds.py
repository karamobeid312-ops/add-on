# -*- coding: utf-8 -*-
"""Rev Clouds: the plain-Python side (no Revit), so it can be tested.

A Cloud is one revision cloud read from the model, a Rev one revision of
Sheet Issues/Revisions. pick() filters the clouds the way the window's top
bar does, plan() says, for each ticked cloud, what changing it to the chosen
revision (and Comments / Mark) would do.
"""
from __future__ import division

OK, WARN, BAD = "ok", "warn", "bad"

WHOLE_MODEL = u"Whole model"
ON_SHEETS = u"Clouds on sheets"
IN_VIEWS = u"Clouds in views (not on a sheet)"
THIS_SHEET = u"Active sheet / view"
SELECTED = u"Selected in Revit"
SCOPES = (WHOLE_MODEL, ON_SHEETS, IN_VIEWS, THIS_SHEET, SELECTED)

ALL_REVS = u"Any revision"
KEEP = None   # a Comments / Mark value of None leaves it as it is


class Rev(object):
    def __init__(self, key, sequence, number=u"", description=u"", date=u"", issued=False):
        self.key = key
        self.sequence = sequence
        self.number = number or u""
        self.description = description or u""
        self.date = date or u""
        self.issued = bool(issued)

    @property
    def label(self):
        parts = [u"Seq %s" % self.sequence]
        if self.number:
            parts.append(u"Rev %s" % self.number)
        if self.description:
            parts.append(self.description)
        text = u"  -  ".join(parts)
        if self.date:
            text += u"  (%s)" % self.date
        if self.issued:
            text += u"  [issued]"
        return text


class Cloud(object):
    """view_key: the view the cloud is drawn in; view_is_sheet: that view is
    a sheet; sheets: [(number, name)] of the sheets that show the cloud
    (its own sheet, or the sheets its view is placed on)."""

    def __init__(self, key, rev_key, view_key, view_name, view_is_sheet=False, sheets=(),
                 comments=u"", mark=u"", grouped=False):
        self.key = key
        self.rev_key = rev_key
        self.view_key = view_key
        self.view_name = view_name or u""
        self.view_is_sheet = bool(view_is_sheet)
        self.sheets = list(sheets)
        self.comments = comments or u""
        self.mark = mark or u""
        self.grouped = bool(grouped)

    @property
    def sheet_text(self):
        return u", ".join(u"%s" % n for n, _ in self.sheets)

    @property
    def where(self):
        if self.view_is_sheet:
            return u"On the sheet"
        return u"In view: %s" % self.view_name


def pick(clouds, scope=WHOLE_MODEL, rev_key=ALL_REVS, active_view=None, active_sheet=None,
         selected=(), text=u""):
    """The clouds in `scope`, on revision `rev_key` (ALL_REVS: any), whose
    sheet, view or comments hold `text`. active_view: the key of Revit's
    active view; active_sheet: its sheet number when it is a sheet."""
    chosen = set(selected or ())
    needle = (text or u"").strip().lower()
    out = []
    for c in clouds:
        if rev_key != ALL_REVS and c.rev_key != rev_key:
            continue
        if scope == ON_SHEETS and not c.view_is_sheet:
            continue
        if scope == IN_VIEWS and c.view_is_sheet:
            continue
        if scope == THIS_SHEET:
            mine = c.view_key == active_view
            if not mine and active_sheet is not None:
                mine = any(n == active_sheet for n, _ in c.sheets)
            if not mine:
                continue
        if scope == SELECTED and c.key not in chosen:
            continue
        if needle:
            hay = u" ".join([c.view_name, c.sheet_text, c.comments, c.mark] +
                            [u"%s" % name for _, name in c.sheets]).lower()
            if needle not in hay:
                continue
        out.append(c)
    return sorted(out, key=lambda c: (c.sheet_text or u"~", c.view_name.lower(), c.key))


class Change(object):
    def __init__(self, cloud, rev_key, comments, mark, state, status):
        self.cloud = cloud
        self.rev_key = rev_key
        self.comments = comments
        self.mark = mark
        self.state = state
        self.status = status

    @property
    def needed(self):
        return self.state != BAD and (
            self.rev_key != self.cloud.rev_key or
            (self.comments is not KEEP and self.comments != self.cloud.comments) or
            (self.mark is not KEEP and self.mark != self.cloud.mark))


def plan(clouds, revs, rev_key, comments=KEEP, mark=KEEP, unlock=True):
    """[Change] for each cloud: move it to revision `rev_key` (None: keep
    each cloud's revision) and set Comments / Mark (KEEP: leave them).

    Revit locks the clouds of an issued revision. With `unlock` the change
    takes the 'Issued' tick off for the moment and puts it back after;
    without it those clouds are left alone."""
    by_key = dict((r.key, r) for r in revs)
    target = by_key.get(rev_key) if rev_key is not None else None
    out = []
    for c in clouds:
        new_rev = rev_key if rev_key is not None else c.rev_key
        change = Change(c, new_rev, comments, mark, OK, u"")
        if not change.needed:
            change.state, change.status = OK, u"Already like this"
            out.append(change)
            continue
        locked = []
        now = by_key.get(c.rev_key)
        if now is not None and now.issued:
            locked.append(now)
        if target is not None and target.issued and new_rev != c.rev_key:
            locked.append(target)
        if locked and not unlock:
            change.state = BAD
            change.status = u"Locked: %s is issued" % u" and ".join(
                u"Seq %s" % r.sequence for r in locked)
        elif locked:
            change.state = WARN
            change.status = u"Issued revision unlocked for the change, then issued again"
        elif c.grouped:
            change.state = WARN
            change.status = u"In a group: Revit may refuse"
        else:
            change.status = u"Will change"
        out.append(change)
    return out


def unlock_list(changes, revs):
    """The keys of the issued revisions the changes need unlocked."""
    issued = set(r.key for r in revs if r.issued)
    keys = set()
    for ch in changes:
        if not ch.needed:
            continue
        if ch.rev_key != ch.cloud.rev_key:
            keys.update(k for k in (ch.cloud.rev_key, ch.rev_key) if k in issued)
        elif ch.cloud.rev_key in issued:
            keys.add(ch.cloud.rev_key)
    return sorted(keys)


def summary(clouds, revs):
    """{rev key: number of clouds} for the revisions that have clouds."""
    counts = {}
    for c in clouds:
        counts[c.rev_key] = counts.get(c.rev_key, 0) + 1
    return counts
