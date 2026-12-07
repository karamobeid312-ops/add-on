# -*- coding: utf-8 -*-
"""The CCTV Studio window (WPF) in the Electrical tab's shared look: a top
bar (Floor, Tower, Read again, Setup), the Count, IDF check and Riser tabs,
and a Setup pop-up. The Revit side comes in as callbacks from
cctv.command. Works with IronPython 2.7 and CPython 3."""
from __future__ import division

import os

import elecui as ui
from cctv import model as m
from cctv.riser import Texts, riser_layout

XAML_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "window.xaml")
ACCENT = "#5B6BD6"
NAMES = ("ModelText", "StatusDot", "StatusText", "CloseButton", "SetupButton", "ReloadButton",
         "FloorCombo", "TowerCombo", "Steps", "CountInfo", "SelectCountButton", "ExcelButton",
         "TotalsText", "CountGrid", "CheckInfo", "CheckAllButton", "CheckNoneButton",
         "SelectCheckButton", "WriteButton", "WriteInfo", "CheckGrid", "CheckTabText",
         "RiserInfo", "RackCombo", "SymbolCombo", "DrawButton", "IdfGrid", "SetupPanel",
         "SetupDone", "KeywordText", "PrefixText", "CodesText", "TowerGrid", "SecurityText",
         "OtherRacksCheck", "ServerText", "TelephoneText", "NoteText", "LinkText")
ALL_FLOORS = u"All floors"
ALL_TOWERS = u"All towers"
NO_TOWER = u"(no tower)"
SYMBOLS = ((False, u"One symbol per type, with quantity"), (True, u"One symbol per camera"))


def window_xaml():
    with open(XAML_FILE, "rb") as f:
        return f.read().decode("utf-8")


def idf_rows(cameras, idfs, order):
    """Rows of the Riser tab: every IDF the cameras name or the model has."""
    by_name = dict((i.name, i) for i in idfs)
    names = sorted(set(c.idf for c in cameras if c.idf) | set(by_name))
    rows = []
    for name in names:
        cams = [c for c in cameras if c.idf == name]
        idf = by_name.get(name)
        floors = []
        for c in sorted(cams, key=lambda c: -c.elevation):
            if c.floor not in floors:
                floors.append(c.floor)
        if idf is None:
            status, state = u"Not in the model: drawn on its cameras' floor", "warn"
        elif not cams:
            status, state = u"No cameras", "warn"
        else:
            status, state = u"OK", "ok"
        rows.append({"idf": name, "tower": (idf.tower if idf else u"") or
                     (cams[0].tower if cams else u""),
                     "floor": idf.floor if idf else u"",
                     "floors": u", ".join(m.floor_name(f) for f in floors),
                     "types": m.counts_text(m.totals(cams), order), "status": status,
                     "state": state})
    return rows


class CctvWindow(object):
    """revit callbacks: read(state) -> revit_cctv.Model, select(ids),
    write_marks(pairs) -> (written, refused), draw(riser) -> view name,
    export(cameras, codes) -> path or None, keep(values), model_text."""

    def __init__(self, revit, state):
        self.revit = revit
        self.state = state
        self.model = None
        self.rows = []
        self.checks = []
        self._quiet = False
        self.win = ui.load_window(window_xaml(), ACCENT)
        for name in NAMES:
            setattr(self, name, self.win.FindName(name))
        self.ModelText.Text = revit.get("model_text") or u""
        for _, text in SYMBOLS:
            self.SymbolCombo.Items.Add(text)
        self.SymbolCombo.SelectedIndex = 1 if state.get("per_camera") else 0
        self._wire()
        self._status(u"Reading the cameras...", "")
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
        MessageBox.Show(self.win, text, u"CCTV Studio")

    @staticmethod
    def _table(columns, items, editable=()):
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
                row[name] = String(u"%s" % (values.get(name, u"") if values.get(name) is not None
                                            else u""))
            row["write"] = write
            row["can"] = can
            table.Rows.Add(row)
        table.AcceptChanges()
        return table

    def _wire(self):
        self.CloseButton.Click += lambda s, e: self.win.Close()
        self.SetupButton.Click += lambda s, e: self._setup(True)
        self.SetupDone.Click += lambda s, e: self._setup(False)
        self.ReloadButton.Click += lambda s, e: self._read()
        self.FloorCombo.SelectionChanged += lambda s, e: self._filters_changed()
        self.TowerCombo.SelectionChanged += lambda s, e: self._filters_changed()
        self.SelectCountButton.Click += self.on_select_count
        self.CountGrid.MouseDoubleClick += self.on_select_count
        self.ExcelButton.Click += self.on_excel
        self.CheckAllButton.Click += lambda s, e: self._tick(True)
        self.CheckNoneButton.Click += lambda s, e: self._tick(False)
        self.SelectCheckButton.Click += self.on_select_check
        self.WriteButton.Click += self.on_write
        self.DrawButton.Click += self.on_draw

    def _first_load(self, sender, args):
        if getattr(self, "_loaded", False):
            return
        self._loaded = True
        self._read()

    def _read(self):
        import time
        start = time.time()
        self._status(u"Reading the cameras...", "")
        self.model = self.revit["read"](self.state)
        self._fill_combos()
        self.refresh()
        self.ModelText.Text = (self.revit.get("model_text") or u"") + \
            u"\nRead in %.1f s" % (time.time() - start)

    # ------------------------------------------------------------ combos

    def _fill_combos(self):
        self._quiet = True
        try:
            floors = []
            for name, _ in reversed(self.model.floors):
                if any(c.floor == name for c in self.model.cameras):
                    floors.append(name)
            keep = self.FloorCombo.SelectedItem
            self.FloorCombo.Items.Clear()
            for name in [ALL_FLOORS] + floors:
                self.FloorCombo.Items.Add(name)
            self.FloorCombo.SelectedIndex = ([ALL_FLOORS] + floors).index(keep) \
                if keep in floors else 0
            towers = sorted(set(c.tower for c in self.model.cameras if c.tower))
            names = [ALL_TOWERS] + towers + ([NO_TOWER] if any(
                not c.tower for c in self.model.cameras) and towers else [])
            keep = self.TowerCombo.SelectedItem
            self.TowerCombo.Items.Clear()
            for name in names:
                self.TowerCombo.Items.Add(name)
            self.TowerCombo.SelectedIndex = names.index(keep) if keep in names else 0
            levels = [name for name, _ in self.model.floors]
            self.RackCombo.Items.Clear()
            for name in levels:
                self.RackCombo.Items.Add(name)
            rack = self.state.get("rack_floor")
            if rack not in levels:
                used = [n for n, _ in self.model.floors
                        if any(c.floor == n for c in self.model.cameras)]
                rack = (used or levels or [None])[0]
            if rack in levels:
                self.RackCombo.SelectedIndex = levels.index(rack)
        finally:
            self._quiet = False

    def _filters_changed(self):
        if not self._quiet and self.model is not None:
            self.refresh()

    def _shown(self):
        floor = self.FloorCombo.SelectedItem
        tower = self.TowerCombo.SelectedItem
        out = []
        for c in self.model.cameras:
            if floor and floor != ALL_FLOORS and c.floor != floor:
                continue
            if tower and tower != ALL_TOWERS and (c.tower or NO_TOWER) != tower:
                continue
            out.append(c)
        return out

    # ------------------------------------------------------------ tabs

    def refresh(self):
        cams = self.model.cameras
        codes = self.state["codes"]
        if not cams:
            self._status(u"No cameras found: Security Devices with %s in the family or type "
                         u"name (Setup)." % u" or ".join(self.state["keywords"]), "warn")
        shown = self._shown()
        order = m.code_order(set(c.code for c in cams), codes)
        # 1: count
        self.rows = m.count_rows(shown)
        items = []
        for k, r in enumerate(self.rows):
            items.append(({"key": k, "floor": r.floor, "tower": r.tower, "idf": r.idf,
                           "types": m.counts_text(r.counts, order), "total": r.total},
                          False, False))
        self.CountGrid.ItemsSource = self._table(
            ("key", "floor", "tower", "idf", "types", "total"), items).DefaultView
        names = {}
        for c in cams:
            names.setdefault(c.code, c.type_name)
        self.TotalsText.Text = u"%d cameras:  %s" % (len(shown), m.counts_text(
            m.totals(shown), order))
        self.CountInfo.Text = u"Codes: " + u",  ".join(
            u"%s = %s" % (k, names[k]) for k in order) + (
            u".  A camera's IDF is its circuit's panel, else its Mark." if cams else u"")
        # 2: check
        self.checks = [k for k in m.checks(cams, self.model.idfs) if k.camera in shown]
        items = []
        for i, k in enumerate(self.checks):
            c = k.camera
            items.append(({"key": i, "floor": c.floor, "camera": u"%s (%s)" % (c.type_name, c.code),
                           "panel": c.panel, "mark": c.mark, "status": k.problem,
                           "state": "bad" if not c.idf else "warn",
                           "suggestion": k.suggestion}, bool(k.suggestion), True))
        self.CheckGrid.ItemsSource = self._table(
            ("key", "floor", "camera", "panel", "mark", "status", "state", "suggestion"),
            items).DefaultView
        self.CheckTabText.Text = u"IDF check (%d)" % len(self.checks) if self.checks else \
            u"IDF check"
        self.CheckInfo.Text = (
            u"Cameras with no IDF, or a Mark that is not their circuit's panel. 'Write to Mark' "
            u"is the circuit's panel, else the nearest IDF on the camera's floor: change it by "
            u"hand if needed. Only the Mark is written; no parameter is added. %d IDFs found in "
            u"the model." % len(self.model.idfs))
        self.WriteInfo.Text = u""
        # 3: riser
        items = [(r, False, False) for r in idf_rows(cams, self.model.idfs, order)]
        self.IdfGrid.ItemsSource = self._table(
            ("idf", "tower", "floor", "floors", "types", "status", "state"), items).DefaultView
        self.RiserInfo.Text = (
            u"The riser shows every floor and tower (the Floor and Tower filters do not apply). "
            u"Towers come from the scope boxes named in Setup. Draw riser updates the drafting "
            u"view 'CCTV Riser Diagram' in place.")
        if cams:
            no_idf = len([c for c in cams if not c.idf])
            self._status(u"%d cameras, %d IDFs.%s" % (
                len(cams), len(set(c.idf for c in cams if c.idf)),
                (u" %d cameras have no IDF: see IDF check." % no_idf) if no_idf else u""),
                "warn" if no_idf else "ok")

    def _ids_of(self, grid, ids_for):
        out = []
        for item in grid.SelectedItems:
            try:
                out += ids_for(int(u"%s" % item.Row["key"]))
            except Exception:
                pass
        return out

    def on_select_count(self, sender, args):
        ids = self._ids_of(self.CountGrid, lambda k: self.rows[k].ids)
        if not ids:
            ids = [i for r in self.rows for i in r.ids]
        n = self.revit["select"](ids)
        self._status(u"%d cameras selected in Revit." % n, "ok")

    def on_select_check(self, sender, args):
        ids = self._ids_of(self.CheckGrid, lambda k: [self.checks[k].camera.id])
        if not ids:
            ids = [k.camera.id for k in self.checks]
        n = self.revit["select"](ids)
        self._status(u"%d cameras selected in Revit." % n, "ok")

    def on_excel(self, sender, args):
        cams = self._shown()
        if not cams:
            self._alert(u"No cameras to export.")
            return
        path = self.revit["export"](cams, self.state["codes"])
        if path:
            self._status(u"Saved %s" % path, "ok")

    def _tick(self, on):
        view = self.CheckGrid.ItemsSource
        if view is None:
            return
        for row in view.Table.Rows:
            if row["can"]:
                row["write"] = on

    @staticmethod
    def _commit(grid):
        """Keep a cell still being typed in."""
        try:
            from System.Windows.Controls import DataGridEditingUnit
            grid.CommitEdit(DataGridEditingUnit.Row, True)
        except Exception:
            pass

    def on_write(self, sender, args):
        self._commit(self.CheckGrid)
        view = self.CheckGrid.ItemsSource
        pairs = []
        for row in view.Table.Rows:
            if not row["write"]:
                continue
            name = (u"%s" % row["suggestion"]).strip()
            if name:
                pairs.append((self.checks[int(u"%s" % row["key"])].camera.id, name))
        if not pairs:
            self._alert(u"Tick the cameras to write, with an IDF in 'Write to Mark'.")
            return
        written, refused = self.revit["write_marks"](pairs)
        self._read()
        self.WriteInfo.Text = u"%d Marks written%s." % (
            written, (u", %d refused (read only)" % refused) if refused else u"")

    def on_draw(self, sender, args):
        if not self.model.cameras:
            self._alert(u"No cameras to draw.")
            return
        per_camera = SYMBOLS[max(self.SymbolCombo.SelectedIndex, 0)][0]
        rack = self.RackCombo.SelectedItem
        rack = u"%s" % rack if rack is not None else u""
        self.state.update(per_camera=per_camera, rack_floor=rack)
        self.revit["keep"]({"per_camera": per_camera, "rack_floor": rack})
        self._status(u"Drawing the riser...", "")
        riser = riser_layout(self.model.floors, self.model.cameras, self.model.idfs, rack,
                             per_camera, self.state["texts"], self.state["codes"])
        if not riser.idfs:
            self._status(u"No camera has an IDF: nothing to draw (see IDF check).", "bad")
            return
        try:
            name = self.revit["draw"](riser)
        except Exception as error:
            self._status(u"Could not draw the riser: %s" % error, "bad")
            return
        self._status(u"Drew %d cameras on %d IDFs in '%s'.%s" % (
            riser.cameras, riser.idfs, name,
            (u" %d cameras with no IDF left out." % riser.skipped) if riser.skipped else u""),
            "warn" if riser.skipped else "ok")

    # ------------------------------------------------------------ setup

    def _setup(self, show):
        from System.Windows import Visibility
        if show:
            st = self.state
            t = st["texts"]
            self.KeywordText.Text = u", ".join(st["keywords"])
            self.PrefixText.Text = st["prefix"]
            self.CodesText.Text = m.codes_text(st["codes"]).replace(u"; ", u"\n")
            self.SecurityText.Text = t.security
            self.ServerText.Text = t.server
            self.TelephoneText.Text = t.telephone
            self.NoteText.Text = t.note
            self.LinkText.Text = t.link
            self.OtherRacksCheck.IsChecked = bool(t.other_racks)
            boxes = [name for name, _ in (self.model.boxes if self.model else [])]
            items = [({"box": b, "tower": st["towers"].get(b, m.guess_tower(b))}, False, False)
                     for b in boxes]
            self.TowerGrid.ItemsSource = self._table(("box", "tower"), items).DefaultView
            self.SetupPanel.Visibility = Visibility.Visible
            return
        self.SetupPanel.Visibility = Visibility.Collapsed
        st = self.state
        old = (list(st["keywords"]), st["prefix"])
        st["keywords"] = [k.strip() for k in (self.KeywordText.Text or u"").split(u",")
                          if k.strip()] or [u"CCTV", u"CAMERA"]
        st["prefix"] = (self.PrefixText.Text or u"").strip() or u"IDF"
        st["codes"] = m.parse_codes(self.CodesText.Text)
        texts = Texts(self.SecurityText.Text or u"", self.ServerText.Text or u"",
                      self.TelephoneText.Text or u"", self.NoteText.Text or u"",
                      self.LinkText.Text or u"", other_racks=bool(self.OtherRacksCheck.IsChecked))
        for name in ("security", "server", "telephone", "note", "link"):
            setattr(texts, name, (getattr(texts, name) or u"").replace(u"\r\n", u"\n"))
        st["texts"] = texts
        towers = {}
        self._commit(self.TowerGrid)
        view = self.TowerGrid.ItemsSource
        if view is not None:
            for row in view.Table.Rows:
                towers[u"%s" % row["box"]] = (u"%s" % row["tower"]).strip()
        st["towers"] = towers
        self.revit["keep_setup"](st)
        if old != (st["keywords"], st["prefix"]):
            self._read()
            return
        m.retower(self.model, st)
        self._fill_combos()
        self.refresh()
