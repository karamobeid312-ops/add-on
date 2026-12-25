# -*- coding: utf-8 -*-
"""The PanelPro window (WPF), in PanelPro's own "Nameplate" look.

Header: a black nameplate (model, links, panels ticked, circuits, Setup).
Left: the panels, ticked for every tab. Tabs: 1 Fill (cards of what to
write + a preview of the panel clicked, the whole page scrolls), 2 Sizing
(the feeder of each ticked panel), 3 RCD labels (merged isolator / RCD cells of the
panel schedules), 4 Results. Setup (over the tabs): D.F of each load type
and how rooms are written. A progress line over the status bar shows how
far reading and writing are, with the time left.

Nothing is read by itself (user, 2026-12-25: reading on opening was slow):
opening, changing tab, ticking, clicking a panel or a card only shows what
was read before. Refresh (F5) reads what the open tab needs, and Fill reads
the ticked panels that were not read yet. What was read stays right while
the window is open, as Revit waits for it; only PanelPro's own writing,
the cards and Setup make it old.

Works with IronPython 2.7 and CPython 3: XAML loaded with XamlReader,
events wired here, grids fed with System.Data.DataTable. The look is
theme.xaml (only PanelPro uses it; the other tools keep elecui's) with the
bundled Barlow fonts (fonts/, SIL Open Font License). The Revit side comes
in as callbacks from panelpro.command.
"""
from __future__ import division

import os
import re
import time

import elecui as ui
from circuitdesc import describe
from panelpro import feeder, fill, isolator, loadtypes

HERE = os.path.dirname(os.path.abspath(__file__))
XAML_FILE = os.path.join(HERE, "window.xaml")
THEME_FILE = os.path.join(HERE, "theme.xaml")
FONTS_DIR = os.path.join(HERE, "fonts")
MARKER = "<!--PANELPRO-THEME-->"
FONTS = "__FONTS__"
FONT_COPY = "PanelPro-fonts-1"      # folder in %TEMP% (change the number with the fonts)
TITLE = "PanelPro"
NAMES = ("Root", "ModelText", "LinksText", "PlateTicked", "PlateCircuits", "StatusDot",
         "StatusText", "RunBar", "RunText", "CloseButton", "SetupButton", "SearchText",
         "FloorCombo", "AllBox", "PanelCount", "PanelGrid", "Steps", "FillButton", "FillInfo",
         "FillScroll", "NameBox", "LoadsBox", "DfBox", "WiringBox", "LayoutBox", "RcdBox",
         "BalanceBox", "PreviewTitle", "PreviewCount", "BoardText", "PreviewGrid",
         "PreviewEmpty", "PreviewHint", "BoardStrip", "BoardFields", "PhasePanel",
         "PhaseR", "PhaseY", "PhaseB", "PhaseRText", "PhaseYText", "PhaseBText",
         "SizeButton", "SizeInfo", "SizeGrid",
         "ResultGrid", "ResultsTabText", "RefreshButton", "SetupPanel", "SetupDone", "SetupReset",
         "StyleCombo", "UpperBox", "HostBox", "TypeGrid", "RingText", "IsoButton", "IsoInfo",
         "IsoGrid")
ALL_FLOORS = u"All floors"
FILL_TAB, SIZE_TAB, ISO_TAB, RESULTS_TAB = 0, 1, 2, 3
SHIFT_HINT = u"Shift-click ticks every panel between two clicks."
NOT_READ = u"Not read yet"
STYLE_TEXT = {
    describe.NUMBER_NAME: u"Number + name   (012 PUMP ROOM)",
    describe.NAME: u"Name only   (PUMP ROOM)",
    describe.NAME_NUMBER: u"Name + number   (PUMP ROOM 012)",
}


# ---------------------------------------------------------------- look

def theme_body():
    """What is inside theme.xaml's ResourceDictionary."""
    with open(THEME_FILE, "rb") as f:
        text = f.read().decode("utf-8")
    start = text.index(">", text.index("<ResourceDictionary")) + 1
    return text[start:text.rindex("</ResourceDictionary>")]


def fonts_folder():
    """The bundled fonts, copied once into the temp folder: WPF keeps a font
    file open until Revit closes, and an open file inside the extension
    would stop the next unzip over it. The extension's own folder when the
    copy cannot be made."""
    import shutil
    import tempfile
    try:
        target = os.path.join(tempfile.gettempdir(), FONT_COPY)
        if not os.path.isdir(target):
            os.makedirs(target)
        for name in os.listdir(FONTS_DIR):
            source, copy = os.path.join(FONTS_DIR, name), os.path.join(target, name)
            if os.path.isfile(source) and (not os.path.isfile(copy) or
                                           os.path.getsize(copy) != os.path.getsize(source)):
                shutil.copyfile(source, copy)
        return target
    except Exception:
        return FONTS_DIR


def folder_uri(folder):
    """file:/// address of `folder`, ending in /, safe in a XAML font list."""
    folder = folder.rstrip("\\/") + os.sep
    try:
        from System import Uri
        uri = Uri(folder).AbsoluteUri
    except Exception:           # CPython (tests)
        path = folder.replace("\\", "/")
        uri = "file://" + ("" if path.startswith("/") else "/") + path.replace(" ", "%20")
    return uri.replace(",", "%2C").replace("&", "&amp;")


def window_xaml(fonts=None):
    """The window's XAML with PanelPro's theme in it. `fonts`: the folder of
    the Barlow fonts (default: fonts_folder()); False for Segoe UI only."""
    with open(XAML_FILE, "rb") as f:
        text = f.read().decode("utf-8")
    if MARKER not in text:
        raise ValueError("window.xaml has no %s line" % MARKER)
    text = text.replace(MARKER, theme_body(), 1)
    if fonts is False:
        return text.replace(FONTS + "#", "")
    return text.replace(FONTS, folder_uri(fonts or fonts_folder()))


def load_window():
    """Parse the window (with its theme and fonts) and give it Revit as owner."""
    ui.load_references()
    from System.Windows.Markup import XamlReader
    try:
        win = XamlReader.Parse(window_xaml())
    except Exception:
        win = XamlReader.Parse(window_xaml(fonts=False))
    ui.set_owner(win)
    return win


def phase_of(number):
    """'R', 'Y' or 'B' of a one-pole circuit numbered R1, Y3..., else ''."""
    text = (u"%s" % (number if number is not None else u"")).strip().upper()
    if len(text) > 1 and text[0] in u"RYB" and text[1:].isdigit():
        return text[0]
    return u""


def short_rcd(text):
    """'100 mA, 40 A 4P' from 'RCCB 40A 4P 100mA' (else the text as it is)."""
    m = re.match(r"\s*RCCB\s+(\d+(?:\.\d+)?)\s*A\s+(\d)P\s+(\d+)\s*mA\s*$", text or u"")
    return u"%s mA, %s A %sP" % (m.group(3), m.group(1), m.group(2)) if m else (text or u"")


def board_fields(plan):
    """([(label, value)], [(phase, kVA)]) of a board's new layout (a
    circuitdesc.spares.BoardPlan), for the strip under the preview."""
    def plural(n, word):
        return u"%d %s%s" % (n, word, u"" if n == 1 else u"s")
    ways = u"%d ways" % plan.ways
    if plan.too_big:
        ways += u", split the board"
    elif plan.old_ways and plan.old_ways != plan.ways:
        ways += u" (was %d)" % plan.old_ways
    fields = [(u"Board", ways)]
    dropped = sum((getattr(plan, "spare_cut", None) or {}).values())
    if dropped and not plan.too_big:
        fields.append((u"Spares dropped", u"%d to fit 42 ways" % dropped))
    sections = sorted(plan.rcds)
    for n, section in enumerate(sections):
        spares = len(plan.spare_slots.get(section) or [])
        count = u"%d + %s" % (plan.counts.get(section, 0), plural(spares, u"spare"))
        if plan.write_rcd:
            label = u"RCD %d" % (n + 1) if len(sections) > 1 else u"RCD"
            fields.append((label, u"%s: %s" % (short_rcd(plan.rcds[section]), count)))
        else:
            fields.append((u"Circuits", count))
    fields.append((u"Spaces", u"%d" % len(plan.spaces)))
    if plan.moved:
        fields.append((u"Moved", plural(len(plan.moved), u"circuit")))
    phases = []
    if plan.per_way == 3 and plan.balance:
        phases = [(p, va / 1000.0) for p, va in zip(u"RYB", plan.phase_loads)]
    return fields, phases


def progress_text(share, elapsed):
    """'45 %, about 1 min left' for the progress line (share done, 0 to 1;
    seconds gone)."""
    text = u"%d %%" % int(round(share * 100))
    if share < 0.05 or share >= 1.0 or elapsed < 2:
        return text
    left = elapsed * (1 - share) / share
    if left < 60:
        return text + u", about %d s left" % max(5, int(round(left / 5.0)) * 5)
    return text + u", about %d min left" % int(round(left / 60.0))


def to_read(keys, read, kept=()):
    """Which of the ticked panels `keys` Refresh reads: those not in `read`
    yet; when all were read before, all of them again except `kept` (changed
    by hand and not written)."""
    new = [k for k in keys if k not in read]
    return new or [k for k in keys if k not in kept]


def not_read_text(unread):
    """'2 ticked panels not read yet'."""
    return u"%d ticked panel%s not read yet" % (unread, u"" if unread == 1 else u"s")


def unread_text(unread, ticked):
    """What to press for the ticked panels not read yet ('' when none)."""
    if not unread:
        return u""
    if unread == ticked:
        return u"Press Refresh (F5) to read the %s." % (
            u"ticked panel" if ticked == 1 else u"%d ticked panels" % ticked)
    return u"%s: press Refresh (F5)." % not_read_text(unread)


def preview_hint(name):
    """In place of the preview while panel `name` (None: none) is not read."""
    if not name:
        return u"Click a panel on the left, then press Refresh (F5) to preview it."
    return u"Press Refresh (F5) to preview %s. You can also fill without a preview." % name


def info_text(*parts):
    """The parts that say something, one after the other."""
    return u" ".join(p for p in parts if p)


def left_out_text(unread):
    """For the confirm box: ticked panels not read yet are not written."""
    if not unread:
        return u""
    return u"\n\n%s %s left out. Press Refresh to read %s first." % (
        not_read_text(unread), u"is" if unread == 1 else u"are", u"it" if unread == 1 else u"them")


def thousands(n):
    """'2,040' for 2040."""
    text = u"%d" % n
    head = len(text) % 3 or 3
    return u",".join([text[:head]] + [text[i:i + 3] for i in range(head, len(text), 3)])


def links_text(count):
    """The Links field of the nameplate."""
    if count is None:
        return u""
    if not count:
        return u"None"
    return u"%d model%s" % (count, u"" if count == 1 else u"s")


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
      read(board, boxes, types, values, progress) -> [Circuit]
      plan(board, circuits, boxes) -> BoardPlan or None
      write_fill([(board, circuits, plan)], progress) -> [(panel, what, result, state)]
      feeder(board, locked) -> FeederRow
      write_feeders([FeederRow]) -> [(panel, what, result, state)]
      iso(board, values, boxes, progress) -> isolator.BoardIso
      write_iso([(board, BoardIso)], progress) -> [results]
      (progress(done, total) counts the circuits read; progress(done, total,
      text) the panels written)
      links -> number of linked models (the nameplate's Links field)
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
        self.current = None             # board key of the preview
        self.shown = None               # board key whose circuits the preview shows
        self.anchor = None              # panel box clicked last (for shift-click)
        self.previews = {}              # board key -> (circuits, plan) read for Fill
        self.feeders = {}               # board key -> FeederRow read for Sizing
        self.rows = []                  # FeederRow of the ticked panels read
        self.isos = {}                  # board key -> BoardIso read for RCD labels
        self.iso_table = None
        self.results = []
        self.panel_table = self.size_table = self.type_table = None
        self._tab = FILL_TAB
        self._quiet = False
        self._busy = False              # reading or writing: clicks wait
        self._started = 0.0             # time the run began
        self._painted = 0.0             # time the progress line last moved
        self.win = load_window()
        for name in NAMES:
            setattr(self, name, self.win.FindName(name))
        self._nameplate(model_text, revit.get("links"))
        self._fill_floors()
        self._set_boxes()
        self._fill_setup()
        self._wire()
        self._fill_panels()
        picked = self._ticked_boards()
        self._show_preview(picked[0].key if picked else None)
        self._status(u"Ready. Panels are read when you press Refresh (F5) or Fill.", "")

    # ------------------------------------------------------------ wiring

    def _wire(self):
        self.win.Closing += self.on_closing
        self.win.PreviewKeyDown += self.on_key
        self.RefreshButton.Click += self.on_refresh
        self.PreviewGrid.PreviewMouseWheel += self.on_preview_wheel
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

    def _nameplate(self, model, links):
        self.ModelText.Text = model or u""
        self.ModelText.ToolTip = model or None
        self.LinksText.Text = links_text(links)
        if links == 0:
            self.LinksText.Foreground = self.win.FindResource("WarnBrush")
            self.LinksText.ToolTip = u"No linked model: Load Name needs the arch link"

    def on_closing(self, sender, args):
        if self._busy:
            args.Cancel = True          # Revit is still reading or writing

    def on_preview_wheel(self, sender, args):
        """The preview shows all its rows: the wheel scrolls the Fill page."""
        args.Handled = True
        self.FillScroll.ScrollToVerticalOffset(self.FillScroll.VerticalOffset - args.Delta * 0.4)

    # ------------------------------------------------------------ progress line

    def _run(self, on):
        """Start (on) or end a run of reading or writing: clicks wait, and
        the progress line shows once the run takes more than a moment."""
        from System.Windows import Visibility
        self._busy = on
        self._started = time.time()
        self._painted = 0.0
        self.Root.IsHitTestVisible = not on
        self.RunBar.Value = 0
        self.RunText.Text = u""
        if not on:
            self.RunBar.Visibility = self.RunText.Visibility = Visibility.Collapsed
            self.win.Cursor = None
        ui.pump(self.win)

    def _progress(self, done, total, text):
        """The line at done / total, the step running and the time left."""
        from System.Windows import Visibility
        from System.Windows.Input import Cursors
        share = min(max(float(done) / total, 0.0), 1.0) if total else 0.0
        now = time.time()
        if 0.0 < share < 1.0 and now - self._painted < 0.1:
            return              # drawing it more often would slow the work
        self._painted = now
        elapsed = now - self._started
        if self.RunBar.Visibility != Visibility.Visible and elapsed > 0.4:
            self.RunBar.Visibility = self.RunText.Visibility = Visibility.Visible
            self.win.Cursor = Cursors.Wait
        self.RunBar.Value = share * 100
        self.RunText.Text = progress_text(share, elapsed)
        self.StatusText.Text = text
        self.StatusDot.Fill = self.win.FindResource("NoneBrush")
        ui.pump(self.win)

    def _reading(self, i, n, board):
        """Start panel i of n in a run of reading; the progress(done, total)
        its circuits report to."""
        text = u"Reading %s..." % board.name if n == 1 else \
            u"Reading %s (%d of %d)..." % (board.name, i + 1, n)
        self._progress(i, n, text)
        return lambda done, total: self._progress(i + float(done) / max(total, 1), n, text)

    # ------------------------------------------------------------ refresh

    def on_key(self, sender, args):
        from System.Windows.Input import Key
        if self._busy:
            args.Handled = True         # keys wait like clicks do
        elif args.Key == Key.F5:
            args.Handled = True
            self.on_refresh(sender, args)

    def on_refresh(self, sender, args):
        """Read what the open tab shows: the only way anything is read,
        apart from Fill."""
        from System.Windows import Visibility
        if self._busy or self.SetupPanel.Visibility == Visibility.Visible:
            return
        if self._tab == FILL_TAB:
            self._read_preview()
        elif self._tab == SIZE_TAB:
            self._commit(self.SizeGrid)
            self._read_sizes()
        elif self._tab == ISO_TAB:
            self._commit(self.IsoGrid)
            self._read_isos()

    def _commit(self, grid):
        """End the typing in a cell, so its text counts."""
        try:
            grid.CommitEdit()           # the cell
            grid.CommitEdit()           # its row
        except Exception:
            pass

    def _show_tab(self):
        """The open tab with what was read before (nothing is read here)."""
        if self._tab == SIZE_TAB:
            self._show_sizes()
        elif self._tab == ISO_TAB:
            self._show_isos()
        self.RefreshButton.IsEnabled = self._tab != RESULTS_TAB

    def _ticked_boards(self):
        return sorted((self.by_key[k] for k in self.ticked), key=lambda b: b.name)

    def _forget_isos(self, keys=None, edited=False):
        """Drop what the RCD labels tab read of these panels (default: all),
        as it is old now. Texts typed by hand stay unless `edited`."""
        for key in list(self.isos if keys is None else keys):
            iso = self.isos.get(key)
            if iso is not None and (edited or not iso.edited):
                del self.isos[key]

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
        self.PanelCount.Text = SHIFT_HINT if len(shown) == len(self.boards) else \
            u"%d of %d panels shown. %s" % (len(shown), len(self.boards), SHIFT_HINT)
        self._counts()

    def _counts(self):
        ticked = [self.by_key[k] for k in self.ticked]
        circuits = sum(len(b.systems) for b in ticked)
        self.PlateTicked.Text = u"%d of %d" % (len(ticked), len(self.boards))
        self.PlateCircuits.Text = thousands(circuits)
        n = len(ticked)
        self.FillInfo.Text = (u"%d panel%s and %s circuit%s will be filled with the parameters "
                              u"ticked." % (n, u"" if n == 1 else u"s", thousands(circuits),
                                            u"" if circuits == 1 else u"s")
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
        self._show_tab()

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
        self._show_tab()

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
        if key != self.current:
            self._show_preview(key)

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
        self._show_tab()

    # ------------------------------------------------------------ fill

    def on_box(self, sender, args):
        balance = self.boxes.get(fill.BALANCE)
        for key, box in self._box_controls().items():
            self.boxes[key] = bool(box.IsChecked)
        self.RcdBox.IsEnabled = self.BalanceBox.IsEnabled = bool(self.boxes.get(fill.LAYOUT))
        self.revit["save_boxes"](self.boxes)
        if self.boxes.get(fill.BALANCE) != balance:
            self._forget_isos()         # mixed boards are laid out with it
        self._outdated()

    def _outdated(self):
        """The cards or Setup changed: what was read for Fill is old. The
        preview says so and stays; nothing is read."""
        self.previews = {}
        if self.shown is None:
            self._show_preview(self.current)
        else:
            self.PreviewCount.Text = u"Out of date: press Refresh (F5)"
            self.PreviewCount.Foreground = self.win.FindResource("WarnTextBrush")

    def _read_board(self, board, progress):
        """Read a panel with the cards and Setup as they are now."""
        circuits = self.revit["read"](board, self.boxes, self.types, self.values, progress)
        self.previews[board.key] = (circuits, self.revit["plan"](board, circuits, self.boxes))

    def _read_preview(self):
        """Refresh on the Fill tab: read the panel clicked last (else the
        first one ticked)."""
        ticked = self._ticked_boards()
        if self.current is None and not ticked:
            self._status(u"Click a panel on the left first, then press Refresh (F5).", "warn")
            return
        board = self.by_key[self.current] if self.current is not None else ticked[0]
        error = None
        self._run(True)
        try:
            self._read_board(board, self._reading(0, 1, board))
        except Exception as e:
            self.previews.pop(board.key, None)
            error = u"%s could not be read: %s" % (board.name, e)
        seconds = time.time() - self._started
        self._run(False)
        self._show_preview(board.key, error)
        if error:
            self._status(error, "bad")
        else:
            self._status(u"%s read in %.1f s." % (board.name, seconds), "ok")

    def _show_preview(self, key, note=None):
        """Panel `key` as it was read, else how to read it (or `note`)."""
        from System.Windows import Visibility
        self.current = key
        read = self.previews.get(key)
        self.shown = key if read is not None else None
        name = self.by_key[key].name if key is not None else None
        self.PreviewTitle.Text = u"Preview of %s" % name if name else u"Preview"
        here, gone = Visibility.Visible, Visibility.Collapsed
        self.PreviewGrid.Visibility = gone if read is None else here
        self.PreviewEmpty.Visibility = here if read is None else gone
        if read is None:
            self.PreviewGrid.ItemsSource = None
            self.PreviewCount.Text = u""
            self.PreviewHint.Text = note or preview_hint(name)
            self._board_strip(None, u"")
            return
        circuits, plan = read
        rows = []
        for c in circuits:
            status, state = fill.status(c)
            t = getattr(c, "load_type", None)
            rows.append({"number": c.number, "phase": phase_of(c.number),
                         "name": c.new or c.old, "df": fill.df(c),
                         "type": t.name if t is not None else (u"Feeder" if c.feeder else u""),
                         "mcb": fill.mcb(c), "status": status, "state": state})
        self.PreviewGrid.ItemsSource = _table(
            ("number", "phase", "name", "type", "df", "mcb", "status", "state"), rows).DefaultView
        if not self.boxes.get(fill.LAYOUT):
            self._board_strip(None, u"")
        elif plan is None:
            self._board_strip(None, u"Board layout: spares, spaces and size already as they "
                                    u"should be.")
        else:
            self._board_strip(plan, u"")
        n = sum(1 for c in circuits if fill.changes(c))
        if n or plan is not None:
            text = u"%d of %d circuits change%s" % (
                n, len(circuits), u", board layout too" if plan is not None else u"")
            self.PreviewCount.Foreground = self.win.FindResource("WarnTextBrush")
        else:
            text = u"Nothing changes"
            self.PreviewCount.Foreground = self.win.FindResource("OkTextBrush")
        self.PreviewCount.Text = text

    def _board_strip(self, plan, text):
        """The board's new layout as a rating plate under the preview, or a
        line of text."""
        from System.Windows import Visibility
        self.BoardText.Text = text
        self.BoardText.Visibility = Visibility.Visible if text else Visibility.Collapsed
        if plan is None:
            self.BoardStrip.Visibility = Visibility.Collapsed
            self.BoardFields.ItemsSource = None
            return
        fields, phases = board_fields(plan)
        self.BoardFields.ItemsSource = _table(
            ("label", "value"), [{"label": l, "value": v} for l, v in fields]).DefaultView
        if phases:
            top = max([kva for _, kva in phases] + [0.001])
            bars = {u"R": (self.PhaseR, self.PhaseRText), u"Y": (self.PhaseY, self.PhaseYText),
                    u"B": (self.PhaseB, self.PhaseBText)}
            for phase, kva in phases:
                bar, label = bars[phase]
                bar.Width = 10 + 50 * kva / top
                label.Text = u"%s %.1f" % (phase, kva)
            self.PhasePanel.Visibility = Visibility.Visible
        else:
            self.PhasePanel.Visibility = Visibility.Collapsed
        self.BoardStrip.Visibility = Visibility.Visible

    def on_fill(self, sender, args):
        boards = self._ticked_boards()
        if not boards:
            self._alert(u"Tick the panels to fill first.")
            return
        if not any(self.boxes.get(k) for k in (fill.NAME, fill.LOADS, fill.DFS, fill.WIRES,
                                               fill.LAYOUT)):
            self._alert(u"Tick what to fill first.")
            return
        if self._busy:
            return
        failed = []
        unread = [b for b in boards if b.key not in self.previews]
        self._run(True)
        try:
            for i, board in enumerate(unread):
                try:
                    self._read_board(board, self._reading(i, len(unread), board))
                except Exception as error:
                    failed.append((board.name, u"Board", u"Not read: %s" % error, "bad"))
        finally:
            self._run(False)
        work = [(b,) + self.previews[b.key] for b in boards if b.key in self.previews]
        if any(b.key == self.current for b in unread):
            self._show_preview(self.current)
        n = sum(1 for _, cs, _ in work for c in cs if fill.changes(c))
        plans = sum(1 for _, _, p in work if p is not None)
        if not n and not plans:
            if failed:
                self._add_results(failed)
                self._status(u"%d panel(s) could not be read: see Results." % len(failed), "bad")
                return
            self._status(u"Nothing to change on the ticked panels.", "ok")
            self._alert(u"Nothing to change: the ticked panels already have what is ticked.")
            return
        text = u"Write %d circuit%s" % (n, u"" if n == 1 else u"s")
        if plans:
            text += u" and lay out %d board%s (spares, spaces, size)" % (
                plans, u"" if plans == 1 else u"s")
        if not self._ask(text + u" on %d panel%s?\n\nOne undo step in Revit." % (
                len(work), u"" if len(work) == 1 else u"s")):
            self._status(u"Nothing was written.", "")
            return
        self._status(u"Writing...", "")
        self._run(True)
        try:
            results = self.revit["write_fill"](work, self._progress)
        except Exception as error:
            self._run(False)
            self._status(u"Revit refused the changes: nothing was written.", "bad")
            self._alert(u"Nothing was written:\n%s" % error)
            return
        seconds = time.time() - self._started
        self._run(False)
        self._add_results(failed + results)
        bad = sum(1 for r in results + failed if r[3] == "bad")
        self._status(u"Filled %d panel%s in %.1f s%s." % (
            len(work), u"" if len(work) == 1 else u"s", seconds,
            u", %d problem(s): see Results" % bad if bad else u""), "bad" if bad else "ok")
        for board, circuits, plan in work:
            if plan is None and not any(fill.changes(c) for c in circuits):
                continue                # nothing was written on it
            self.previews.pop(board.key, None)      # what was read is old now
            # new rows: labels typed for the old ones no longer fit
            self._forget_isos([board.key], edited=plan is not None)
            if board.key == self.current:
                self._show_preview(board.key, u"%s is filled. Press Refresh (F5) to read it "
                                              u"again." % board.name)

    # ------------------------------------------------------------ sizing

    def on_tab(self, sender, args):
        index = self.Steps.SelectedIndex
        if index == self._tab:
            return              # a grid inside the tab changed its selection
        self._tab = index
        self._show_tab()

    def _read_sizes(self):
        """Refresh on the Sizing tab: read the ticked panels' feeders."""
        kept = set(k for k, r in self.feeders.items() if r.manual and r.can)
        keys = to_read([b.key for b in self._ticked_boards()], self.feeders, kept)
        self._run(True)
        try:
            for i, key in enumerate(keys):
                self._reading(i, len(keys), self.by_key[key])
                self.feeders[key] = self._feeder(self.by_key[key])
        finally:
            self._run(False)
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
        """The ticked panels' feeders as they were read."""
        self._size_options()
        boards = self._ticked_boards()
        rows = self.rows = [self.feeders[b.key] for b in boards if b.key in self.feeders]
        unread = len(boards) - len(rows)
        data = []
        for b in boards:
            r = self.feeders.get(b.key)
            if r is None:
                data.append({"key": u"%d" % b.key, "panel": b.name, "status": NOT_READ,
                             "lock": b.name in self.locks})
                continue
            data.append({"key": u"%d" % r.key, "panel": r.panel, "fed": r.fed_from,
                         "kw": kw_text(r.kw), "cable": r.cable_choice(), "earth": r.earth,
                         "breaker": r.breaker_choice(), "now": r.now_text(), "status": r.status,
                         "state": r.state, "lock": r.locked, "can": r.editable})
        table = _table(("key", "panel", "fed", "kw", "cable", "earth", "breaker", "now",
                        "status", "state"), data, ("lock", "can"))
        table.ColumnChanged += self.on_size_cell
        self.size_table = table
        self.SizeGrid.ItemsSource = table.DefaultView
        todo = sum(1 for r in rows if r.can)
        self.SizeInfo.Text = info_text(
            u"%d panel%s, %d to change, %d locked." % (
                len(rows), u"" if len(rows) == 1 else u"s", todo,
                sum(1 for r in rows if r.locked)) if rows else u"",
            unread_text(unread, len(boards)))
        if not boards:
            self._status(u"Tick the panels to size on the left.", "")
        elif unread:
            self._status(not_read_text(unread) + u".", "")
        else:
            self._status(u"Sizing: %d feeder%s to change." % (todo, u"" if todo == 1 else u"s"),
                         "warn" if todo else "ok")

    def on_size_cell(self, sender, args):
        name = args.Column.ColumnName
        if name not in ("lock", "cable", "breaker"):
            return
        key = int(u"%s" % args.Row["key"])
        row = self.feeders.get(key)
        if row is None:
            pass                        # not read yet: the cell is put back
        elif name == "lock":
            if bool(args.ProposedValue):
                self.locks.add(row.panel)
            else:
                self.locks.discard(row.panel)
            self.revit["save_locks"](self.locks)
            self.feeders[key] = self._feeder(self.by_key[key])
        else:
            value = u"%s" % args.ProposedValue
            row.choose(cable=value if name == "cable" else None,
                       breaker=value if name == "breaker" else None)
            self.locks.discard(row.panel)
        from System import Action
        self.win.Dispatcher.BeginInvoke(Action(self._show_sizes))

    def on_size(self, sender, args):
        todo = [r for r in self.rows if r.can]
        unread = len(self.ticked) - len(self.rows)
        if not todo:
            self._alert(u"Nothing to write yet. %s" % unread_text(unread, len(self.ticked))
                        if unread else
                        u"Nothing to write: every ticked panel's feeder is the same, locked "
                        u"or cannot be sized.")
            return
        if self._busy or not self._ask(
                u"Write the cable and breaker of %d panel%s?%s\n\nOne undo step in Revit." % (
                    len(todo), u"" if len(todo) == 1 else u"s", left_out_text(unread))):
            return
        self._run(True)
        try:
            self._progress(0, 1, u"Writing the feeders of %d panel%s..." % (
                len(todo), u"" if len(todo) == 1 else u"s"))
            results = self.revit["write_feeders"](todo)
        except Exception as error:
            self._run(False)
            self._status(u"Revit refused the changes: nothing was written.", "bad")
            self._alert(u"Nothing was written:\n%s" % error)
            return
        self._run(False)
        self._add_results(results)
        # a cable or breaker picked by hand stays: its panel is locked
        manual = set(r.panel for r in todo if r.manual)
        if manual:
            self.locks |= manual
            self.revit["save_locks"](self.locks)
        done = [r for r, result in zip(todo, results) if result[3] == "ok"]
        for row in done:
            row.mark_written()
        self._forget_isos([r.key for r in done])        # their main breaker may be new
        self._show_sizes()
        bad = len(todo) - len(done)
        self._status(u"Feeder written on %d panel%s%s." % (
            len(done), u"" if len(done) == 1 else u"s",
            u", %d failed: see Results" % bad if bad else u""), "bad" if bad else "ok")

    # ------------------------------------------------------------ RCD labels

    def _read_isos(self):
        """Refresh on the RCD labels tab: read the ticked panels."""
        edited = set(k for k, i in self.isos.items() if i.edited)
        keys = to_read([b.key for b in self._ticked_boards()], self.isos, edited)
        self._run(True)
        try:
            for i, key in enumerate(keys):
                board = self.by_key[key]
                try:
                    self.isos[key] = self.revit["iso"](board, self.values, self.boxes,
                                                       self._reading(i, len(keys), board))
                except Exception as error:
                    self.isos[key] = isolator.BoardIso(
                        key, board.name, u"", True, [], 0, error=u"Not read: %s" % error)
        finally:
            self._run(False)
        self._show_isos()

    def _shown_isos(self):
        return [self.isos[b.key] for b in self._ticked_boards() if b.key in self.isos]

    def _show_isos(self):
        """The ticked panels' labels as they were read."""
        boards = self._ticked_boards()
        rows = []
        for b in boards:
            iso = self.isos.get(b.key)
            if iso is None:
                rows.append({"key": u"%d" % b.key, "panel": b.name, "status": NOT_READ})
                continue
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
        unread = len(boards) - len(isos)
        todo = sum(1 for i in isos if i.can)
        self.IsoInfo.Text = info_text(
            u"%d panel%s, %d ready." % (len(isos), u"" if len(isos) == 1 else u"s", todo)
            if isos else u"",
            unread_text(unread, len(boards)))
        if not boards:
            self._status(u"Tick the panels to label on the left.", "")
        elif unread:
            self._status(not_read_text(unread) + u".", "")
        else:
            self._status(u"RCD labels: %d panel%s ready." % (todo, u"" if todo == 1 else u"s"),
                         "ok" if todo else "warn")

    def on_iso_cell(self, sender, args):
        name = args.Column.ColumnName
        if name not in ("isolator", "rcd1", "rcd2"):
            return
        iso = self.isos.get(int(u"%s" % args.Row["key"]))
        if iso is not None:
            iso.set_text(name, u"%s" % args.ProposedValue)
            return
        from System import Action       # not read yet: the cell is put back
        self.win.Dispatcher.BeginInvoke(Action(self._show_isos))

    def on_iso(self, sender, args):
        self._commit(self.IsoGrid)
        todo = [(self.by_key[i.key], i) for i in self._shown_isos() if i.can]
        unread = len(self.ticked) - len(self._shown_isos())
        if not todo:
            self._alert(u"Nothing to write yet. %s" % unread_text(unread, len(self.ticked))
                        if unread else
                        u"Nothing to write: tick the panels and check their status.")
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
        if self._busy or not self._ask(text + left_out_text(unread) +
                                       u"\n\nOne undo step in Revit."):
            return
        self._run(True)
        try:
            results = self.revit["write_iso"](todo, self._progress)
        except Exception as error:
            self._run(False)
            self._status(u"Revit refused the changes: nothing was written.", "bad")
            self._alert(u"Nothing was written:\n%s" % error)
            return
        self._run(False)
        self._add_results(results)
        bad = sum(1 for r in results if r[3] == "bad")
        for iso in laid:                # their circuits moved
            self.previews.pop(iso.key, None)
            if iso.key == self.current:
                self._show_preview(iso.key)
        self._show_isos()
        self._status(u"RCD labels written on %d panel%s%s." % (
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
        self._commit(self.TypeGrid)
        before = self._setup_state()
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
        if self._setup_state() != before:
            self._forget_isos()         # load types decide the RCD sections
            self._outdated()
            self._show_tab()

    def _setup_state(self):
        return ([(t.name, t.words_text(), t.df) for t in self.types], dict(self.values))

    def show(self):
        self.win.ShowDialog()


def show_window(revit, model_text=u""):
    PanelProWindow(revit, model_text).show()
