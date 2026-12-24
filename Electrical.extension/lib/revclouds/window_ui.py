# -*- coding: utf-8 -*-
"""The Rev Clouds window (WPF) in the Electrical tab's shared look: a top bar
(which clouds, now on which revision, search), one table of the clouds with
ticks, and the change bar (revision, Comments, Mark, Change button). The
Revit side comes in as callbacks from revclouds.command. Works with
IronPython 2.7 and CPython 3."""
from __future__ import division

import os

import elecui as ui
from revclouds import clouds as rc

XAML_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "window.xaml")
ACCENT = "#C2410C"
NAMES = ("ModelText", "StatusDot", "StatusText", "CloseButton", "ReloadButton", "ScopeCombo",
         "FromCombo", "SearchText", "ChangeButton", "ToCombo", "UnlockCheck", "CommentsCheck",
         "CommentsText", "MarkCheck", "MarkText", "PlanText", "TickAllButton",
         "TickNoneButton", "ShowButton", "TotalText", "CloudGrid")
KEEP_REV = u"(keep each cloud's revision)"
COLUMNS = ("key", "sheet", "where", "rev", "comments", "mark", "status", "state")


def window_xaml():
    with open(XAML_FILE, "rb") as f:
        return f.read().decode("utf-8")


class CloudsWindow(object):
    """revit callbacks: read() -> ([Cloud], [Rev]), active() -> (view key,
    sheet number), selected() -> set(keys), change([Change], [rev keys]) ->
    (done, failed), show(keys) -> n, keep(values), model_text."""

    def __init__(self, revit, state):
        self.revit = revit
        self.state = state
        self.clouds, self.revs = [], []
        self.shown = []
        self.changes = []
        self.unticked = set()
        self._quiet = True
        self.win = ui.load_window(window_xaml(), ACCENT)
        for name in NAMES:
            setattr(self, name, self.win.FindName(name))
        self.ModelText.Text = revit.get("model_text") or u""
        for s in rc.SCOPES:
            self.ScopeCombo.Items.Add(s)
        scope = state.get("scope")
        self.ScopeCombo.SelectedIndex = list(rc.SCOPES).index(scope) if scope in rc.SCOPES \
            else 0
        self.UnlockCheck.IsChecked = bool(state.get("unlock", True))
        self._wire()
        self._quiet = False
        self.win.ContentRendered += self._first_load

    def show(self):
        self.win.ShowDialog()

    # ------------------------------------------------------------ helpers

    def _status(self, text, state):
        self.StatusText.Text = text
        fg, _ = ui.state_brushes(self.win, state)
        self.StatusDot.Fill = fg
        ui.pump(self.win)

    def _alert(self, text):
        from System.Windows import MessageBox
        MessageBox.Show(self.win, text, u"Rev Clouds")

    @staticmethod
    def _table(items):
        from System import Boolean, String
        from System.Data import DataTable
        table = DataTable("Rows")
        for name in COLUMNS:
            table.Columns.Add(name, String).DefaultValue = u""
        table.Columns.Add("write", Boolean).DefaultValue = False
        table.Columns.Add("can", Boolean).DefaultValue = False
        for values, write, can in items:
            row = table.NewRow()
            for name in COLUMNS:
                v = values.get(name)
                row[name] = String(u"%s" % (v if v is not None else u""))
            row["write"] = write
            row["can"] = can
            table.Rows.Add(row)
        table.AcceptChanges()
        return table

    def _commit(self):
        try:
            from System.Windows.Controls import DataGridEditingUnit
            self.CloudGrid.CommitEdit(DataGridEditingUnit.Row, True)
        except Exception:
            pass

    def _wire(self):
        self.CloseButton.Click += lambda s, e: self.win.Close()
        self.ReloadButton.Click += lambda s, e: self._read()
        self.ScopeCombo.SelectionChanged += lambda s, e: self._changed(True)
        self.FromCombo.SelectionChanged += lambda s, e: self._changed(False)
        self.SearchText.TextChanged += lambda s, e: self._changed(False)
        self.ToCombo.SelectionChanged += lambda s, e: self._changed(False)
        for box in (self.UnlockCheck, self.CommentsCheck, self.MarkCheck):
            box.Click += lambda s, e: self._changed(False)
        self.CommentsText.TextChanged += lambda s, e: self._typed(self.CommentsCheck)
        self.MarkText.TextChanged += lambda s, e: self._typed(self.MarkCheck)
        self.TickAllButton.Click += lambda s, e: self._tick(True)
        self.TickNoneButton.Click += lambda s, e: self._tick(False)
        self.ShowButton.Click += lambda s, e: self._show(ticked=True)
        self.CloudGrid.MouseDoubleClick += lambda s, e: self._show(ticked=False)
        self.ChangeButton.Click += self.on_change

    def _first_load(self, sender, args):
        if getattr(self, "_loaded", False):
            return
        self._loaded = True
        self._read()

    # ------------------------------------------------------------ reading

    def _read(self):
        self._status(u"Reading the revision clouds...", "")
        self.clouds, self.revs = self.revit["read"]()
        self.active = self.revit["active"]()
        self.selected = self.revit["selected"]()
        self._fill_revs()
        if not self.revs:
            self._status(u"This model has no revisions: add one in Sheet Issues/Revisions "
                         u"first.", "bad")
        self.refresh()

    def _fill_revs(self):
        counts = rc.summary(self.clouds, self.revs)
        old_from = self._combo_key(self.FromCombo, self._from_keys())
        old_to = self._combo_key(self.ToCombo, self._to_keys())
        self._quiet = True
        try:
            self.FromCombo.Items.Clear()
            self.FromCombo.Items.Add(u"%s (%d clouds)" % (rc.ALL_REVS, len(self.clouds)))
            for r in self.revs:
                self.FromCombo.Items.Add(u"%s   (%d clouds)" % (r.label, counts.get(r.key, 0)))
            keys = self._from_keys()
            self.FromCombo.SelectedIndex = keys.index(old_from) if old_from in keys else 0
            self.ToCombo.Items.Clear()
            self.ToCombo.Items.Add(KEEP_REV)
            for r in self.revs:
                self.ToCombo.Items.Add(r.label)
            keys = self._to_keys()
            if old_to in keys:
                self.ToCombo.SelectedIndex = keys.index(old_to)
            else:
                # the newest revision: what clouds usually move to
                self.ToCombo.SelectedIndex = len(keys) - 1
        finally:
            self._quiet = False

    def _from_keys(self):
        return [rc.ALL_REVS] + [r.key for r in self.revs]

    def _to_keys(self):
        return [None] + [r.key for r in self.revs]

    @staticmethod
    def _combo_key(combo, keys):
        i = combo.SelectedIndex
        return keys[i] if 0 <= i < len(keys) else None

    def _typed(self, box):
        if not self._quiet:
            box.IsChecked = True
            self._changed(False)

    def _changed(self, scope_changed):
        if self._quiet or not getattr(self, "_loaded", False):
            return
        self._remember_ticks()
        if scope_changed:
            scope = u"%s" % self.ScopeCombo.SelectedItem
            self.revit["keep"]({"scope": scope})
            if scope == rc.SELECTED:
                self.selected = self.revit["selected"]()
        self.revit["keep"]({"unlock": bool(self.UnlockCheck.IsChecked)})
        self.refresh()

    def _remember_ticks(self):
        view = self.CloudGrid.ItemsSource
        if view is None:
            return
        for row in view.Table.Rows:
            key = int(u"%s" % row["key"])
            cloud = self.shown[key].key
            if row["write"]:
                self.unticked.discard(cloud)
            elif row["can"]:
                self.unticked.add(cloud)

    # ------------------------------------------------------------ the table

    def _target(self):
        return self._combo_key(self.ToCombo, self._to_keys())

    def _values(self):
        comments = (u"%s" % self.CommentsText.Text) if self.CommentsCheck.IsChecked else rc.KEEP
        mark = (u"%s" % self.MarkText.Text) if self.MarkCheck.IsChecked else rc.KEEP
        return comments, mark

    def refresh(self):
        view_key, sheet = self.active if getattr(self, "active", None) else (None, None)
        scope = u"%s" % self.ScopeCombo.SelectedItem
        self.shown = rc.pick(self.clouds, scope, self._combo_key(self.FromCombo,
                                                                 self._from_keys()),
                             view_key, sheet, self.selected, u"%s" % (self.SearchText.Text or u""))
        comments, mark = self._values()
        self.changes = rc.plan(self.shown, self.revs, self._target(), comments, mark,
                               bool(self.UnlockCheck.IsChecked))
        labels = dict((r.key, r.label) for r in self.revs)
        items = []
        for k, ch in enumerate(self.changes):
            c = ch.cloud
            can = ch.needed
            items.append(({"key": k, "sheet": c.sheet_text or u"(not on a sheet)",
                           "where": c.where, "rev": labels.get(c.rev_key, u"?"),
                           "comments": c.comments, "mark": c.mark, "status": ch.status,
                           "state": ch.state}, can and c.key not in self.unticked, can))
        self.CloudGrid.ItemsSource = self._table(items).DefaultView
        self.CloudGrid.ItemsSource.Table.ColumnChanged += lambda s, e: self._total()
        self._total()
        if scope == rc.SELECTED and not self.selected:
            self._status(u"Nothing is selected in Revit: select clouds there, then Read again.",
                         "warn")
        elif self.revs:
            self._status(u"%d revision clouds in the model, %d listed." % (
                len(self.clouds), len(self.shown)), "ok" if self.shown else "warn")

    def _ticked(self):
        view = self.CloudGrid.ItemsSource
        if view is None:
            return []
        return [self.changes[int(u"%s" % r["key"])] for r in view.Table.Rows
                if r["write"] and r["can"]]

    def _total(self):
        ticked = self._ticked()
        n_todo = len([ch for ch in self.changes if ch.needed])
        self.TotalText.Text = u"%d of %d listed clouds ticked" % (len(ticked), len(self.changes))
        target = self._target()
        to = [r for r in self.revs if r.key == target]
        what = []
        if to:
            what.append(u"move to %s" % to[0].label)
        comments, mark = self._values()
        if comments is not rc.KEEP:
            what.append(u"Comments = '%s'" % comments)
        if mark is not rc.KEEP:
            what.append(u"Mark = '%s'" % mark)
        if not what:
            self.PlanText.Text = u"Pick a revision, or tick Comments / Mark, to say what to change."
        elif not n_todo:
            self.PlanText.Text = u"The listed clouds are already like this."
        else:
            self.PlanText.Text = u"%d clouds will %s." % (len(ticked), u", ".join(what))

    def _tick(self, on):
        view = self.CloudGrid.ItemsSource
        if view is None:
            return
        for row in view.Table.Rows:
            if row["can"]:
                row["write"] = on

    def _show(self, ticked):
        self._commit()
        if ticked:
            keys = [ch.cloud.key for ch in self._ticked()]
        else:
            keys = []
            for item in self.CloudGrid.SelectedItems:
                try:
                    keys.append(self.changes[int(u"%s" % item.Row["key"])].cloud.key)
                except Exception:
                    pass
        if not keys:
            self._status(u"No clouds to select.", "warn")
            return
        n = self.revit["show"](keys)
        self._status(u"%d clouds selected in Revit." % n, "ok")

    # ------------------------------------------------------------ change

    def on_change(self, sender, args):
        self._commit()
        chosen = self._ticked()
        if not chosen:
            self._alert(u"Nothing to change: tick the clouds, and pick a revision or tick "
                        u"Comments / Mark.")
            return
        unlock = rc.unlock_list(chosen, self.revs)
        self._status(u"Changing %d clouds..." % len(chosen), "")
        try:
            done, failed = self.revit["change"](chosen, unlock, lambda i, n: self._status(
                u"Changing clouds... %d of %d" % (i, n), ""))
        except Exception as error:
            self._status(u"Could not change the clouds: %s" % error, "bad")
            self._alert(u"Nothing was changed:\n%s" % error)
            return
        self.unticked = set()
        self._read()
        text = u"%d clouds changed (one undo: 'Change Revision Clouds')." % len(done)
        if failed:
            text += u"\n\nNot changed (%d):\n" % len(failed) + u"\n".join(
                u"- %s, %s: %s" % (ch.cloud.sheet_text or u"-", ch.cloud.where, why)
                for ch, why in failed[:15])
            if len(failed) > 15:
                text += u"\n... and %d more" % (len(failed) - 15)
            self._alert(text)
        self._status(text.split(u"\n")[0], "warn" if failed else "ok")
