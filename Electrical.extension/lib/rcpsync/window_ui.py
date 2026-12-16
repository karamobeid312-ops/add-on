# -*- coding: utf-8 -*-
"""The Ceiling Sync window (WPF) in the Electrical tab's shared look: a top
bar (Arch link, Level, category ticks, Read again, Setup), the Moves, Not
matched and Results tabs, and a Setup pop-up with the type map. The Revit
side comes in as callbacks from rcpsync.command. Works with IronPython 2.7
and CPython 3."""
from __future__ import division

import os

import elecui as ui
from rcpsync import match as m

XAML_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "window.xaml")
ACCENT = "#2F8FD1"
NAMES = ("ModelText", "StatusDot", "StatusText", "CloseButton", "SetupButton", "ReloadButton",
         "LinkCombo", "LevelCombo", "CatPanel", "Steps", "MovesInfo", "TickAllButton",
         "TickNoneButton", "ShowMovesButton", "MoveButton", "MovesTotal", "MovesGrid",
         "MovesTabText", "LonelyInfo", "ShowLonelyButton", "LonelyGrid", "LonelyTabText",
         "ResultInfo", "ShowResultButton", "ResultGrid", "SetupPanel", "SetupDone",
         "RadiusText", "ToleranceText", "HeightCheck", "TurnCheck", "MapGrid")
ALL_LEVELS = u"All levels"


def window_xaml():
    with open(XAML_FILE, "rb") as f:
        return f.read().decode("utf-8")


def _number(text, default):
    try:
        return float((text or u"").strip())
    except ValueError:
        return default


def _nearest(f, others):
    best = None
    for o in others:
        if o.floor != f.floor:
            continue
        d = ((o.x - f.x) ** 2 + (o.y - f.y) ** 2) ** 0.5
        if best is None or d < best[0]:
            best = (d, o)
    if best is None:
        return u""
    return u"%d mm: %s" % (m.mm(best[0]), best[1].family)


class SyncWindow(object):
    """revit callbacks: links -> [name], read_host() -> [Fixture],
    read_arch(link name) -> [Fixture], levels -> [(name, z)],
    categories -> [(cat key, label)], move([Move]) -> (moved, failed),
    show(keys) -> n, keep(values), keep_map(link, {type: target}),
    saved_map(link) -> {type: target}, model_text."""

    def __init__(self, revit, state):
        self.revit = revit
        self.state = state
        self.host = []
        self.arch = []
        self.arch_link = None
        self.targets = {}
        self.moves = []
        self.lonely = []
        self.results = []
        self.cat_boxes = []
        self._quiet = False
        self.win = ui.load_window(window_xaml(), ACCENT)
        for name in NAMES:
            setattr(self, name, self.win.FindName(name))
        self.ModelText.Text = revit.get("model_text") or u""
        self._build_bar()
        self._wire()
        self._status(u"Reading the fixtures...", "")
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
        MessageBox.Show(self.win, text, u"Ceiling Sync")

    @staticmethod
    def _table(columns, items):
        from System import Boolean, String
        from System.Data import DataTable
        table = DataTable("Rows")
        for name in columns:
            table.Columns.Add(name, String).DefaultValue = u""
        table.Columns.Add("write", Boolean).DefaultValue = False
        table.Columns.Add("can", Boolean).DefaultValue = False
        for values, write, can in items:
            row = table.NewRow()
            for name in columns:
                v = values.get(name)
                row[name] = String(u"%s" % (v if v is not None else u""))
            row["write"] = write
            row["can"] = can
            table.Rows.Add(row)
        table.AcceptChanges()
        return table

    @staticmethod
    def _commit(grid):
        try:
            from System.Windows.Controls import DataGridEditingUnit
            grid.CommitEdit(DataGridEditingUnit.Row, True)
        except Exception:
            pass

    def _build_bar(self):
        from System.Windows import Thickness
        from System.Windows.Controls import CheckBox, TextBlock
        label = TextBlock()
        label.Text = u"Categories"
        label.Margin = Thickness(0, 0, 10, 0)
        label.Foreground = ui.brush(self.win, "MutedBrush")
        self.CatPanel.Children.Add(label)
        ticked = set(self.state["cats"])
        for key, text in self.revit["categories"]:
            box = CheckBox()
            box.Content = text
            box.Tag = key
            box.Margin = Thickness(0, 0, 14, 0)
            box.IsChecked = key in ticked
            box.Click += lambda s, e: self._filters_changed()
            self.CatPanel.Children.Add(box)
            self.cat_boxes.append(box)
        self._quiet = True
        try:
            names = self.revit["links"]
            for name in names:
                self.LinkCombo.Items.Add(name)
            keep = self.state.get("link")
            if names:
                self.LinkCombo.SelectedIndex = names.index(keep) if keep in names else 0
            for name in [ALL_LEVELS] + [n for n, _ in reversed(self.revit["levels"])]:
                self.LevelCombo.Items.Add(name)
            self.LevelCombo.SelectedIndex = 0
        finally:
            self._quiet = False
        # the type map's 'Your family' column: a pick list
        from System.Windows.Controls import (DataGridComboBoxColumn, DataGridLength,
                                             DataGridLengthUnitType)
        from System.Windows.Data import Binding, UpdateSourceTrigger
        self.target_column = DataGridComboBoxColumn()
        self.target_column.Header = u"Your family"
        binding = Binding("target")
        binding.UpdateSourceTrigger = UpdateSourceTrigger.PropertyChanged
        self.target_column.SelectedItemBinding = binding
        self.target_column.Width = DataGridLength(3, DataGridLengthUnitType.Star)
        self.MapGrid.Columns.Add(self.target_column)

    def _wire(self):
        self.CloseButton.Click += lambda s, e: self.win.Close()
        self.SetupButton.Click += lambda s, e: self._setup(True)
        self.SetupDone.Click += lambda s, e: self._setup(False)
        self.ReloadButton.Click += lambda s, e: self._read(True)
        self.LinkCombo.SelectionChanged += lambda s, e: self._link_changed()
        self.LevelCombo.SelectionChanged += lambda s, e: self._filters_changed()
        self.TickAllButton.Click += lambda s, e: self._tick(True)
        self.TickNoneButton.Click += lambda s, e: self._tick(False)
        self.ShowMovesButton.Click += lambda s, e: self._show_rows(
            self.MovesGrid, lambda k: self.moves[k].host)
        self.MovesGrid.MouseDoubleClick += lambda s, e: self._show_rows(
            self.MovesGrid, lambda k: self.moves[k].host)
        self.ShowLonelyButton.Click += lambda s, e: self._show_rows(
            self.LonelyGrid, lambda k: self.lonely[k][1])
        self.LonelyGrid.MouseDoubleClick += lambda s, e: self._show_rows(
            self.LonelyGrid, lambda k: self.lonely[k][1])
        self.ShowResultButton.Click += lambda s, e: self._show_rows(
            self.ResultGrid, lambda k: self.results[k][0])
        self.MoveButton.Click += self.on_move

    def _first_load(self, sender, args):
        if getattr(self, "_loaded", False):
            return
        self._loaded = True
        self._read(True)

    # ------------------------------------------------------------ reading

    def _link(self):
        item = self.LinkCombo.SelectedItem
        return u"%s" % item if item is not None else None

    def _read(self, host_too):
        import time
        start = time.time()
        link = self._link()
        if host_too:
            self._status(u"Reading your fixtures...", "")
            self.host = self.revit["read_host"]()
        self.arch, self.arch_link = [], link
        if link:
            self._status(u"Reading the arch link's fixtures...", "")
            self.arch = self.revit["read_arch"](link)
        self.targets = m.guess_map(self.arch, self.host, self.revit["saved_map"](link))
        self.refresh()
        self.ModelText.Text = (self.revit.get("model_text") or u"") + \
            u"\nRead in %.1f s" % (time.time() - start)

    def _link_changed(self):
        if self._quiet or not getattr(self, "_loaded", False):
            return
        self.revit["keep"]({"link": self._link() or u""})
        self._read(False)

    def _filters_changed(self):
        if not self._quiet and getattr(self, "_loaded", False):
            self.revit["keep"]({"cats": u",".join(self._cats())})
            self.refresh()

    def _cats(self):
        return [u"%s" % b.Tag for b in self.cat_boxes if b.IsChecked]

    # ------------------------------------------------------------ tabs

    def refresh(self):
        cats = set(self._cats())
        level = self.LevelCombo.SelectedItem
        level = u"%s" % level if level is not None else ALL_LEVELS

        def on_level(f):
            return level == ALL_LEVELS or f.floor == level

        host = [h for h in self.host if h.cat_key in cats and on_level(h)]
        arch = [a for a in m.relevant_arch(self.arch, self.host, self.targets, cats)
                if on_level(a)]
        st = self.state
        tol = st["tolerance"] / m.FT
        pairing = m.pair(host, arch, self.targets, st["radius"] / m.FT)
        all_moves = m.moves(pairing.pairs, st["height"], st["turn"], tol)
        in_place = len([mv for mv in all_moves if not mv.needed and mv.state == m.OK])
        self.moves = sorted([mv for mv in all_moves if mv.needed or mv.state != m.OK],
                            key=lambda mv: (mv.host.floor, mv.host.category, mv.host.family,
                                            -mv.plan))
        # 1: moves
        items = []
        for k, mv in enumerate(self.moves):
            h = mv.host
            can, status, state = True, mv.status, mv.state
            if getattr(h, "grouped", False):
                can, status, state = False, u"In a group: ungroup to move", m.BAD
            elif getattr(h, "pinned", False):
                can, status, state = False, u"Pinned: unpin to move", m.BAD
            elif not mv.needed:
                can = False
            items.append(({"key": k, "floor": h.floor, "category": h.category, "mine": h.label,
                           "theirs": u"%s  [id %s]" % (mv.arch.label, (u"%s" % mv.arch.key)[1:]),
                           "move": m.mm(mv.plan) if mv.dx or mv.dy
                           else u"", "height": (u"%+d" % m.mm(mv.dz)) if mv.dz else u"",
                           "turn": (u"%+d" % round(mv.turn)) if mv.turn else u"",
                           "hosted": u"Yes" if h.hosted else u"", "status": status,
                           "state": state}, can, can))
        self.MovesGrid.ItemsSource = self._table(
            ("key", "floor", "category", "mine", "theirs", "move", "height", "turn", "hosted",
             "status", "state"), items).DefaultView
        self.MovesGrid.ItemsSource.Table.ColumnChanged += lambda s, e: self._total()
        self.MovesTabText.Text = u"Moves (%d)" % len(self.moves) if self.moves else u"Moves"
        self.MovesInfo.Text = (
            u"Each of your fixtures paired with the closest arch fixture its type maps to "
            u"(Setup > Type map), on the same level, within %d mm. Moving keeps the element, so "
            u"its circuit, wires and tags stay. %d already in place." % (st["radius"], in_place))
        self._total()
        # 2: not matched
        self.lonely = [(u"Yours: no arch fixture", h, pairing.pairs) for h in pairing.lonely_host]
        self.lonely += [(u"Arch: none of yours", a, None) for a in pairing.lonely_arch]
        others_arch = arch
        others_host = host
        items = []
        for k, (side, f, _) in enumerate(self.lonely):
            near = _nearest(f, others_arch if side.startswith(u"Yours") else others_host)
            items.append(({"key": k, "side": side, "floor": f.floor, "category": f.category,
                           "label": f.label, "nearest": near}, False, False))
        self.LonelyGrid.ItemsSource = self._table(
            ("key", "side", "floor", "category", "label", "nearest"), items).DefaultView
        self.LonelyTabText.Text = u"Not matched (%d)" % len(self.lonely) if self.lonely else \
            u"Not matched"
        self.LonelyInfo.Text = (
            u"Listed only, nothing is changed. 'Yours' may be fixtures the arch deleted (or a "
            u"type the map sends elsewhere); 'Arch' ones are new in the RCP or need a type in "
            u"Setup > Type map. 'Nearest match' is the closest fixture of the other side on the "
            u"level, any type.")
        if not self.arch_link:
            self._status(u"No loaded Revit link found.", "bad")
        elif not self.arch:
            self._status(u"No fixtures found in '%s'." % self.arch_link, "warn")
        else:
            todo = len([mv for mv in self.moves if mv.needed])
            self._status(u"%d of yours paired, %d to move, %d in place, %d not matched." % (
                len(pairing.pairs), todo, in_place, len(self.lonely)),
                "ok" if not self.lonely else "warn")

    def _total(self):
        view = self.MovesGrid.ItemsSource
        n = len([r for r in view.Table.Rows if r["write"]]) if view is not None else 0
        self.MovesTotal.Text = u"%d ticked" % n

    def _tick(self, on):
        view = self.MovesGrid.ItemsSource
        if view is None:
            return
        for row in view.Table.Rows:
            if row["can"]:
                row["write"] = on

    def _show_rows(self, grid, fixture_of):
        keys = []
        for item in grid.SelectedItems:
            try:
                f = fixture_of(int(u"%s" % item.Row["key"]))
            except Exception:
                continue
            if not (u"%s" % f.key).startswith(u"A"):
                keys.append(f.key)
        if not keys:
            self._status(u"Pick rows of your fixtures first (arch fixtures are in the link).",
                         "warn")
            return
        n = self.revit["show"](keys)
        self._status(u"%d fixtures selected in Revit." % n, "ok")

    def on_move(self, sender, args):
        self._commit(self.MovesGrid)
        view = self.MovesGrid.ItemsSource
        chosen = []
        if view is not None:
            for row in view.Table.Rows:
                if row["write"] and row["can"]:
                    chosen.append(self.moves[int(u"%s" % row["key"])])
        if not chosen:
            self._alert(u"Tick the fixtures to move.")
            return
        self._status(u"Moving %d fixtures..." % len(chosen), "")
        try:
            moved, failed = self.revit["move"](chosen, lambda i, n: self._status(
                u"Moving fixtures... %d of %d" % (i, n), ""))
        except Exception as error:
            self._status(u"Could not move: %s" % error, "bad")
            return
        self.results = [(mv.host, u"Moved %d mm%s%s" % (
            m.mm(mv.plan) if mv.dx or mv.dy else 0,
            (u", height %+d mm" % m.mm(mv.dz)) if mv.dz else u"",
            (u", turned %+d" % round(mv.turn)) if mv.turn else u""), m.OK) for mv in moved]
        self.results += [(mv.host, u"Not moved: %s" % why, m.BAD) for mv, why in failed]
        self.results += [(mv.host, mv.status, m.WARN) for mv in moved if mv.state == m.WARN]
        items = [({"key": k, "floor": f.floor, "mine": f.label, "status": text, "state": st},
                  False, False) for k, (f, text, st) in enumerate(self.results)]
        self.ResultGrid.ItemsSource = self._table(
            ("key", "floor", "mine", "status", "state"), items).DefaultView
        self.ResultInfo.Text = (
            u"%d moved, %d not moved. Undo in Revit (Ctrl+Z) takes back the whole 'Ceiling "
            u"Sync' step. Wire ends follow their fixture; a wire's middle points stay where "
            u"they were." % (len(moved), len(failed)))
        self._read(True)
        self.Steps.SelectedIndex = 2
        self._status(u"%d fixtures moved%s." % (
            len(moved), (u", %d failed (see Results)" % len(failed)) if failed else u""),
            "warn" if failed else "ok")

    # ------------------------------------------------------------ setup

    def _setup(self, show):
        from System.Windows import Visibility
        st = self.state
        if show:
            self.RadiusText.Text = u"%d" % st["radius"]
            self.ToleranceText.Text = u"%d" % st["tolerance"]
            self.HeightCheck.IsChecked = bool(st["height"])
            self.TurnCheck.IsChecked = bool(st["turn"])
            families = sorted(set(h.family for h in self.host if h.family), key=lambda s: s.lower())
            self.target_column.ItemsSource = ui.strings([m.SAME, m.SKIP] + families)
            counts, cats = {}, {}
            for a in self.arch:
                counts[a.type_key] = counts.get(a.type_key, 0) + 1
                cats[a.type_key] = a.category
            rows = sorted(counts, key=lambda k: (cats[k], k.lower()))
            items = [({"category": cats[k], "arch": k, "count": counts[k],
                       "target": self.targets.get(k, m.SKIP)}, False, False) for k in rows]
            self.MapGrid.ItemsSource = self._table(
                ("category", "arch", "count", "target"), items).DefaultView
            self.SetupPanel.Visibility = Visibility.Visible
            return
        self._commit(self.MapGrid)
        self.SetupPanel.Visibility = Visibility.Collapsed
        st["radius"] = max(_number(self.RadiusText.Text, st["radius"]), 50.0)
        st["tolerance"] = max(_number(self.ToleranceText.Text, st["tolerance"]), 1.0)
        st["height"] = bool(self.HeightCheck.IsChecked)
        st["turn"] = bool(self.TurnCheck.IsChecked)
        view = self.MapGrid.ItemsSource
        if view is not None:
            for row in view.Table.Rows:
                target = (u"%s" % row["target"]).strip()
                if target:
                    self.targets[u"%s" % row["arch"]] = target
        self.revit["keep"]({"radius": st["radius"], "tolerance": st["tolerance"],
                            "height": st["height"], "turn": st["turn"]})
        self.revit["keep_map"](self.arch_link, self.targets)
        self.refresh()
