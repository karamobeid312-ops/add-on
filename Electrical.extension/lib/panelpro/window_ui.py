# -*- coding: utf-8 -*-
"""The PanelPro window (WPF), in the Electrical tab's shared look.

Left: the panels, ticked for every tab. Tabs: 1 Fill (boxes of what to
write + a preview of the panel clicked), 2 Sizing (the feeder of each
ticked panel), 3 Isolator + RCD (merged cells of the panel schedules),
4 Results. Setup (over the tabs): D.F of each load type and
how rooms are written. Works with IronPython 2.7 and CPython 3: XAML loaded
with XamlReader, events wired here, grids fed with System.Data.DataTable.
The Revit side comes in as callbacks from panelpro.command.
"""
from __future__ import division

import os

import elecui as ui
from circuitdesc import describe
from panelpro import feeder, fill, isolator, loadtypes

XAML_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "window.xaml")
TITLE = "PanelPro"
ACCENT = "#1A9A8A"
NAMES = ("ModelText", "StatusDot", "StatusText", "CloseButton", "SetupButton", "SearchText",
         "FloorCombo", "AllBox", "PanelCount", "PanelGrid", "Steps", "FillButton", "FillInfo",
         "NameBox", "LoadsBox", "DfBox", "WiringBox", "LayoutBox", "RcdBox", "BalanceBox",
         "PreviewTitle", "BoardText", "PreviewGrid", "SizeButton", "SizeInfo", "SizeGrid",
         "ResultGrid", "ResultsTabText", "SetupPanel", "SetupDone", "SetupReset",
         "StyleCombo", "UpperBox", "HostBox", "TypeGrid", "RingText", "IsoButton", "IsoInfo",
         "IsoGrid")
ALL_FLOORS = u"All floors"
FILL_TAB, SIZE_TAB, ISO_TAB, RESULTS_TAB = 0, 1, 2, 3
STYLE_TEXT = {
    describe.NUMBER_NAME: u"Number + name   (012 PUMP ROOM)",
    describe.NAME: u"Name only   (PUMP ROOM)",
    describe.NAME_NUMBER: u"Name + number   (PUMP ROOM 012)",
}


def window_xaml():
    with open(XAML_FILE, "rb") as f:
        return f.read().decode("utf-8")


def _table(columns, rows, bools=()):
    """DataTable of text `columns` (+ boolean `bools`) from [dict]."""
    from System import Boolean, String
    from System.Data import DataTable
    table = DataTable("Rows")
    for name in columns:
        table.Columns.Add(name, String).DefaultValue = u""
    for name in bools:
        table.Columns.Add(name, Boolean).DefaultValue = False
    for values in rows:
        row = table.NewRow()
        for name in columns:
            row[name] = String(u"%s" % (values.get(name) if values.get(name) is not None else u""))
        for name in bools:
            row[name] = bool(values.get(name))
        table.Rows.Add(row)
    table.AcceptChanges()
    return table


def shift_range(keys, anchor, key):
    """Keys from `anchor` to `key` (both included) in the shown order `keys`.

    Shift-click on a tick box ticks or unticks every panel between the box
    clicked before and this one. Only `key` when the anchor is not shown.
    """
    if anchor is None or anchor == key or anchor not in keys or key not in keys:
        return [key]
    a, b = keys.index(anchor), keys.index(key)
    if a > b:
        a, b = b, a
    return keys[a:b + 1]


def _shift_down():
    try:
        from System.Windows.Input import Keyboard, ModifierKeys
        return (Keyboard.Modifiers & ModifierKeys.Shift) == ModifierKeys.Shift
    except Exception:
        return False


def _mouse_on_tick_box():
    """True while the mouse is over a tick box (that click is handled by
    on_panel_tick, not by the row selection)."""
    try:
        from System.Windows.Controls import CheckBox, DataGridRow
        from System.Windows.Input import Mouse
        from System.Windows.Media import Visual, VisualTreeHelper
        element = Mouse.DirectlyOver
        while element is not None and not isinstance(element, DataGridRow):
            if isinstance(element, CheckBox):
                return True
            element = VisualTreeHelper.GetParent(element) if isinstance(element, Visual) \
                else getattr(element, "Parent", None)
    except Exception:
        pass
    return False


def kw_text(kw):
    return u"%.1f" % kw if kw else u"-"


class PanelProWindow(object):
    """Plain controller around the XamlReader window.

    revit: dict from panelpro.command:
      boards -> [revit_pp.Board]; picked -> set of board keys picked first
      read(board, boxes, types, values) -> [Circuit]
      plan(board, circuits, boxes) -> BoardPlan or None
      write_fill([(board, circuits, plan)]) -> [(panel, what, result, state)]
      feeder(board, locked) -> FeederRow
      write_feeders([FeederRow]) -> [(panel, what, result, state)]
      iso(board) -> isolator.BoardIso; write_iso([(board, BoardIso)]) -> [results]
      boxes, save_boxes(boxes), types, save_types(types), values, save_values(values),
      locks, save_locks(names)
    """

    def __init__(self, revit, model_text=u""):
        self.revit = revit
        self.boards = revit["boards"]
        self.by_key = dict((b.key, b) for b in self.boards)
        self.ticked = set(k for k in revit.get("picked") or () if k in self.by_key)
        self.boxes = dict(revit["boxes"])
        self.types = loadtypes.complete(revit["types"])
        self.values = dict(revit["values"])
        self.locks = set(revit.get("locks") or ())
        self.current = None             # board key in the preview
        self.anchor = None              # panel box clicked last (for shift-click)
        self.rows = []                  # FeederRow of the Sizing tab
        self.isos = {}                  # board key -> BoardIso of the Isolator tab
        self.iso_table = None
        self.results = []
        self.panel_table = self.size_table = self.type_table = None
        self._tab = FILL_TAB
        self._quiet = False
        self.win = ui.load_window(window_xaml(), ACCENT)
        for name in NAMES:
            setattr(self, name, self.win.FindName(name))
        self.ModelText.Text = model_text
        self._fill_floors()
        self._set_boxes()
        self._fill_setup()
        self._wire()
        self._fill_panels()
        if self.ticked:
            self._preview(sorted(self.ticked, key=lambda k: self.by_key[k].name)[0])
        else:
            self._status(u"Tick the panels to work on (Shift-click ticks a whole range); click one to preview it.", "")

    # ------------------------------------------------------------ wiring

    def _wire(self):
        self.CloseButton.Click += lambda s, e: self.win.Close()
        self.SetupButton.Click += lambda s, e: self._setup(True)
        self.SetupDone.Click += self.on_setup_done
        self.SetupReset.Click += self.on_setup_reset
        self.SearchText.TextChanged += lambda s, e: self._fill_panels()
        self.FloorCombo.SelectionChanged += lambda s, e: self._fill_panels()
        self.AllBox.Click += self.on_all
        self.PanelGrid.SelectionChanged += self.on_panel_selected
        for box in self._box_controls().values():
            box.Click += self.on_box
        self.FillButton.Click += self.on_fill
        self.SizeButton.Click += self.on_size
        self.IsoButton.Click += self.on_iso
        self.Steps.SelectionChanged += self.on_tab

    def _box_controls(self):
        return {fill.NAME: self.NameBox, fill.LOADS: self.LoadsBox, fill.DFS: self.DfBox,
                fill.WIRES: self.WiringBox, fill.LAYOUT: self.LayoutBox,
                fill.RCD: self.RcdBox, fill.BALANCE: self.BalanceBox}

    def _set_boxes(self):
        for key, box in self._box_controls().items():
            box.IsChecked = bool(self.boxes.get(key))
        self.RcdBox.IsEnabled = self.BalanceBox.IsEnabled = bool(self.boxes.get(fill.LAYOUT))

    def _status(self, text, state):
        self.StatusText.Text = text
        fg, _ = ui.state_brushes(self.win, state)
        self.StatusDot.Fill = fg
        ui.pump(self.win)

    def _alert(self, text):
        from System.Windows import MessageBox
        MessageBox.Show(self.win, text, TITLE)

    def _ask(self, text):
        from System.Windows import MessageBox, MessageBoxButton, MessageBoxResult
        return MessageBox.Show(self.win, text, TITLE, MessageBoxButton.YesNo) == \
            MessageBoxResult.Yes

    # ------------------------------------------------------------ panels

    def _fill_floors(self):
        floors = {}
        for b in self.boards:
            if b.level and b.level not in floors:
                floors[b.level] = b.elevation if b.elevation is not None else 0.0
        self.FloorCombo.Items.Add(ALL_FLOORS)
        for name in sorted(floors, key=lambda n: (floors[n], n)):
            self.FloorCombo.Items.Add(name)
        self.FloorCombo.SelectedIndex = 0

    def shown_boards(self):
        floor = self.FloorCombo.SelectedItem
        floor = None if floor is None or u"%s" % floor == ALL_FLOORS else u"%s" % floor
        search = (self.SearchText.Text or u"").strip().lower()
        return [b for b in self.boards
                if (floor is None or b.level == floor) and
                (not search or search in b.name.lower())]

    def _fill_panels(self):
        shown = self.shown_boards()
        rows = [{"key": u"%d" % b.key, "name": b.name, "floor": b.level,
                 "count": u"%d" % len(b.systems), "write": b.key in self.ticked} for b in shown]
        table = _table(("key", "name", "floor", "count"), rows, ("write",))
        table.ColumnChanged += self.on_panel_tick
        self.panel_table = table
        self.PanelGrid.ItemsSource = table.DefaultView
        self._quiet = True
        self.AllBox.IsChecked = bool(shown) and all(b.key in self.ticked for b in shown)
        self._quiet = False
        self._counts()

    def _counts(self):
        ticked = [self.by_key[k] for k in self.ticked]
        circuits = sum(len(b.systems) for b in ticked)
        self.PanelCount.Text = u"%d of %d panels ticked, %d circuits" % (
            len(ticked), len(self.boards), circuits)
        self.FillInfo.Text = (u"%d panel%s, %d circuits will be filled with what is ticked." % (
            len(ticked), u"" if len(ticked) == 1 else u"s", circuits)
            if ticked else u"Tick the panels to fill on the left.")

    def on_panel_tick(self, sender, args):
        if self._quiet or args.Column.ColumnName != "write":
            return
        key = int(u"%s" % args.Row["key"])
        value = bool(args.ProposedValue)
        keys = [key]
        if _shift_down():
            view = [int(u"%s" % r["key"]) for r in self.panel_table.DefaultView]
            keys = shift_range(view, self.anchor, key)
        self.anchor = key
        for k in keys:
            if value:
                self.ticked.add(k)
            else:
                self.ticked.discard(k)
        if len(keys) > 1:
            self._quiet = True
            try:
                for row in self.panel_table.Rows:
                    k = int(u"%s" % row["key"])
                    if k in keys and k != key and bool(row["write"]) != value:
                        row["write"] = value
                shown = self.shown_boards()
                self.AllBox.IsChecked = bool(shown) and all(b.key in self.ticked for b in shown)
            finally:
                self._quiet = False
        self._counts()
        self._refresh_tab()

    def _refresh_tab(self):
        if self._tab == SIZE_TAB:
            self._fill_sizes()
        elif self._tab == ISO_TAB:
            self._fill_isos()

    def on_all(self, sender, args):
        if self._quiet:
            return
        value = bool(self.AllBox.IsChecked)
        for b in self.shown_boards():
            if value:
                self.ticked.add(b.key)
            else:
                self.ticked.discard(b.key)
        self._fill_panels()
        self._refresh_tab()

    def on_panel_selected(self, sender, args):
        item = self.PanelGrid.SelectedItem
        if item is None:
            return
        try:
            key = int(u"%s" % item["key"])
        except Exception:
            return
        if not _mouse_on_tick_box():
            if _shift_down() and self.anchor is not None and self.anchor != key:
                self._tick_rows(key)
            else:
                self.anchor = key
        if self._tab == FILL_TAB and key != self.current:
            self._preview(key)

    def _tick_rows(self, key):
        """Shift-click on a panel name: tick every panel from the last one
        clicked to this one (untick them if they all were ticked)."""
        view = [int(u"%s" % r["key"]) for r in self.panel_table.DefaultView]
        keys = shift_range(view, self.anchor, key)
        value = not all(k in self.ticked for k in keys)
        for k in keys:
            if value:
                self.ticked.add(k)
            else:
                self.ticked.discard(k)
        self._quiet = True
        try:
            for row in self.panel_table.Rows:
                if int(u"%s" % row["key"]) in keys and bool(row["write"]) != value:
                    row["write"] = value
            shown = self.shown_boards()
            self.AllBox.IsChecked = bool(shown) and all(b.key in self.ticked for b in shown)
        finally:
            self._quiet = False
        self.anchor = key
        self._counts()
        self._refresh_tab()

    # ------------------------------------------------------------ fill

    def on_box(self, sender, args):
        for key, box in self._box_controls().items():
            self.boxes[key] = bool(box.IsChecked)
        self.RcdBox.IsEnabled = self.BalanceBox.IsEnabled = bool(self.boxes.get(fill.LAYOUT))
        self.revit["save_boxes"](self.boxes)
        if self.current is not None:
            self._preview(self.current)

    def _preview(self, key):
        board = self.by_key[key]
        self.current = key
        self.PreviewTitle.Text = u"PREVIEW  ·  %s" % board.name
        self._status(u"Reading %s..." % board.name, "")
        try:
            circuits = self.revit["read"](board, self.boxes, self.types, self.values)
            plan = self.revit["plan"](board, circuits, self.boxes)
        except Exception as error:
            self.PreviewGrid.ItemsSource = None
            self._status(u"%s could not be read: %s" % (board.name, error), "bad")
            return
        rows = []
        for c in circuits:
            status, state = fill.status(c)
            t = getattr(c, "load_type", None)
            rows.append({"number": c.number, "name": c.new or c.old, "df": fill.df(c),
                         "type": t.name if t is not None else (u"Feeder" if c.feeder else u""),
                         "mcb": fill.mcb(c), "status": status, "state": state})
        self.PreviewGrid.ItemsSource = _table(
            ("number", "name", "type", "df", "mcb", "status", "state"), rows).DefaultView
        if self.boxes.get(fill.LAYOUT):
            self.BoardText.Text = (u"Board: " + plan.text()) if plan is not None else \
                u"Board: spares, spaces and size already as they should be."
        else:
            self.BoardText.Text = u""
        n = sum(1 for c in circuits if fill.changes(c))
        self._status(u"%s: %d of %d circuits change%s." % (
            board.name, n, len(circuits), u", board layout too" if plan is not None else u""),
            "warn" if n or plan is not None else "ok")

    def on_fill(self, sender, args):
        boards = sorted((self.by_key[k] for k in self.ticked), key=lambda b: b.name)
        if not boards:
            self._alert(u"Tick the panels to fill first.")
            return
        if not any(self.boxes.get(k) for k in (fill.NAME, fill.LOADS, fill.DFS, fill.WIRES,
                                               fill.LAYOUT)):
            self._alert(u"Tick what to fill first.")
            return
        work, failed = [], []
        for i, board in enumerate(boards):
            self._status(u"Reading %s (%d of %d)..." % (board.name, i + 1, len(boards)), "")
            try:
                circuits = self.revit["read"](board, self.boxes, self.types, self.values)
                work.append((board, circuits, self.revit["plan"](board, circuits, self.boxes)))
            except Exception as error:
                failed.append((board.name, u"Board", u"Not read: %s" % error, "bad"))
        n = sum(1 for _, cs, _ in work for c in cs if fill.changes(c))
        plans = sum(1 for _, _, p in work if p is not None)
        if not n and not plans:
            self._status(u"Nothing to change on the ticked panels.", "ok")
            self._alert(u"Nothing to change: the ticked panels already have what is ticked.")
            return
        text = u"Write %d circuit%s" % (n, u"" if n == 1 else u"s")
        if plans:
            text += u" and lay out %d board%s (spares, spaces, size)" % (
                plans, u"" if plans == 1 else u"s")
        if not self._ask(text + u" on %d panel%s?\n\nOne undo step in Revit." % (
                len(work), u"" if len(work) == 1 else u"s")):
            return
        self._status(u"Writing...", "")
        try:
            results = self.revit["write_fill"](work)
        except Exception as error:
            self._alert(u"Nothing was written:\n%s" % error)
            return
        self._add_results(failed + results)
        bad = sum(1 for r in results + failed if r[3] == "bad")
        self._status(u"Filled %d panel%s%s." % (len(work), u"" if len(work) == 1 else u"s",
                                                u", %d problem(s): see Results" % bad if bad
                                                else u""), "bad" if bad else "ok")
        if self.current is not None:
            self._preview(self.current)

    # ------------------------------------------------------------ sizing

    def on_tab(self, sender, args):
        index = self.Steps.SelectedIndex
        if index == self._tab:
            return              # a grid inside the tab changed its selection
        self._tab = index
        self._refresh_tab()

    def _fill_sizes(self):
        boards = sorted((self.by_key[k] for k in self.ticked), key=lambda b: b.name)
        self._status(u"Sizing %d panel feeder%s..." % (len(boards), u"" if len(boards) == 1 else u"s"), "")
        self.rows = [self._feeder(board) for board in boards]
        self._show_sizes()

    def _feeder(self, board):
        try:
            return self.revit["feeder"](board, board.name in self.locks)
        except Exception as error:
            row = feeder.FeederRow(board.key, board.name, None)
            row.status, row.state = u"Not read: %s" % error, feeder.BAD
            return row

    def _size_options(self):
        if getattr(self, "_options_set", False):
            return
        self._options_set = True
        for column in self.SizeGrid.Columns:
            header = u"%s" % column.Header
            if header.startswith(u"Cable"):
                column.ItemsSource = ui.strings(feeder.cable_options())
            elif header.startswith(u"Breaker"):
                column.ItemsSource = ui.strings(feeder.breaker_options())

    def _show_sizes(self):
        self._size_options()
        rows = self.rows
        data = [{"key": u"%d" % r.key, "panel": r.panel, "fed": r.fed_from, "kw": kw_text(r.kw),
                 "cable": r.cable_choice(), "earth": r.earth, "breaker": r.breaker_choice(),
                 "now": r.now_text(), "status": r.status, "state": r.state,
                 "lock": r.locked, "can": r.editable}
                for r in rows]
        table = _table(("key", "panel", "fed", "kw", "cable", "earth", "breaker", "now",
                        "status", "state"), data, ("lock", "can"))
        table.ColumnChanged += self.on_size_cell
        self.size_table = table
        self.SizeGrid.ItemsSource = table.DefaultView
        todo = sum(1 for r in rows if r.can)
        self.SizeInfo.Text = u"%d panel%s, %d to change, %d locked" % (
            len(rows), u"" if len(rows) == 1 else u"s", todo, sum(1 for r in rows if r.locked))
        self._status(u"Sizing: %d feeder%s to change." % (todo, u"" if todo == 1 else u"s")
                     if rows else u"Tick the panels to size on the left.", "warn" if todo else "ok")

    def on_size_cell(self, sender, args):
        name = args.Column.ColumnName
        if name not in ("lock", "cable", "breaker"):
            return
        key = int(u"%s" % args.Row["key"])
        index = next((i for i, r in enumerate(self.rows) if r.key == key), None)
        if index is None:
            return
        row = self.rows[index]
        if name == "lock":
            if bool(args.ProposedValue):
                self.locks.add(row.panel)
            else:
                self.locks.discard(row.panel)
            self.revit["save_locks"](self.locks)
            self.rows[index] = self._feeder(self.by_key[key])
        else:
            value = u"%s" % args.ProposedValue
            row.choose(cable=value if name == "cable" else None,
                       breaker=value if name == "breaker" else None)
            self.locks.discard(row.panel)
        from System import Action
        self.win.Dispatcher.BeginInvoke(Action(self._show_sizes))

    def on_size(self, sender, args):
        todo = [r for r in self.rows if r.can]
        if not todo:
            self._alert(u"Nothing to write: every ticked panel's feeder is the same, locked "
                        u"or cannot be sized.")
            return
        if not self._ask(u"Write the cable and breaker of %d panel%s?\n\nOne undo step in Revit." % (
                len(todo), u"" if len(todo) == 1 else u"s")):
            return
        self._status(u"Writing...", "")
        try:
            results = self.revit["write_feeders"](todo)
        except Exception as error:
            self._alert(u"Nothing was written:\n%s" % error)
            return
        self._add_results(results)
        # a cable or breaker picked by hand stays: its panel is locked
        manual = set(r.panel for r in todo if r.manual)
        if manual:
            self.locks |= manual
            self.revit["save_locks"](self.locks)
        self._fill_sizes()

    # ------------------------------------------------------------ isolator + RCD

    def _fill_isos(self):
        boards = sorted((self.by_key[k] for k in self.ticked), key=lambda b: b.name)
        self._status(u"Reading %d panel%s..." % (len(boards), u"" if len(boards) == 1 else u"s"), "")
        for board in boards:
            if board.key in self.isos and self.isos[board.key].edited:
                continue            # keep the hand edits
            try:
                self.isos[board.key] = self.revit["iso"](board, self.values, self.boxes)
            except Exception as error:
                self.isos[board.key] = isolator.BoardIso(board.key, board.name, u"", True, [], 0,
                                                         error=u"Not read: %s" % error)
        self._show_isos()

    def _shown_isos(self):
        return [self.isos[k] for k in sorted(self.ticked, key=lambda k: self.by_key[k].name)
                if k in self.isos]

    def _show_isos(self):
        rows = []
        for iso in self._shown_isos():
            status, state = iso.status()
            b1, b2 = iso.block(0), iso.block(1)
            rows.append({"key": u"%d" % iso.key, "panel": iso.panel, "main": iso.main_text,
                         "isolator": iso.isolator,
                         "rows1": (u"%s: %s" % (b1.name, b1.slots_text(iso.labels))) if b1 else u"",
                         "rcd1": b1.text if b1 else u"",
                         "rows2": (u"%s: %s" % (b2.name, b2.slots_text(iso.labels))) if b2 else u"",
                         "rcd2": b2.text if b2 else u"",
                         "status": status, "state": state})
        table = _table(("key", "panel", "main", "isolator", "rows1", "rcd1", "rows2", "rcd2",
                        "status", "state"), rows)
        table.ColumnChanged += self.on_iso_cell
        self.iso_table = table
        self.IsoGrid.ItemsSource = table.DefaultView
        isos = self._shown_isos()
        todo = sum(1 for i in isos if i.can)
        self.IsoInfo.Text = u"%d panel%s, %d ready" % (len(isos), u"" if len(isos) == 1 else u"s",
                                                       todo)
        self._status(u"Isolator + RCD: %d panel%s ready." % (todo, u"" if todo == 1 else u"s")
                     if isos else u"Tick the panels on the left.", "ok" if todo else "warn")

    def on_iso_cell(self, sender, args):
        name = args.Column.ColumnName
        if name not in ("isolator", "rcd1", "rcd2"):
            return
        iso = self.isos.get(int(u"%s" % args.Row["key"]))
        if iso is not None:
            iso.set_text(name, u"%s" % args.ProposedValue)

    def on_iso(self, sender, args):
        try:
            self.IsoGrid.CommitEdit()
            self.IsoGrid.CommitEdit()
        except Exception:
            pass
        todo = [(self.by_key[i.key], i) for i in self._shown_isos() if i.can]
        if not todo:
            self._alert(u"Nothing to write: tick the panels and check their status.")
            return
        text = u"Merge and fill the isolator and RCD cells in the schedules of %d panel%s?" % (
            len(todo), u"" if len(todo) == 1 else u"s")
        laid = [i for _, i in todo if getattr(i, "layout", None) is not None]
        if laid:
            text += (u"\n\nLighting/FCU and power circuits are mixed in %s, so %s laid out "
                     u"in RCD sections first, as Fill > Spares + spaces + RCD does (%s)." % (
                         u", ".join(i.panel for i in laid),
                         u"it is" if len(laid) == 1 else u"they are",
                         u", ".join(u"%s: %d circuits move" % (i.panel, len(i.layout.moved))
                                    for i in laid)))
        if not self._ask(text + u"\n\nOne undo step in Revit."):
            return
        self._status(u"Writing...", "")
        try:
            results = self.revit["write_iso"](todo)
        except Exception as error:
            self._alert(u"Nothing was written:\n%s" % error)
            return
        self._add_results(results)
        bad = sum(1 for r in results if r[3] == "bad")
        self._show_isos()
        self._status(u"Isolator + RCD written on %d panel%s%s." % (
            len(todo) - bad, u"" if len(todo) - bad == 1 else u"s",
            u", %d failed: see Results" % bad if bad else u""), "bad" if bad else "ok")

    # ------------------------------------------------------------ results

    def _add_results(self, results):
        self.results = list(results) + self.results
        rows = [{"panel": p, "what": w, "result": r, "state": s,
                 "status": {"ok": u"Done", "warn": u"Check", "bad": u"Failed"}.get(s, u"")}
                for p, w, r, s in self.results]
        self.ResultGrid.ItemsSource = _table(("panel", "what", "result", "status", "state"),
                                             rows).DefaultView
        self.ResultsTabText.Text = u"Results (%d)" % len(self.results)

    # ------------------------------------------------------------ setup

    def _setup(self, show):
        from System.Windows import Visibility
        self.SetupPanel.Visibility = Visibility.Visible if show else Visibility.Collapsed

    def _fill_setup(self):
        for style in describe.STYLES:
            self.StyleCombo.Items.Add(STYLE_TEXT[style])
        style = self.values.get("style")
        self.StyleCombo.SelectedIndex = describe.STYLES.index(style) \
            if style in describe.STYLES else 0
        self.UpperBox.IsChecked = bool(self.values.get("upper", True))
        self.HostBox.IsChecked = bool(self.values.get("host_spaces", True))
        self.RingText.Text = u"%g" % fill.ring_limit(self.values.get("ring_w"))
        self._fill_types(self.types)

    def _fill_types(self, types):
        rows = [{"name": t.name, "words": t.words_text(), "df": t.df} for t in types]
        self.type_table = _table(("name", "words", "df"), rows)
        self.TypeGrid.ItemsSource = self.type_table.DefaultView

    def _read_types(self):
        types = []
        for row in self.type_table.Rows:
            try:
                name = u"%s" % row["name"]
                words = u"%s" % row["words"]
                df = u"%s" % row["df"]
            except Exception:
                continue            # a deleted row
            if name in (loadtypes.LIGHTING, loadtypes.POWER):
                words = u""
            types.append(loadtypes.LoadType(name, words.split(u","), df))
        return loadtypes.complete(types)

    def on_setup_reset(self, sender, args):
        self._fill_types(loadtypes.defaults())

    def on_setup_done(self, sender, args):
        try:
            self.TypeGrid.CommitEdit()
            self.TypeGrid.CommitEdit()
        except Exception:
            pass
        self.types = self._read_types()
        self.revit["save_types"](self.types)
        self._fill_types(self.types)
        self.values["style"] = describe.STYLES[max(self.StyleCombo.SelectedIndex, 0)]
        self.values["upper"] = bool(self.UpperBox.IsChecked)
        self.values["host_spaces"] = bool(self.HostBox.IsChecked)
        self.values["ring_w"] = fill.ring_limit(self.RingText.Text)
        self.RingText.Text = u"%g" % self.values["ring_w"]
        self.revit["save_values"](self.values)
        self._setup(False)
        if self.current is not None:
            self._preview(self.current)

    def show(self):
        self.win.ShowDialog()


def show_window(revit, model_text=u""):
    PanelProWindow(revit, model_text).show()
