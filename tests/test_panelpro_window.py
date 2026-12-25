# -*- coding: utf-8 -*-
"""The PanelPro window driven with stand-ins for WPF and for Revit: what it
reads from the model, and when (user, 2026-12-25: only when asked)."""
import sys
import types

import pytest

from circuitdesc import describe
from circuitdesc.describe import POWER, Circuit
from circuitdesc.spares import SECTION_30MA
from panelpro import feeder, fill, isolator, loadtypes, window_ui

SHOW, HIDE = "Visible", "Collapsed"


# ---------------------------------------------------------------- stand-ins

class Event(object):
    """A .NET event: handlers added with +=, called by fire()."""

    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def fire(self, args=None):
        for handler in self.handlers:
            handler(self, args)


class Args(object):
    Handled = Cancel = False

    def __init__(self, **values):
        self.__dict__.update(values)


class Items(list):
    def Add(self, item):
        self.append(item)
        return item


class Control(object):
    """Any WPF control: a few properties, and events made when wired."""
    Text = u""
    Visibility = SHOW
    IsChecked = False
    IsEnabled = True
    SelectedIndex = 0
    SelectedItem = ItemsSource = Foreground = None
    Columns = ()

    def __init__(self):
        self.Items = Items()

    def __getattr__(self, name):
        if name[:1].isupper():
            value = Event()
            setattr(self, name, value)
            return value
        raise AttributeError(name)

    def CommitEdit(self):
        return True


class Window(Control):
    def __init__(self):
        Control.__init__(self)
        self.controls = dict((name, Control()) for name in window_ui.NAMES)
        for name in ("SetupPanel", "RunBar", "RunText", "PreviewEmpty"):
            self.controls[name].Visibility = HIDE
        self.Dispatcher = Args(BeginInvoke=lambda action: action())

    def FindName(self, name):
        return self.controls[name]

    def FindResource(self, name):
        return name


class Table(object):
    """System.Data.DataTable: rows are dicts."""

    def __init__(self, name):
        self.Rows = self.DefaultView = Items()
        self.Columns = Args(Add=lambda name, kind: Args(DefaultValue=None))
        self.ColumnChanged = Event()

    def NewRow(self):
        return {}

    def AcceptChanges(self):
        pass


class Revit(object):
    """The callbacks of panelpro.command, with a log of what was read."""

    def __init__(self, count=3):
        self.reads, self.writes, self.fail = [], [], set()
        self.meanwhile = None           # called while a panel is read
        self.boards = [Args(key=k, name=u"DB-0%d" % k, level=u"GF", elevation=0.0,
                            systems=[None] * 2) for k in range(1, count + 1)]

    def _log(self, what, board, progress=None):
        self.reads.append((what, board.key))
        if board.key in self.fail:
            raise ValueError("no access")
        if self.meanwhile:
            self.meanwhile()
        for done in range(2 if progress else 0):
            progress(done, 2)

    def read(self, board, boxes, load_types, values, progress=None):
        self._log("fill", board, progress)
        c = Circuit(None, board.name, u"R1", 1, u"OLD", [u"012 ROOM"], False,
                    [(u"SOCKET", 100.0)], [(u"", u"", u"")] * 6, POWER, {"MCB": u"16"})
        return [fill.apply(c, boxes, loadtypes.defaults()[-1])]

    def feeder(self, board, locked):
        self._log("size", board)
        return feeder.FeederRow(board.key, board.name, 12.0, locked=locked)

    def iso(self, board, values, boxes, progress=None):
        self._log("iso", board, progress)
        return isolator.BoardIso(board.key, board.name, u"63AT/100AF", True,
                                 [isolator.Block(SECTION_30MA, 1, 12)], 12)

    def write_fill(self, work, progress):
        self.writes.append([b.key for b, _, _ in work])
        progress(1, 1, u"Saving the changes in Revit...")
        return [(b.name, u"R1", u"name", "ok") for b, _, _ in work]

    def write_feeders(self, rows):
        self.writes.append([r.key for r in rows])
        return [(r.panel, u"Feeder", r.new_text(), "ok") for r in rows]

    def write_iso(self, items, progress):
        self.writes.append([b.key for b, _ in items])
        for _, iso in items:
            iso.written = (u"Written", "ok")
        return [(b.name, u"RCD labels", u"Written", "ok") for b, _ in items]

    def callbacks(self, picked):
        nothing = lambda *args: None
        return {"boards": self.boards, "picked": picked, "read": self.read, "plan": nothing,
                "write_fill": self.write_fill, "feeder": self.feeder,
                "write_feeders": self.write_feeders, "iso": self.iso, "write_iso": self.write_iso,
                "boxes": dict(fill.DEFAULT_BOXES), "save_boxes": nothing,
                "types": loadtypes.defaults(), "save_types": nothing,
                "values": {"style": describe.NUMBER_NAME, "upper": True, "host_spaces": True,
                           "ring_w": 1600.0},
                "save_values": nothing, "locks": (), "save_locks": nothing, "links": 1}


class Tool(object):
    """PanelPro opened on `revit`, with the mouse and keys a person uses."""

    def __init__(self, revit, picked=()):
        self.revit = revit
        self.ui = window_ui.PanelProWindow(revit.callbacks(set(picked)), u"Model")
        self.alerts, self.asked, self.answer = [], [], True
        self.ui._alert = self.alerts.append
        self.ui._ask = lambda text: self.asked.append(text) or self.answer

    def reads(self):
        """What was read since the last call."""
        out, self.revit.reads[:] = list(self.revit.reads), []
        return out

    def tick(self, *keys):
        for key in keys:
            row = [r for r in self.ui.panel_table.Rows if r["key"] == u"%d" % key][0]
            self.cell(self.ui.panel_table, row, "write", not row["write"])

    def cell(self, table, row, column, value):
        row[column] = value
        table.ColumnChanged.fire(Args(Column=Args(ColumnName=column), Row=row,
                                      ProposedValue=value))

    def panel(self, key):
        self.ui.PanelGrid.SelectedItem = {"key": u"%d" % key}
        self.ui.PanelGrid.SelectionChanged.fire()

    def tab(self, index):
        self.ui.Steps.SelectedIndex = index
        self.ui.Steps.SelectionChanged.fire()

    def card(self, box):
        box.IsChecked = not box.IsChecked
        box.Click.fire()

    def refresh(self):
        self.ui.RefreshButton.Click.fire()

    def key(self, name):
        """Press a key; True when the window kept it for itself."""
        args = Args(Key=name)
        self.ui.win.PreviewKeyDown.fire(args)
        return args.Handled

    def f5(self):
        return self.key("F5")

    def statuses(self, grid):
        return [r["status"] for r in grid.ItemsSource]


@pytest.fixture
def opened(monkeypatch):
    """opened(revit, picked) -> Tool, with fake .NET modules in place."""
    def module(name, **names):
        made = types.ModuleType(name)
        made.__dict__.update(names)
        monkeypatch.setitem(sys.modules, name, made)
    module("System", Action=lambda f: f, String=lambda text: text, Boolean=bool)
    module("System.Data", DataTable=Table)
    module("System.Windows", Visibility=Args(Visible=SHOW, Collapsed=HIDE))
    module("System.Windows.Input", Key=Args(F5="F5"), Cursors=Args(Wait="Wait"))
    monkeypatch.setattr(window_ui, "load_window", Window)
    monkeypatch.setattr(window_ui.ui, "strings", list)
    return Tool


# ---------------------------------------------------------------- only when asked

def test_opening_reads_nothing(opened):
    tool = opened(Revit(), picked=[2])
    assert tool.reads() == []
    assert len(tool.ui.panel_table.Rows) == 3 and tool.ui.ticked == {2}
    assert tool.ui.PreviewHint.Text.startswith(u"Press Refresh (F5) to preview DB-02.")
    assert (tool.ui.PreviewEmpty.Visibility, tool.ui.PreviewGrid.Visibility) == (SHOW, HIDE)


def test_ticks_clicks_tabs_cards_and_setup_read_nothing(opened):
    tool = opened(Revit())
    tool.tick(1, 3)
    tool.panel(2)
    for index in (window_ui.SIZE_TAB, window_ui.ISO_TAB, window_ui.RESULTS_TAB, window_ui.FILL_TAB):
        tool.tab(index)
        tool.tick(2)
        tool.panel(1)
    tool.ui.AllBox.IsChecked = True
    tool.ui.AllBox.Click.fire()
    for box in tool.ui._box_controls().values():
        tool.card(box)
    tool.ui.RingText.Text = u"2000"
    tool.ui.SetupDone.Click.fire()
    assert tool.reads() == []


def test_refresh_and_f5_read_the_panel_clicked(opened):
    tool = opened(Revit())
    tool.panel(2)
    tool.refresh()
    assert tool.reads() == [("fill", 2)]
    assert tool.statuses(tool.ui.PreviewGrid) == [u"Changes: name, loads, wiring"]
    assert (tool.ui.PreviewEmpty.Visibility, tool.ui.PreviewGrid.Visibility) == (HIDE, SHOW)
    assert tool.ui.StatusText.Text.startswith(u"DB-02 read in ")
    tool.panel(1)                       # not read: the hint, not DB-02's circuits
    assert tool.ui.PreviewGrid.ItemsSource is None and u"DB-01" in tool.ui.PreviewHint.Text
    tool.f5()
    tool.panel(2)                       # read before: shows at once
    assert tool.reads() == [("fill", 1)] and tool.ui.PreviewTitle.Text == u"Preview of DB-02"
    assert tool.ui.PreviewGrid.Visibility == SHOW


def test_refresh_with_no_panel_clicked(opened):
    tool = opened(Revit())
    tool.refresh()
    assert tool.reads() == [] and tool.ui.StatusText.Text.startswith(u"Click a panel")
    tool.ui.ticked.update((2, 3))
    tool.refresh()                      # the first ticked one
    assert tool.reads() == [("fill", 2)]


def test_refresh_waits_for_setup_and_has_nothing_to_do_on_results(opened):
    tool = opened(Revit(), picked=[1])
    tool.ui.SetupButton.Click.fire()
    tool.f5()
    tool.ui.SetupDone.Click.fire()
    tool.tab(window_ui.RESULTS_TAB)
    assert not tool.ui.RefreshButton.IsEnabled
    tool.f5()
    assert tool.reads() == []
    tool.tab(window_ui.SIZE_TAB)
    assert tool.ui.RefreshButton.IsEnabled


def test_keys_wait_while_reading(opened):
    tool = opened(Revit(), picked=[1])
    kept = []
    tool.revit.meanwhile = lambda: kept.extend([tool.f5(), tool.key("Space")])
    tool.refresh()
    assert kept == [True, True] and tool.reads() == [("fill", 1)]
    assert not tool.key("Space")


def test_a_panel_that_cannot_be_read_says_so(opened):
    revit = Revit()
    revit.fail = {1}
    tool = opened(revit, picked=[1])
    tool.refresh()
    assert tool.ui.PreviewHint.Text == u"DB-01 could not be read: no access"
    assert not tool.ui._busy
    tool.ui.FillButton.Click.fire()
    assert tool.ui.results == [(u"DB-01", u"Board", u"Not read: no access", "bad")]
    assert not tool.asked and not revit.writes


# ---------------------------------------------------------------- fill

def test_fill_reads_only_what_was_not_read(opened):
    tool = opened(Revit())
    tool.panel(1)
    tool.refresh()
    tool.reads()
    tool.tick(1, 2, 3)
    tool.answer = False                 # look, then say No: nothing is lost
    tool.ui.FillButton.Click.fire()
    assert tool.reads() == [("fill", 2), ("fill", 3)] and not tool.revit.writes
    tool.answer = True
    tool.ui.FillButton.Click.fire()
    assert tool.reads() == [] and tool.revit.writes == [[1, 2, 3]]
    assert tool.ui.PreviewHint.Text.startswith(u"DB-01 is filled. Press Refresh (F5)")
    tool.ui.FillButton.Click.fire()     # written on: read again
    assert tool.reads() == [("fill", 1), ("fill", 2), ("fill", 3)]


def test_a_card_makes_the_preview_old_and_fill_reads_with_the_new_cards(opened):
    tool = opened(Revit(), picked=[1])
    tool.refresh()
    tool.reads()
    tool.card(tool.ui.LoadsBox)
    assert tool.ui.PreviewCount.Text.startswith(u"Out of date")
    assert tool.statuses(tool.ui.PreviewGrid) == [u"Changes: name, loads, wiring"]
    tool.answer = False
    tool.ui.FillButton.Click.fire()
    assert tool.reads() == [("fill", 1)]
    assert tool.statuses(tool.ui.PreviewGrid) == [u"Changes: name, wiring"]
    assert tool.ui.PreviewCount.Text == u"1 of 1 circuits change"


# ---------------------------------------------------------------- sizing

def test_sizing_reads_the_ticked_panels_on_refresh(opened):
    tool = opened(Revit())
    tool.tick(1, 2)
    tool.tab(window_ui.SIZE_TAB)
    assert tool.statuses(tool.ui.SizeGrid) == [window_ui.NOT_READ] * 2
    assert tool.ui.SizeInfo.Text == u"Press Refresh (F5) to read the 2 ticked panels."
    tool.ui.SizeButton.Click.fire()
    assert tool.alerts == [u"Nothing to write yet. Press Refresh (F5) to read the 2 ticked panels."]
    tool.refresh()
    assert tool.reads() == [("size", 1), ("size", 2)]
    assert tool.statuses(tool.ui.SizeGrid) == [u"Changes"] * 2
    tool.tick(3)
    assert tool.ui.SizeInfo.Text == (u"2 panels, 2 to change, 0 locked. 1 ticked panel not read "
                                     u"yet: press Refresh (F5).")
    tool.refresh()                      # only the new one
    assert tool.reads() == [("size", 3)]
    tool.refresh()                      # all were read: all again
    assert tool.reads() == [("size", 1), ("size", 2), ("size", 3)]


def test_sizes_written_need_no_reading_again(opened):
    tool = opened(Revit())
    tool.tick(1, 2, 3)
    tool.tab(window_ui.SIZE_TAB)
    tool.refresh()
    row = tool.ui.SizeGrid.ItemsSource[0]
    tool.cell(tool.ui.size_table, row, "cable", feeder.cable_options()[5])
    assert tool.statuses(tool.ui.SizeGrid)[0] == u"Picked by hand"
    tool.reads()
    tool.refresh()                      # what was picked by hand stays
    assert tool.reads() == [("size", 2), ("size", 3)]
    assert tool.statuses(tool.ui.SizeGrid)[0] == u"Picked by hand"
    tool.ui.SizeButton.Click.fire()
    assert tool.revit.writes == [[1, 2, 3]] and tool.reads() == []
    assert tool.statuses(tool.ui.SizeGrid) == [u"Written"] * 3
    assert [r["lock"] for r in tool.ui.SizeGrid.ItemsSource] == [True, False, False]
    assert tool.ui.StatusText.Text == u"Feeder written on 3 panels."
    tool.ui.SizeButton.Click.fire()
    assert tool.alerts[-1].startswith(u"Nothing to write: every")


def test_a_cell_of_a_panel_not_read_is_put_back(opened):
    tool = opened(Revit(), picked=[1])
    tool.tab(window_ui.SIZE_TAB)
    tool.cell(tool.ui.size_table, tool.ui.SizeGrid.ItemsSource[0], "cable",
              feeder.cable_options()[5])
    assert tool.ui.SizeGrid.ItemsSource[0]["cable"] == u""
    tool.tab(window_ui.ISO_TAB)
    tool.cell(tool.ui.iso_table, tool.ui.IsoGrid.ItemsSource[0], "isolator", u"80A")
    assert tool.ui.IsoGrid.ItemsSource[0]["isolator"] == u"" and tool.reads() == []


# ---------------------------------------------------------------- RCD labels

def test_labels_read_on_refresh_and_typed_texts_stay(opened):
    tool = opened(Revit())
    tool.tick(1, 2)
    tool.tab(window_ui.ISO_TAB)
    assert tool.statuses(tool.ui.IsoGrid) == [window_ui.NOT_READ] * 2
    tool.refresh()
    assert tool.reads() == [("iso", 1), ("iso", 2)]
    tool.cell(tool.ui.iso_table, tool.ui.IsoGrid.ItemsSource[0], "isolator", u"80A")
    tool.refresh()
    assert tool.reads() == [("iso", 2)]
    assert tool.ui.IsoGrid.ItemsSource[0]["isolator"] == u"80A"
    tool.tick(3)
    tool.ui.IsoButton.Click.fire()
    assert u"1 ticked panel not read yet is left out" in tool.asked[-1]
    assert tool.revit.writes == [[1, 2]] and tool.reads() == []


def test_writing_makes_the_labels_read_before_old(opened):
    tool = opened(Revit(), picked=[1, 2])
    tool.tab(window_ui.ISO_TAB)
    tool.refresh()
    tool.tab(window_ui.SIZE_TAB)
    tool.refresh()
    tool.ui.SizeButton.Click.fire()     # a new main breaker
    tool.tab(window_ui.ISO_TAB)
    assert tool.statuses(tool.ui.IsoGrid) == [window_ui.NOT_READ] * 2


def test_setup_changes_show_on_the_open_tab(opened):
    tool = opened(Revit(), picked=[1, 2])
    tool.tab(window_ui.ISO_TAB)
    tool.refresh()
    tool.cell(tool.ui.iso_table, tool.ui.IsoGrid.ItemsSource[1], "rcd1", u"40A, 3ph, 30mA")
    tool.ui.SetupDone.Click.fire()      # nothing changed in Setup
    assert window_ui.NOT_READ not in tool.statuses(tool.ui.IsoGrid)
    tool.ui.type_table.Rows[1]["df"] = u"0.55"
    tool.ui.SetupDone.Click.fire()      # load types decide the RCD sections
    assert tool.statuses(tool.ui.IsoGrid) == [window_ui.NOT_READ, u"Edited"]


# ---------------------------------------------------------------- texts

def test_which_panels_refresh_reads():
    assert window_ui.to_read([1, 2, 3], {1: "x"}) == [2, 3]
    assert window_ui.to_read([1, 2], {1: "x", 2: "y", 3: "z"}) == [1, 2]
    assert window_ui.to_read([1, 2], {1: "x", 2: "y"}, kept={2}) == [1]
    assert window_ui.to_read([], {1: "x"}) == []


def test_not_read_texts():
    assert window_ui.unread_text(0, 4) == u"" and window_ui.left_out_text(0) == u""
    assert window_ui.unread_text(1, 1) == u"Press Refresh (F5) to read the ticked panel."
    assert window_ui.unread_text(2, 4) == u"2 ticked panels not read yet: press Refresh (F5)."
    assert window_ui.left_out_text(2).strip() == \
        u"2 ticked panels not read yet are left out. Press Refresh to read them first."
    assert window_ui.preview_hint(None).startswith(u"Click a panel")
    assert window_ui.info_text(u"", u"a", u"b") == u"a b"


def test_feeder_row_written():
    row = feeder.FeederRow(1, u"DB-1", 12.0)
    row.mark_written()
    assert row.same and not row.can and not row.locked and row.status == u"Written"
    row = feeder.FeederRow(1, u"DB-1", 12.0)
    row.choose(breaker=feeder.breaker_option(63))
    row.mark_written()
    assert row.locked and row.now_breaker == u"63AT/100AF"
