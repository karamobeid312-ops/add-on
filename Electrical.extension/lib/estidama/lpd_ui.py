# -*- coding: utf-8 -*-
"""The LPD Studio window (WPF) in the Electrical tab's shared look: a top
bar (Arch link, Show, Search, Read again, Exclude rooms..., Setup...), the
tabs Rooms / Typical floors / Summary / Checks, a Setup pop-up, and the
separate Exclude rooms window. The Revit side comes in as callbacks from
estidama.lpd_command. Works with IronPython 2.7 and CPython 3."""
from __future__ import division

import os

import elecui as ui
from estidama import lpd

HERE = os.path.dirname(os.path.abspath(__file__))
ACCENT = "#3E9B4F"
NAMES = ("ModelText", "StatusDot", "StatusText", "CloseButton", "ExportButton", "SetupButton",
         "ExcludeButton", "ReloadButton", "LinkCombo", "ShowCombo", "SearchText", "Steps",
         "RoomsTabText", "RoomsInfo", "ShowRoomButton", "AutoTypeButton", "RoomsTotal",
         "RoomGrid", "AllOneButton", "ApplyFloorsButton", "FloorsTotal", "FloorGrid",
         "SummaryTabText", "KpiArea", "KpiLpd", "KpiAllowance", "KpiFail", "SummaryGrid",
         "ChecksTabText", "ShowCheckButton", "CheckGrid", "SetupPanel", "SetupDone", "SetupReset",
         "ProjectText", "BarWattsText", "UnlitCheck", "EmWordsText", "EmMarksText", "CodeGrid",
         "RuleGrid", "LimitGrid")
SHOW_ALL, SHOW_COUNTED, SHOW_ATTENTION, SHOW_OUT = (
    u"All rooms", u"Counted rooms", u"Need attention", u"Left out")


def _read(name):
    with open(os.path.join(HERE, name), "rb") as f:
        return f.read().decode("utf-8")


def table(columns, items, bools=()):
    """A DataTable of string columns (and Boolean ones) from dicts."""
    from System import Boolean, String
    from System.Data import DataTable
    t = DataTable("Rows")
    for name in columns:
        t.Columns.Add(name, String).DefaultValue = u""
    for name in bools:
        t.Columns.Add(name, Boolean).DefaultValue = False
    for values in items:
        row = t.NewRow()
        for name in columns:
            v = values.get(name)
            row[name] = String(u"%s" % (v if v is not None else u""))
        for name in bools:
            row[name] = bool(values.get(name))
        t.Rows.Add(row)
    t.AcceptChanges()
    return t


def rows_of(grid, *names):
    """[(value, ...)] of a grid's DataTable (new rows included, deleted
    ones skipped)."""
    out = []
    view = grid.ItemsSource
    if view is None:
        return out
    for row in view.Table.Rows:
        try:
            out.append(tuple(u"%s" % (row[n] if row[n] is not None else u"") for n in names))
        except Exception:
            continue
    return out


def commit(grid):
    try:
        from System.Windows.Controls import DataGridEditingUnit
        grid.CommitEdit(DataGridEditingUnit.Row, True)
    except Exception:
        pass


def _f(value, fmt=u"%.2f"):
    return fmt % value if value is not None else u""


def later(win, action):
    """Run `action` once the window is idle (not inside a grid edit)."""
    try:
        from System import Action
        from System.Windows.Threading import DispatcherPriority
        win.Dispatcher.BeginInvoke(DispatcherPriority.Background, Action(action))
    except Exception:
        action()


class LpdWindow(object):
    """revit callbacks: links -> [name], read_rooms(link) -> [lpd.Room],
    read_lights() -> [lpd.Light], show(keys) -> n, save_file(name) -> path,
    keep_link(name), keep_excluded(keys), keep_types({key: type}),
    keep_mults({level: n}), keep_setup(setup), model_text.
    state: setup, link, excluded, types, mults."""

    def __init__(self, revit, state):
        self.revit = revit
        self.state = state
        self.setup = state["setup"]
        self.rooms = []
        self.lights = []
        self.found = {}
        self.lonely = []
        self.rows = []
        self.shown = []
        self.check_keys = []
        self._quiet = False
        self._loaded = False
        self.win = ui.load_window(_read("lpd_window.xaml"), ACCENT)
        for name in NAMES:
            setattr(self, name, self.win.FindName(name))
        self.ModelText.Text = revit.get("model_text") or u""
        self._build()
        self._wire()
        self._status(u"Reading the rooms and fittings...", "")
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
        MessageBox.Show(self.win, text, u"LPD Studio")

    def _build(self):
        from System.Windows.Controls import (DataGridComboBoxColumn, DataGridLength,
                                             DataGridLengthUnitType)
        from System.Windows.Data import Binding, UpdateSourceTrigger
        self._quiet = True
        try:
            names = self.revit["links"]
            for name in names:
                self.LinkCombo.Items.Add(name)
            keep = self.state.get("link")
            if names:
                self.LinkCombo.SelectedIndex = names.index(keep) if keep in names else 0
            for text in (SHOW_ALL, SHOW_COUNTED, SHOW_ATTENTION, SHOW_OUT):
                self.ShowCombo.Items.Add(text)
            self.ShowCombo.SelectedIndex = 0
            self.BarWattsText.Text = u"%g" % self.setup.watts
        finally:
            self._quiet = False
        self.type_column = DataGridComboBoxColumn()
        self.type_column.Header = u"Space type (click to change)"
        binding = Binding("type")
        binding.UpdateSourceTrigger = UpdateSourceTrigger.PropertyChanged
        self.type_column.SelectedItemBinding = binding
        self.type_column.Width = DataGridLength(2.2, DataGridLengthUnitType.Star)
        self.RoomGrid.Columns.Insert(4, self.type_column)
        self._type_options()

    def _type_options(self):
        self.type_column.ItemsSource = ui.strings(self.setup.types() + [lpd.EXCLUDED])

    def _wire(self):
        self.CloseButton.Click += lambda s, e: self.win.Close()
        self.ExportButton.Click += self.on_export
        self.SetupButton.Click += lambda s, e: self._setup(True)
        self.SetupDone.Click += lambda s, e: self._setup(False)
        self.SetupReset.Click += self.on_reset
        self.ExcludeButton.Click += self.on_exclude
        self.ReloadButton.Click += lambda s, e: self._read(True)
        self.LinkCombo.SelectionChanged += lambda s, e: self._link_changed()
        self.ShowCombo.SelectionChanged += lambda s, e: self._fill_rooms()
        self.BarWattsText.LostFocus += lambda s, e: self._watts_changed()
        self.BarWattsText.KeyDown += self._watts_key
        self.SearchText.TextChanged += lambda s, e: self._fill_rooms()
        self.ShowRoomButton.Click += lambda s, e: self._show_rooms()
        self.RoomGrid.MouseDoubleClick += lambda s, e: self._show_rooms()
        self.AutoTypeButton.Click += lambda s, e: self._auto_type()
        self.AllOneButton.Click += lambda s, e: self._all_one()
        self.ApplyFloorsButton.Click += lambda s, e: self._apply_floors()
        self.ShowCheckButton.Click += lambda s, e: self._show_checks()
        self.CheckGrid.MouseDoubleClick += lambda s, e: self._show_checks()

    def _watts_key(self, sender, args):
        try:
            from System.Windows.Input import Key
            if args.Key == Key.Enter:
                self._watts_changed()
        except Exception:
            pass

    def _watts_changed(self):
        try:
            watts = float((self.BarWattsText.Text or u"").replace(u",", u".").strip())
        except ValueError:
            watts = -1
        if watts < 0:
            self.BarWattsText.Text = u"%g" % self.setup.watts
            return
        if abs(watts - self.setup.watts) < 1e-9:
            return
        self.setup.watts = watts
        self.revit["keep_setup"](self.setup)
        self.refresh()
        self._status(u"Every normal fitting now counts %g W." % watts, "ok")

    def _first_load(self, sender, args):
        if self._loaded:
            return
        self._loaded = True
        self._read(True)

    # ------------------------------------------------------------ reading

    def _link(self):
        item = self.LinkCombo.SelectedItem
        return u"%s" % item if item is not None else None

    def _read(self, lights_too):
        import time
        start = time.time()
        link = self._link()
        if lights_too:
            self._status(u"Reading the light fittings...", "")
            self.lights = self.revit["read_lights"]()
        self.rooms = []
        if link:
            self._status(u"Reading the rooms of %s..." % link, "")
            self.rooms = self.revit["read_rooms"](link)
        self._status(u"Finding the room of each fitting...", "")
        self.found, self.lonely = lpd.assign(self.lights, self.rooms)
        self.ModelText.Text = (self.revit.get("model_text") or u"") + \
            u"\nRead in %.1f s" % (time.time() - start)
        self.refresh()

    def _link_changed(self):
        if self._quiet or not self._loaded:
            return
        self.revit["keep_link"](self._link() or u"")
        self._read(False)

    # ------------------------------------------------------------ tabs

    def refresh(self):
        self.rows = lpd.rows(self.rooms, self.found, self.setup, self.state["types"],
                             self.state["excluded"], self.state["mults"])
        self._fill_rooms()
        self._fill_floors()
        self._fill_summary()
        self._fill_checks()
        if not self._link():
            self._status(u"No loaded Revit link with rooms found.", "bad")
            return
        counted = [r for r in self.rows if r.counted]
        bad = [r for r in self.rows if r.state == lpd.BAD]
        self._status(u"%d rooms, %d counted, %d fittings in rooms, %d in no room, %d rooms "
                     u"need a space type." % (len(self.rows), len(counted),
                                              sum(len(v) for v in self.found.values()),
                                              len(self.lonely), len(bad)),
                     "warn" if bad or self.lonely else "ok")

    def _visible(self, r):
        show = u"%s" % (self.ShowCombo.SelectedItem or SHOW_ALL)
        if show == SHOW_COUNTED and not r.counted:
            return False
        if show == SHOW_ATTENTION and r.state not in (lpd.BAD, lpd.WARN):
            return False
        if show == SHOW_OUT and r.counted:
            return False
        text = (self.SearchText.Text or u"").strip().lower()
        if text and text not in (u"%s %s %s" % (r.room.number, r.room.name, r.room.level)).lower():
            return False
        return True

    def _fill_rooms(self):
        if not self._loaded and not self.rows:
            return
        commit(self.RoomGrid)
        self.shown = [r for r in self.rows if self._visible(r)]
        items = []
        for k, r in enumerate(self.shown):
            items.append({
                "key": k, "level": r.room.level, "number": r.room.number, "name": r.room.name,
                "type": r.space_type, "area": _f(r.room.area), "mult": r.multiplier,
                "fittings": u", ".join(u"%s x%d" % (c, n) for c, n, _ in r.fittings),
                "emergency": r.emergency or u"", "watts": _f(r.watts, u"%g"),
                "lpd": _f(r.lpd), "limit": _f(r.limit, u"%g"),
                "status": r.status + (u" (by hand)" if r.room.key in self.state["types"] and
                                      r.counted else u""), "state": r.state})
        t = table(("key", "level", "number", "name", "type", "area", "mult", "fittings",
                   "emergency", "watts", "lpd", "limit", "status", "state"), items)
        self.RoomGrid.ItemsSource = t.DefaultView
        t.ColumnChanged += self._type_changed
        counted = [r for r in self.rows if r.counted]
        self.RoomsTabText.Text = u"Rooms (%d)" % len(self.rows) if self.rows else u"Rooms"
        self.RoomsInfo.Text = (
            u"Each room of the arch link with its space type (from its name by the Setup rules; "
            u"click the type to pick another, saved per project), the normal fittings counted in "
            u"it (%g W each; emergency / exit ones left out) and its W/m2. 'x' is the level's "
            u"typical-floor multiplier." % self.setup.watts)
        self.RoomsTotal.Text = u"%d shown, %d counted: %.1f m2, %d fittings, %.0f W" % (
            len(self.shown), len(counted), sum(r.area_total for r in counted),
            sum(r.count_total for r in counted), sum(r.watts_total for r in counted))

    def _type_changed(self, sender, args):
        if args.Column.ColumnName != "type" or self._quiet:
            return
        try:
            r = self.shown[int(u"%s" % args.Row["key"])]
        except Exception:
            return
        value = u"%s" % args.ProposedValue
        if not value or value == r.space_type:
            return
        if value == r.auto_type:
            self.state["types"].pop(r.room.key, None)
        else:
            self.state["types"][r.room.key] = value
        self.revit["keep_types"](self.state["types"])
        later(self.win, self.refresh)

    def _auto_type(self):
        changed = False
        for item in self.RoomGrid.SelectedItems:
            try:
                r = self.shown[int(u"%s" % item.Row["key"])]
            except Exception:
                continue
            if self.state["types"].pop(r.room.key, None) is not None:
                changed = True
        if changed:
            self.revit["keep_types"](self.state["types"])
            self.refresh()

    def _show_rooms(self):
        keys = []
        for item in self.RoomGrid.SelectedItems:
            try:
                r = self.shown[int(u"%s" % item.Row["key"])]
            except Exception:
                continue
            keys += [l.key for l in self.found.get(r.room.key, [])]
        if not keys:
            self._status(u"Pick rooms with fittings first.", "warn")
            return
        self._status(u"%d fittings selected in Revit." % self.revit["show"](keys), "ok")

    # floors

    def _levels(self):
        seen = {}
        for r in self.rows:
            seen.setdefault(r.room.level, r.room.elevation)
        return sorted(seen, key=lambda name: seen[name])

    def _fill_floors(self):
        items = []
        for level in self._levels():
            mine = [r for r in self.rows if r.room.level == level and r.counted]
            items.append({"level": level, "rooms": len(mine),
                          "area": _f(sum(r.room.area for r in mine), u"%.1f"),
                          "fittings": sum(r.count for r in mine),
                          "mult": self.state["mults"].get(level, 1)})
        self.FloorGrid.ItemsSource = table(("level", "rooms", "area", "fittings", "mult"),
                                           items).DefaultView
        typical = [(l, n) for l, n in sorted(self.state["mults"].items()) if n != 1]
        self.FloorsTotal.Text = (u"Typical / left out: " + u", ".join(
            u"%s x%d" % p for p in typical)) if typical else u"All floors modelled (all x1)"

    def _apply_floors(self):
        commit(self.FloorGrid)
        mults = {}
        for level, mult in rows_of(self.FloorGrid, "level", "mult"):
            try:
                n = int(round(float(mult.replace(u",", u"."))))
            except ValueError:
                n = 1
            if max(n, 0) != 1:
                mults[level] = max(n, 0)
        self.state["mults"] = mults
        self.revit["keep_mults"](mults)
        self.refresh()
        self._status(u"Typical floors applied.", "ok")

    def _all_one(self):
        self.state["mults"] = {}
        self.revit["keep_mults"]({})
        self.refresh()

    # summary / checks

    def _fill_summary(self):
        totals, whole = lpd.summary(self.rows, self.setup)
        items = []
        for t in totals:
            n = len([r for r in self.rows if r.counted and r.space_type == t.space_type])
            items.append({"type": t.space_type, "rooms": n, "area": _f(t.area, u"%.1f"),
                          "watts": _f(t.watts, u"%.0f"), "limit": _f(t.limit, u"%g"),
                          "lpd": _f(t.lpd), "status": u"PASS" if t.passes else u"FAIL",
                          "state": lpd.OK if t.passes else lpd.BAD})
        if totals:
            items.append({"type": whole.space_type, "rooms": len([r for r in self.rows
                                                                  if r.counted]),
                          "area": _f(whole.area, u"%.1f"), "watts": _f(whole.watts, u"%.0f"),
                          "limit": _f(whole.limit), "lpd": _f(whole.lpd),
                          "status": u"PASS" if whole.passes else u"FAIL",
                          "state": lpd.OK if whole.passes else lpd.BAD})
        self.SummaryGrid.ItemsSource = table(("type", "rooms", "area", "watts", "limit", "lpd",
                                              "status", "state"), items).DefaultView
        failing = len([t for t in totals if not t.passes])
        self.KpiArea.Text = u"%.0f" % whole.area
        self.KpiLpd.Text = u"%.2f" % whole.lpd
        self.KpiAllowance.Text = u"%.2f" % whole.limit
        self.KpiFail.Text = u"%d" % failing
        self.KpiLpd.Foreground = ui.state_brushes(self.win, lpd.OK if whole.passes
                                                  else lpd.BAD)[0]
        self.KpiFail.Foreground = ui.state_brushes(self.win, lpd.BAD if failing else lpd.OK)[0]
        self.SummaryTabText.Text = u"Summary (%d failing)" % failing if failing else u"Summary"

    def _storey_names(self):
        names = {}
        for r in sorted(self.rooms, key=lambda r: r.level):
            names.setdefault(round(r.elevation, 2), r.level)
        return names

    def _fill_checks(self):
        items, self.check_keys = [], []
        for r in self.rows:
            if r.state == lpd.BAD or r.state == lpd.WARN:
                self.check_keys.append([l.key for l in self.found.get(r.room.key, [])])
                items.append({"key": len(items), "what": r.room.label, "level": r.room.level,
                              "status": r.status if r.state == lpd.BAD else
                              u"%.2f W/m2 above the %g W/m2 of %s" % (r.lpd, r.limit,
                                                                      r.space_type),
                              "state": r.state})
        names = self._storey_names()
        elevations = sorted(names)
        groups = {}
        for light in self.lonely:
            storey = lpd.storey_of(light.z, elevations)
            groups.setdefault(names.get(storey, u"(below every level)"), []).append(light)
        for level in sorted(groups):
            lights = groups[level]
            codes = {}
            for l in lights:
                codes[l.code] = codes.get(l.code, 0) + 1
            self.check_keys.append([l.key for l in lights])
            items.append({"key": len(items), "what": u"%d fittings in no room" % len(lights),
                          "level": level, "status": u"Not counted: " + u", ".join(
                              u"%s x%d" % p for p in sorted(codes.items())), "state": lpd.WARN})
        self.CheckGrid.ItemsSource = table(("key", "what", "level", "status", "state"),
                                           items).DefaultView
        self.ChecksTabText.Text = u"Checks (%d)" % len(items) if items else u"Checks"

    def _show_checks(self):
        keys = []
        for item in self.CheckGrid.SelectedItems:
            try:
                keys += self.check_keys[int(u"%s" % item.Row["key"])]
            except Exception:
                continue
        if not keys:
            self._status(u"Pick rows with fittings first.", "warn")
            return
        self._status(u"%d fittings selected in Revit." % self.revit["show"](keys), "ok")

    # ------------------------------------------------------------ exclude

    def on_exclude(self, sender, args):
        if not self.rows:
            self._alert(u"No rooms read yet.")
            return
        result = ExcludeWindow(self.rows, self.state["excluded"], self.win).show()
        if result is None:
            return
        self.state["excluded"] = result
        self.revit["keep_excluded"](result)
        self.refresh()
        self._status(u"%d rooms ticked out." % len(result), "ok")

    # ------------------------------------------------------------ export

    def on_export(self, sender, args):
        counted = [r for r in self.rows if r.counted]
        if not counted:
            self._alert(u"No room is counted yet.")
            return
        path = self.revit["save_file"](u"Interior LPD.xlsx")
        if not path:
            return
        from estidama import lpd_xlsx
        try:
            lpd_xlsx.save(self.rows, self.setup, path, self.state["mults"], self._link() or u"")
        except Exception as error:
            self._status(u"Not saved: %s" % error, "bad")
            return
        self._status(u"Saved %s" % path, "ok")
        try:
            os.startfile(path)
        except Exception:
            pass

    # ------------------------------------------------------------ setup

    def _setup(self, show):
        from System.Windows import Visibility
        if show:
            self._fill_setup(self.setup)
            self.SetupPanel.Visibility = Visibility.Visible
            return
        for grid in (self.CodeGrid, self.RuleGrid, self.LimitGrid):
            commit(grid)
        self.SetupPanel.Visibility = Visibility.Collapsed
        self.setup = self._read_setup()
        self.revit["keep_setup"](self.setup)
        self._type_options()
        self.refresh()

    def _fill_setup(self, setup):
        self.ProjectText.Text = setup.project or u""
        self.UnlitCheck.IsChecked = bool(setup.skip_unlit)
        self.EmWordsText.Text = u", ".join(setup.emergency_words)
        self.EmMarksText.Text = u", ".join(setup.emergency_marks)
        self.CodeGrid.ItemsSource = table(("code", "watts"), [
            {"code": c, "watts": u"%g" % w} for c, w in sorted(setup.code_watts.items())]
        ).DefaultView
        self.RuleGrid.ItemsSource = table(("type", "words"), [
            {"type": t, "words": u", ".join(w)} for t, w in setup.rules]).DefaultView
        self.LimitGrid.ItemsSource = table(("type", "limit"), [
            {"type": t, "limit": u"%g" % v} for t, v in setup.limits]).DefaultView

    def _read_setup(self):
        def num(text, default):
            try:
                return float((text or u"").replace(u",", u".").strip())
            except ValueError:
                return default

        def words(text):
            return tuple(w.strip() for w in (text or u"").split(u",") if w.strip())

        rules = [(t.strip(), words(w)) for t, w in rows_of(self.RuleGrid, "type", "words")
                 if t.strip()]
        limits = [(t.strip(), num(v, 0)) for t, v in rows_of(self.LimitGrid, "type", "limit")
                  if t.strip() and num(v, 0) > 0]
        codes = dict((c.strip(), num(w, -1)) for c, w in rows_of(self.CodeGrid, "code", "watts")
                     if c.strip() and num(w, -1) >= 0)
        return lpd.Setup(watts=self.setup.watts,
                         code_watts=codes, rules=rules or lpd.RULES, limits=limits or lpd.LIMITS,
                         emergency_words=words(self.EmWordsText.Text),
                         emergency_marks=words(self.EmMarksText.Text),
                         skip_unlit=bool(self.UnlitCheck.IsChecked),
                         project=(self.ProjectText.Text or u"").strip())

    def on_reset(self, sender, args):
        self._fill_setup(lpd.Setup(watts=self.setup.watts,
                                   project=(self.ProjectText.Text or u"").strip()))


class ExcludeWindow(object):
    """Tick the rooms to leave out. show() -> set of room keys, or None
    when cancelled."""

    def __init__(self, room_rows, excluded, owner=None):
        self.rows = sorted(room_rows, key=lambda r: (r.room.elevation, lpd.natural(r.room.number)))
        self.ticked = set(excluded)
        self.result = None
        self.win = ui.load_window(_read("exclude_window.xaml"), ACCENT)
        if owner is not None:
            try:
                self.win.Owner = owner
            except Exception:
                pass
        for name in ("CancelButton", "SaveButton", "CountText", "UntickButton", "TickButton",
                     "LevelCombo", "SearchText", "RoomGrid"):
            setattr(self, name, self.win.FindName(name))
        levels = []
        for r in self.rows:
            if r.room.level not in levels:
                levels.append(r.room.level)
        self.LevelCombo.Items.Add(u"All levels")
        for level in levels:
            self.LevelCombo.Items.Add(level)
        self.LevelCombo.SelectedIndex = 0
        self.CancelButton.Click += lambda s, e: self.win.Close()
        self.SaveButton.Click += self.on_save
        self.TickButton.Click += lambda s, e: self._tick(True)
        self.UntickButton.Click += lambda s, e: self._tick(False)
        self.LevelCombo.SelectionChanged += lambda s, e: self._fill()
        self.SearchText.TextChanged += lambda s, e: self._fill()
        self._fill()

    def show(self):
        self.win.ShowDialog()
        return self.result

    def _keep(self):
        commit(self.RoomGrid)
        view = self.RoomGrid.ItemsSource
        if view is None:
            return
        for row in view.Table.Rows:
            key = u"%s" % row["key"]
            if row["write"]:
                self.ticked.add(key)
            else:
                self.ticked.discard(key)

    def _fill(self):
        if self.RoomGrid.ItemsSource is not None:
            self._keep()
        level = u"%s" % (self.LevelCombo.SelectedItem or u"All levels")
        text = (self.SearchText.Text or u"").strip().lower()
        items = []
        for r in self.rows:
            if level != u"All levels" and r.room.level != level:
                continue
            if text and text not in (u"%s %s" % (r.room.number, r.room.name)).lower():
                continue
            items.append({"key": r.room.key, "level": r.room.level, "number": r.room.number,
                          "name": r.room.name, "area": _f(r.room.area), "count": r.count,
                          "type": r.auto_type, "write": r.room.key in self.ticked})
        t = table(("key", "level", "number", "name", "area", "count", "type"), items, ("write",))
        self.RoomGrid.ItemsSource = t.DefaultView
        t.ColumnChanged += lambda s, e: self._count()
        self._count()

    def _count(self):
        view = self.RoomGrid.ItemsSource
        shown = set(u"%s" % row["key"] for row in view.Table.Rows) if view is not None else set()
        ticked_shown = len([row for row in view.Table.Rows if row["write"]]) \
            if view is not None else 0
        others = len([k for k in self.ticked if k not in shown])
        self.CountText.Text = u"%d rooms ticked out" % (ticked_shown + others)

    def _tick(self, on):
        view = self.RoomGrid.ItemsSource
        if view is None:
            return
        for row in view.Table.Rows:
            row["write"] = on
        self._count()

    def on_save(self, sender, args):
        self._keep()
        self.result = set(self.ticked)
        self.win.Close()
