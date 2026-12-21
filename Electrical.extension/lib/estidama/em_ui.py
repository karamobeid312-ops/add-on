# -*- coding: utf-8 -*-
"""The EM Schedule window (WPF) in the Electrical tab's shared look: a top
bar (Rooms from, Show, Search, Read again, Setup...), the Meters and Checks
tabs and a Setup pop-up. The Revit side comes in as callbacks from
estidama.em_command. Works with IronPython 2.7 and CPython 3."""
from __future__ import division

import os

import elecui as ui
from estidama import em
from estidama.lpd_ui import ACCENT, _read, commit, rows_of, table

NAMES = ("ModelText", "StatusDot", "StatusText", "CloseButton", "ExportButton", "SetupButton",
         "ReloadButton", "LinkCombo", "ShowCombo", "SearchText", "Steps", "MetersTabText",
         "KpiPercent", "KpiMetered", "KpiNon", "KpiMeters", "MetersInfo", "ShowRowButton",
         "MetersTotal", "MeterGrid", "ChecksTabText", "CheckGrid", "SetupPanel", "SetupDone",
         "SetupReset", "ProjectText", "HoursText", "DaysText", "WeeksText", "LimitText",
         "TargetText", "LeaveText", "UseGrid", "CtGrid")
NO_LINK = u"(no link: this model's rooms)"
SHOW_ALL, SHOW_MET, SHOW_NON, SHOW_ADDED = (u"All rows", u"Metered", u"Non-metered",
                                            u"Added to reach target")


def _f(value, fmt=u"%.2f"):
    return fmt % value if value is not None else u""


def _thousands(value):
    return u"{:,.0f}".format(value)


class EmWindow(object):
    """revit callbacks: links -> [name], read(link or None) -> ([em.Board],
    [em.Circuit]), show(keys) -> n, save_file(name) -> path, keep_link(name),
    keep_setup(setup), model_text. state: setup, link."""

    def __init__(self, revit, state):
        self.revit = revit
        self.state = state
        self.setup = state["setup"]
        self.boards = []
        self.circuits = []
        self.schedule = None
        self.shown = []
        self._quiet = False
        self._loaded = False
        self.win = ui.load_window(_read("em_window.xaml"), ACCENT)
        for name in NAMES:
            setattr(self, name, self.win.FindName(name))
        self.ModelText.Text = revit.get("model_text") or u""
        self._build()
        self._wire()
        self._status(u"Reading the boards and circuits...", "")
        self.win.ContentRendered += self._first_load

    def show(self):
        self.win.ShowDialog()

    def _status(self, text, state):
        self.StatusText.Text = text
        fg, _ = ui.state_brushes(self.win, state)
        self.StatusDot.Fill = fg
        ui.pump(self.win)

    def _alert(self, text):
        from System.Windows import MessageBox
        MessageBox.Show(self.win, text, u"EM Schedule")

    def _build(self):
        self._quiet = True
        try:
            names = self.revit["links"]
            for name in names + [NO_LINK]:
                self.LinkCombo.Items.Add(name)
            keep = self.state.get("link")
            options = names + [NO_LINK]
            self.LinkCombo.SelectedIndex = options.index(keep) if keep in options else 0
            for text in (SHOW_ALL, SHOW_MET, SHOW_NON, SHOW_ADDED):
                self.ShowCombo.Items.Add(text)
            self.ShowCombo.SelectedIndex = 0
        finally:
            self._quiet = False

    def _wire(self):
        self.CloseButton.Click += lambda s, e: self.win.Close()
        self.ExportButton.Click += self.on_export
        self.SetupButton.Click += lambda s, e: self._setup(True)
        self.SetupDone.Click += lambda s, e: self._setup(False)
        self.SetupReset.Click += lambda s, e: self._fill_setup(em.Setup(
            types=self.setup.types, project=(self.ProjectText.Text or u"").strip()))
        self.ReloadButton.Click += lambda s, e: self._read()
        self.LinkCombo.SelectionChanged += lambda s, e: self._link_changed()
        self.ShowCombo.SelectionChanged += lambda s, e: self._fill_meters()
        self.SearchText.TextChanged += lambda s, e: self._fill_meters()
        self.ShowRowButton.Click += lambda s, e: self._show_rows()
        self.MeterGrid.MouseDoubleClick += lambda s, e: self._show_rows()

    def _first_load(self, sender, args):
        if self._loaded:
            return
        self._loaded = True
        self._read()

    def _link(self):
        item = self.LinkCombo.SelectedItem
        name = u"%s" % item if item is not None else NO_LINK
        return None if name == NO_LINK else name

    def _link_changed(self):
        if self._quiet or not self._loaded:
            return
        item = self.LinkCombo.SelectedItem
        self.revit["keep_link"](u"%s" % item if item is not None else u"")
        self._read()

    def _read(self):
        import time
        start = time.time()
        self._status(u"Reading the boards and circuits...", "")
        try:
            self.boards, self.circuits = self.revit["read"](self._link())
        except Exception as error:
            self._status(u"Could not read the model: %s" % error, "bad")
            return
        self.ModelText.Text = (self.revit.get("model_text") or u"") + \
            u"\nRead in %.1f s" % (time.time() - start)
        self.refresh()

    def refresh(self):
        self.schedule = em.build(self.boards, self.circuits, self.setup)
        self._fill_meters()
        self._fill_checks()
        s = self.schedule
        if not s.points:
            self._status(u"No circuited boards found in this model.", "bad")
            return
        passes = s.percent >= self.setup.target - 1e-9
        added = len([p for p in s.points if p.added])
        self._status(u"%.2f%% metered (%d EM codes)%s." % (
            s.percent * 100, len(s.metered_rows),
            (u", %d loads added to reach %g%%" % (added, self.setup.target * 100))
            if added else u""), "ok" if passes else "bad")

    def _rows(self):
        s = self.schedule
        return [(r, True) for r in s.metered_rows] + [(r, False) for r in s.non_rows]

    def _visible(self, r, metered):
        show = u"%s" % (self.ShowCombo.SelectedItem or SHOW_ALL)
        if show == SHOW_MET and not metered:
            return False
        if show == SHOW_NON and metered:
            return False
        if show == SHOW_ADDED and not r.point.added:
            return False
        text = (self.SearchText.Text or u"").strip().lower()
        if text and text not in (u"%s %s %s %s" % (r.code, r.point.parent, r.point.name,
                                                   r.end_use)).lower():
            return False
        return True

    def _fill_meters(self):
        if self.schedule is None:
            return
        s, setup = self.schedule, self.setup
        self.shown = [(r, m) for r, m in self._rows() if self._visible(r, m)]
        items = []
        for k, (r, metered) in enumerate(self.shown):
            p = r.point
            trip = em.amps(p.breaker)
            ct = em.ct_size(trip)
            first = metered and r.first
            items.append({
                "key": k, "code": r.code, "parent": p.parent, "use": r.end_use, "name": p.name,
                "status": r.method, "state": ("warn" if p.added else "ok") if metered else "",
                "kw": _f(r.kw), "kwh": _thousands(r.kw * setup.hours_year),
                "breaker": (u"%gA" % trip if trip else u"TBC") if first else u"",
                "ct": (u"%d/5A" % ct if ct else u"TBC") if first else u"",
                "model": setup.model(ct) if first else u"",
                "location": p.location if metered else u""})
        self.MeterGrid.ItemsSource = table(("key", "code", "parent", "use", "name", "status",
                                            "state", "kw", "kwh", "breaker", "ct", "model",
                                            "location"), items).DefaultView
        passes = s.percent >= setup.target - 1e-9
        self.KpiPercent.Text = u"%.2f%%" % (s.percent * 100)
        self.KpiPercent.Foreground = ui.state_brushes(self.win, "ok" if passes else "bad")[0]
        self.KpiMetered.Text = _thousands(s.metered_kwh)
        self.KpiNon.Text = _thousands(s.non_kwh)
        cts = len([r for r in s.metered_rows if r.first])
        self.KpiMeters.Text = u"%d / %d" % (len(s.metered_rows), cts)
        self.MetersTabText.Text = u"Meters (%d)" % len(s.metered_rows + s.non_rows)
        self.MetersInfo.Text = (
            u"Every final board, and every load fed straight from a main / sub-main board, from "
            u"the main boards down. Metered from %g kW (whole board); boards with more than one "
            u"load type are split per type (MULTIMETERED, one code each). Before adding loads: "
            u"%.2f%%; target %g%%. kWh/yr = kW x %g h." % (
                setup.limit_kw, s.percent_before * 100, setup.target * 100, setup.hours_year))
        self.MetersTotal.Text = u"%d rows shown. Metered %.2f kW, non-metered %.2f kW." % (
            len(self.shown), sum(r.kw for r in s.metered_rows), sum(r.kw for r in s.non_rows))

    def _fill_checks(self):
        items = [{"what": what, "status": issue, "state": state}
                 for what, issue, state in self.schedule.checks]
        self.CheckGrid.ItemsSource = table(("what", "status", "state"), items).DefaultView
        self.ChecksTabText.Text = u"Checks (%d)" % len(items) if items else u"Checks"

    def _show_rows(self):
        keys = []
        for item in self.MeterGrid.SelectedItems:
            try:
                r, _ = self.shown[int(u"%s" % item.Row["key"])]
            except Exception:
                continue
            keys.append(r.point.board_key if r.point.board_key is not None
                        else r.point.circuit_key)
        n = self.revit["show"](keys) if keys else 0
        self._status(u"%d elements selected in Revit." % n if n else
                     u"Pick rows first.", "ok" if n else "warn")

    def on_export(self, sender, args):
        if self.schedule is None or not self.schedule.points:
            self._alert(u"Nothing to export.")
            return
        path = self.revit["save_file"](u"Energy Metering Schedule.xlsx")
        if not path:
            return
        from estidama import em_xlsx
        try:
            em_xlsx.save(self.schedule, self.setup, path)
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
        for grid in (self.UseGrid, self.CtGrid):
            commit(grid)
        self.SetupPanel.Visibility = Visibility.Collapsed
        self.setup = self._read_setup()
        self.revit["keep_setup"](self.setup)
        self.refresh()

    def _fill_setup(self, setup):
        self.ProjectText.Text = setup.project or u""
        self.HoursText.Text = u"%g" % setup.hours
        self.DaysText.Text = u"%g" % setup.days
        self.WeeksText.Text = u"%g" % setup.weeks
        self.LimitText.Text = u"%g" % setup.limit_kw
        self.TargetText.Text = u"%g" % (setup.target * 100)
        self.LeaveText.Text = u", ".join(setup.leave_out)
        self.UseGrid.ItemsSource = table(("use", "words"), [
            {"use": u, "words": u", ".join(w)} for u, w in setup.end_uses]).DefaultView
        self.CtGrid.ItemsSource = table(("amps", "model"), [
            {"amps": a, "model": m} for a, m in sorted(setup.ct_models.items())]).DefaultView

    def _read_setup(self):
        def num(text, default):
            try:
                value = float((text or u"").replace(u",", u".").strip())
                return value if value >= 0 else default
            except ValueError:
                return default

        def words(text):
            return tuple(w.strip() for w in (text or u"").split(u",") if w.strip())

        s = self.setup
        uses = [(u.strip().upper(), words(w)) for u, w in rows_of(self.UseGrid, "use", "words")
                if u.strip()]
        cts = [(int(num(a, 0)), m.strip()) for a, m in rows_of(self.CtGrid, "amps", "model")
               if num(a, 0) > 0 and m.strip()]
        return em.Setup(hours=num(self.HoursText.Text, s.hours), days=num(self.DaysText.Text,
                                                                         s.days),
                        weeks=num(self.WeeksText.Text, s.weeks),
                        limit_kw=num(self.LimitText.Text, s.limit_kw),
                        target=min(num(self.TargetText.Text, s.target * 100), 100.0) / 100.0,
                        end_uses=uses or em.END_USES, leave_out=words(self.LeaveText.Text),
                        ct_models=cts or em.CT_MODELS, types=s.types,
                        project=(self.ProjectText.Text or u"").strip())
