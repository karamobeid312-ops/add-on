# -*- coding: utf-8 -*-
"""The LOD Studio window (WPF), in PanelPro's "Nameplate" look
(panelpro/theme.xaml and its Barlow fonts): every LOD tool in one window,
one tab per step.

Works with pyRevit's IronPython 2.7 and CPython 3 engines: the XAML is
loaded with XamlReader, events are wired here and the grids show a
System.Data.DataTable. The rows come from lod.studio; the Revit side comes in
as callbacks from lod.command.
"""
from __future__ import division

import os

import elecui as ui
from lod import export, keyplan, placeviews, studio
from lod.compare import compare

XAML_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "window.xaml")
PANELPRO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "panelpro")
THEME_FILE = os.path.join(PANELPRO_DIR, "theme.xaml")
FONTS_DIR = os.path.join(PANELPRO_DIR, "fonts")
MARKER = "<!--PANELPRO-THEME-->"
FONTS = "__FONTS__"
FONT_COPY = "PanelPro-fonts-1"      # the same %TEMP% copy PanelPro makes
TITLE = "LOD Studio"
NAMES = ("ModelText", "ProjectField", "ProjectText", "StatusDot", "StatusText", "CloseButton", "SetupButton", "SearchText",
         "ReloadButton", "BrowseButton", "FileText", "Steps",
         "CreateTabText", "CreateButton", "CreateKeyplans", "CreateViews", "TitleBlockCombo",
         "CreateGrid",
         "CompareTabText", "KpiDrawings", "KpiMatched", "KpiChanges", "KpiMissing", "KpiExtra",
         "SyncButton", "CompareGrid",
         "ViewsTabText", "PlaceButton", "ViewsShowCombo", "ViewsGrid",
         "KeyTabText", "KeyButton", "KeyShowCombo", "KeyGrid",
         "RevMapPanel", "ScopeTabText", "ScopeButton", "ScopeShowCombo", "ScopeGrid",
         "ExportUpdate", "ExportNew", "ExportButton", "ExportGrid",
         "SetupPanel", "SetupDone", "PrefixText", "RevText", "AreaText", "SetupFileText",
         "BuildingsText", "NumberedText", "HeadNumberText", "HeadTitleText", "HeadRevText",
         "HeadAreaText", "KeyReadButton", "KeyClearButton", "KeyRulesGrid", "ScopeRulesGrid",
         "TickSelectedButton", "UntickSelectedButton", "TickAllButton", "UntickAllButton")
TAB_NAMES = ("create", "compare", "views", "keys", "scope", "export")
COLUMNS = ("key", "number", "c1", "c2", "c3", "status", "state")
SHOW = ((u"all", u"All sheets"), (u"todo", u"To do (ticked)"), (u"problem", u"Problems"),
        (u"done", u"Up to date"))


def theme_body():
    """What is inside PanelPro's theme.xaml ResourceDictionary."""
    with open(THEME_FILE, "rb") as f:
        text = f.read().decode("utf-8")
    start = text.index(">", text.index("<ResourceDictionary")) + 1
    return text[start:text.rindex("</ResourceDictionary>")]


def fonts_folder():
    """PanelPro's bundled fonts, copied once into the temp folder (WPF keeps
    a font file open until Revit closes, which would stop an unzip over the
    extension). The extension's own folder when the copy cannot be made."""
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
    """Parse the window (theme and fonts) and give it Revit as owner."""
    ui.load_references()
    from System.Windows.Markup import XamlReader
    try:
        win = XamlReader.Parse(window_xaml())
    except Exception:
        win = XamlReader.Parse(window_xaml(fonts=False))
    ui.set_owner(win)
    return win


def matches(r, search):
    if not search:
        return True
    search = search.lower()
    return any(search in (r.get(k) or u"").lower() for k in ("number", "c1", "c2", "c3", "status"))


def show_filter(r, show):
    if show == u"todo":
        return r["do"]
    if show == u"problem":
        return r["state"] in (studio.BAD, studio.WARN) and not r["do"]
    if show == u"done":
        return r["state"] == studio.OK
    return True


class StudioWindow(object):
    """Plain controller around the XamlReader window.

    revit: dict of callbacks from lod.command:
      settings -> dict, save_settings(dict)
      pick_lod(current) -> path or None
      read_lod(path) -> (table, error text)
      sheets() -> [compare.Sheet]           with revision / area
      sheet_rows() -> [(id, number, name)]
      view_rows() -> [(id, name, set(sheet ids), legend)]
      keyplan_now(parameters) -> {sheet id: {parameter: value}}
      title_blocks() -> {'Family : Type': type id}
      create(items, title block id, keyplan fn) -> (made, failed, notes)
      apply(changes) -> [(change, why)]
      place([(sheet id, view id)]) -> (placed, [(sheet id, why)])
      keyplans([sheet id], keyplan fn) -> (done, [(sheet id, parameter, why)])
      sheet_parameters() -> [(parameter, kind, value)] or None
      edit_rules(values) -> True when the rules were changed
      save_file(default name) -> path or None
      project -> project name
    """

    def __init__(self, revit, model_text=u""):
        self.revit = revit
        self.values = revit["settings"]()
        self.table = None
        self.result = None
        self.sheets, self.sheet_list, self.views = [], [], []
        self.rows = {"create": [], "compare": [], "views": [], "keys": [], "scope": [], "export": []}
        self.notes = {}                 # row key -> (status, state) after an action
        self.win = load_window()
        for name in NAMES:
            setattr(self, name, self.win.FindName(name))
        model, _, project = (model_text or u"").partition(u"\n")
        self.ModelText.Text = model
        self.ModelText.ToolTip = model or None
        if project.strip():
            self.ProjectText.Text = project.strip()
            self.ProjectText.ToolTip = project.strip()
            from System.Windows import Visibility
            self.ProjectField.Visibility = Visibility.Visible
        self.grids = {"create": self.CreateGrid, "compare": self.CompareGrid,
                      "views": self.ViewsGrid, "keys": self.KeyGrid, "scope": self.ScopeGrid,
                      "export": self.ExportGrid}
        self.tables = {}
        for combo in (self.ViewsShowCombo, self.KeyShowCombo, self.ScopeShowCombo):
            for _, text in SHOW:
                combo.Items.Add(text)
            combo.SelectedIndex = 0
        self.blocks = revit["title_blocks"]()
        for name in sorted(self.blocks):
            self.TitleBlockCombo.Items.Add(name)
        self._select_title_block()
        self._fill_setup()
        self._wire()
        self._status(u"Reading the LOD and the sheets...", "")
        self.win.ContentRendered += self._first_load

    def _select_title_block(self):
        if self.values.get("title_block") in self.blocks:
            self.TitleBlockCombo.SelectedItem = self.values["title_block"]
        elif self.blocks:
            self.TitleBlockCombo.SelectedIndex = 0

    def _first_load(self, sender, args):
        if getattr(self, "_loaded", False):
            return
        self._loaded = True
        self.reload()

    # ------------------------------------------------------------ wiring

    def _wire(self):
        self.CloseButton.Click += lambda s, e: self.win.Close()
        self.BrowseButton.Click += self.on_browse
        self.ReloadButton.Click += lambda s, e: self.reload()
        self.SearchText.TextChanged += lambda s, e: self._fill_all()
        self.ViewsShowCombo.SelectionChanged += lambda s, e: self._fill("views")
        self.KeyShowCombo.SelectionChanged += lambda s, e: self._fill("keys")
        self.ScopeShowCombo.SelectionChanged += lambda s, e: self._fill("scope")
        self.ScopeButton.Click += self.on_scope
        self.ExportUpdate.Checked += lambda s, e: self._fill_export()
        self.ExportNew.Checked += lambda s, e: self._fill_export()
        self.CreateButton.Click += self.on_create
        self.SyncButton.Click += self.on_sync
        self.PlaceButton.Click += self.on_place
        self.KeyButton.Click += self.on_keys
        self.ExportButton.Click += self.on_export
        self.SetupButton.Click += lambda s, e: self._setup(True)
        self.SetupDone.Click += lambda s, e: self._setup(False)
        self.KeyReadButton.Click += self.on_key_read
        self.KeyClearButton.Click += self.on_key_clear
        for grid in self.grids.values():
            grid.PreviewKeyDown += self.on_key
        self.TickSelectedButton.Click += lambda s, e: self._tick(True, selected=True)
        self.UntickSelectedButton.Click += lambda s, e: self._tick(False, selected=True)
        self.TickAllButton.Click += lambda s, e: self._tick(True, selected=False)
        self.UntickAllButton.Click += lambda s, e: self._tick(False, selected=False)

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
        return MessageBox.Show(self.win, text, TITLE, MessageBoxButton.YesNo) == MessageBoxResult.Yes

    # ------------------------------------------------------------ setup

    HEADING_BOXES = (("number", "HeadNumberText"), ("title", "HeadTitleText"),
                     ("rev", "HeadRevText"), ("area", "HeadAreaText"))
    TEXT_BOXES = (("title_prefix", "PrefixText", False), ("rev_param", "RevText", True),
                  ("area_param", "AreaText", True), ("buildings", "BuildingsText", True),
                  ("numbered", "NumberedText", True))

    def headings(self):
        import json
        try:
            found = json.loads(self.values.get("headings") or u"{}")
            return dict((k, u"%s" % v) for k, v in found.items() if (u"%s" % v).strip())
        except (ValueError, AttributeError):
            return {}

    def configure_words(self):
        placeviews.configure(self.values.get("buildings") or u"",
                             self.values.get("numbered") or u"",
                             self.values.get("title_prefix") or u"")

    def _fill_setup(self):
        for key, name, _ in self.TEXT_BOXES:
            getattr(self, name).Text = self.values.get(key) or u""
        heads = self.headings()
        for kind, name in self.HEADING_BOXES:
            getattr(self, name).Text = heads.get(kind, u"")
        path = self.revit["setup_file"](self.values.get("lod_path") or u"")
        self.SetupFileText.Text = (u"Saved for this project in %s" % path) if path else \
            u"Pick the LOD first: the setup is saved next to it, for everyone using it."
        rules = self._rules(quiet=True) or []
        self._fill_key_rules([keyplan.rule_row(r) for r in rules])
        self._fill_scope_rules(studio.parse_scope_rules(self.values.get("scope_rules")))

    def _fill_key_rules(self, rows):
        from System import Boolean, String
        from System.Data import DataTable
        table = DataTable("KeyRules")
        for name in ("parameter", "on", "also", "off"):
            table.Columns.Add(name, String).DefaultValue = u""
        table.Columns.Add("always", Boolean).DefaultValue = False
        self._kept = [r["rule"] for r in rows if r.get("kept")]
        for r in rows:
            if r.get("kept"):
                continue
            row = table.NewRow()
            for name in ("parameter", "on", "also", "off"):
                row[name] = String(r.get(name) or u"")
            row["always"] = bool(r.get("always"))
            table.Rows.Add(row)
        self.key_table = table
        self.KeyRulesGrid.ItemsSource = table.DefaultView

    def _read_key_rules(self):
        rules = []
        for row in self.key_table.Rows:
            try:
                values = {"parameter": u"%s" % row["parameter"], "on": u"%s" % row["on"],
                          "also": u"%s" % row["also"], "off": u"%s" % row["off"],
                          "always": bool(row["always"]) if u"%s" % row["always"] else False}
            except Exception:
                continue                # a deleted row
            rule = keyplan.row_rule(values)
            if rule is not None:
                rules.append(rule)
        return rules + list(getattr(self, "_kept", []))

    def _fill_scope_rules(self, rules):
        from System import String
        from System.Data import DataTable
        boxes = sorted(set(name for _, name in self.revit["scope_boxes"]()))
        for column in self.ScopeRulesGrid.Columns:
            if (u"%s" % column.Header).startswith(u"Scope"):
                column.ItemsSource = ui.strings(boxes + sorted(set(
                    b for _, b in rules if b not in boxes)))
        table = DataTable("ScopeRules")
        table.Columns.Add("words", String).DefaultValue = u""
        table.Columns.Add("box", String).DefaultValue = u""
        for words, box in rules:
            row = table.NewRow()
            row["words"] = String(words)
            row["box"] = String(box)
            table.Rows.Add(row)
        self.scope_table = table
        self.ScopeRulesGrid.ItemsSource = table.DefaultView

    def _read_scope_rules(self):
        rules = []
        for row in self.scope_table.Rows:
            try:
                words, box = u"%s" % row["words"], u"%s" % row["box"]
            except Exception:
                continue
            if words.strip() and box.strip():
                rules.append((words.strip(), box.strip()))
        return rules

    def _setup(self, show):
        from System.Windows import Visibility
        if show:
            self._fill_setup()
            self.SetupPanel.Visibility = Visibility.Visible
            return
        import json
        for grid in (self.KeyRulesGrid, self.ScopeRulesGrid):
            try:
                grid.CommitEdit()
                grid.CommitEdit()
            except Exception:
                pass
        before = dict(self.values)
        for key, name, strip in self.TEXT_BOXES:
            text = getattr(self, name).Text or u""
            self.values[key] = text.strip() if strip else text
        heads = dict((kind, (getattr(self, name).Text or u"").strip())
                     for kind, name in self.HEADING_BOXES)
        self.values["headings"] = json.dumps(dict((k, v) for k, v in heads.items() if v))
        rules = self._read_key_rules()
        try:
            keyplan.check_rules(rules)
        except keyplan.RuleError as error:
            self._alert(u"%s" % error)
            return
        self.values["keyplan_rules"] = keyplan.dump_rules(rules)
        self.values["scope_rules"] = studio.dump_scope_rules(self._read_scope_rules())
        self.SetupPanel.Visibility = Visibility.Collapsed
        try:
            path = self.revit["save_settings"](self.values)
        except Exception as error:
            self._alert(u"The setup could not be saved next to the LOD:\n%s" % error)
            path = u""
        if path:
            self._status(u"Setup saved for this project: %s" % os.path.basename(path), "ok")
        heads_changed = before.get("headings") != self.values.get("headings")
        self.reload(read_lod=heads_changed)

    def _key_rows(self):
        """The Setup key plan table as row dicts (kept rules included)."""
        rows = []
        for row in self.key_table.Rows:
            try:
                rows.append({"parameter": u"%s" % row["parameter"], "on": u"%s" % row["on"],
                             "also": u"%s" % row["also"], "off": u"%s" % row["off"],
                             "always": bool(row["always"]) if u"%s" % row["always"] else False,
                             "kept": False})
            except Exception:
                continue
        return rows + [keyplan.rule_row(r) for r in getattr(self, "_kept", [])]

    def on_key_read(self, sender, args):
        name = self.TitleBlockCombo.SelectedItem
        found = self.revit["yes_no"](u"%s" % name if name is not None else u"")
        if not found:
            self._alert(u"No placed title block found to read: put the title block on a sheet "
                        u"first, or type the parameter names in the table.")
            return
        rows = self._key_rows()
        have = set(r["parameter"].strip().lower() for r in rows)
        rows += [{"parameter": p, "on": u"", "also": u"", "off": u"", "always": False,
                  "kept": False} for p in found if p.strip().lower() not in have]
        self._fill_key_rules(rows)

    def seed_project(self):
        """An LOD with no setup file yet: keep only the key plan rules of
        parameters the title block has and the scope rules of scope boxes the
        model has (KEZAD's rules mean nothing on another project)."""
        name = self.values.get("title_block") or u""
        found = self.revit["yes_no"](name)
        rules = self._rules(quiet=True) or []
        if found:
            rows = keyplan.seed_rows(rules, found)
            self.values["keyplan_rules"] = keyplan.dump_rules(
                [r for r in (keyplan.row_rule(x) for x in rows) if r is not None])
        boxes = set(n.lower() for _, n in self.revit["scope_boxes"]())
        scope = [(w, b) for w, b in studio.parse_scope_rules(self.values.get("scope_rules"))
                 if b.lower() in boxes]
        self.values["scope_rules"] = studio.dump_scope_rules(scope)

    def on_key_clear(self, sender, args):
        if self._ask(u"Remove every key plan row?"):
            self._fill_key_rules([])

    # ------------------------------------------------------------ loading

    def on_browse(self, sender, args):
        path = self.revit["pick_lod"](self.values.get("lod_path") or u"")
        if path:
            self.values["lod_path"] = path
            self.values, found = self.revit["project_values"](self.values)
            if not found:
                self.seed_project()
            self.revit["save_settings"](self.values)
            self._select_title_block()
            self.reload()

    def reload(self, read_lod=True):
        """Read the LOD (when asked) and the model, and fill every tab."""
        self.notes = {}
        path = self.values.get("lod_path") or u""
        self.FileText.Text = path or u"(pick the List of Deliverables with Browse...)"
        if read_lod:
            self.table = None
            if path and os.path.isfile(path):
                self._status(u"Reading %s with Excel..." % os.path.basename(path), "")
                self.table, error = self.revit["read_lod"](path, self.headings())
                if error:
                    self._alert(error)
        self._status(u"Reading the sheets and views...", "")
        self._refresh_model()
        if self.table is None:
            self._status(u"Pick the LOD with Browse... to compare and create sheets. "
                         u"Views and key plans work without it.", "warn")
        else:
            self._status(u"LOD sheet '%s': %d drawings." % (self.table.sheet_name,
                                                           len(self.table.by_number())), "ok")

    def _refresh_model(self):
        self.configure_words()
        self.sheets = self.revit["sheets"]()
        self.sheet_list = self.revit["sheet_rows"]()
        self.views = self.revit["view_rows"]()
        self._fill_lod()
        self._fill_views()
        self._fill_keys()
        self._fill_scope()
        self._fill_export()

    def _fill_lod(self):
        prefix = self.values.get("title_prefix") or u""
        if self.table is None:
            self.result = None
            self.rows["create"], self.rows["compare"] = [], []
            for kpi in (self.KpiDrawings, self.KpiMatched, self.KpiChanges, self.KpiMissing,
                        self.KpiExtra):
                kpi.Text = u"-"
        else:
            self.result = compare(self.table, self.sheets, prefix,
                                  use_rev=bool(self.values.get("rev_param")),
                                  use_area=bool(self.values.get("area_param")))
            self.rows["create"] = studio.create_rows(self.table, self.sheets, prefix)
            revs = self.revit["revisions"]()
            rows = studio.compare_rows(self.result)
            if revs:            # Revit revisions in use: no need for a revision parameter
                rows = [r for r in rows if not r["key"].startswith(u"norev:")]
                rev_map = self._rev_map(revs)
                rows = studio.revision_rows(self.result, rev_map, self.revit["sheet_revisions"](),
                                            dict(revs)) + rows
            self.rows["compare"] = rows
            counts = studio.compare_counts(self.result, self.table)
            self.KpiDrawings.Text = u"%d" % counts["drawings"]
            self.KpiMatched.Text = u"%d" % counts["matched"]
            self.KpiChanges.Text = u"%d" % sum(1 for r in rows if r["can"] and r["do"])
            self.KpiMissing.Text = u"%d" % counts["missing"]
            self.KpiExtra.Text = u"%d" % counts["extra"]
        self._fill("create")
        self._fill("compare")

    # ------------------------------------------------------------ revisions

    def _saved_maps(self):
        import json
        try:
            return json.loads(self.values.get("rev_issues") or u"{}")
        except ValueError:
            return {}

    def _rev_map(self, revs):
        """{LOD rev number: revision id}: saved for this model, else guessed;
        the combo boxes above the Compare grid show it."""
        ids = set(rid for rid, _ in revs)
        saved = self._saved_maps().get(self.revit.get("model_key") or u"", {})
        rev_map = studio.default_rev_map(revs)
        for n, rid in saved.items():
            if rid is None or rid in ids:
                rev_map[int(n)] = rid
        if not getattr(self, "_picking", False):
            self._fill_rev_combos(revs, rev_map)
        return rev_map

    def _fill_rev_combos(self, revs, rev_map):
        from System.Windows import Thickness, VerticalAlignment
        from System.Windows.Controls import ComboBox, StackPanel, TextBlock, Orientation
        panel = self.RevMapPanel
        while panel.Children.Count > 1:
            panel.Children.RemoveAt(1)
        self._rev_choices = [(None, u"(none)")] + list(revs)
        for n in studio.lod_revs(self.table):
            box = StackPanel()
            box.Orientation = Orientation.Horizontal
            box.Margin = Thickness(0, 2, 14, 2)
            label = TextBlock()
            label.Text = (u"Newest issue (every sheet) =" if n == 1 else
                          u"Issue before (Rev. %03d and up) =" % n if n == 2 else
                          u"%d issues back (Rev. %03d and up) =" % (n - 1, n))
            label.Margin = Thickness(0, 0, 6, 0)
            label.VerticalAlignment = VerticalAlignment.Center
            combo = ComboBox()
            combo.Width = 260
            for _, text in self._rev_choices:
                combo.Items.Add(text)
            ids = [rid for rid, _ in self._rev_choices]
            combo.SelectedIndex = ids.index(rev_map.get(n)) if rev_map.get(n) in ids else 0
            combo.Tag = n
            combo.SelectionChanged += self.on_rev_pick
            box.Children.Add(label)
            box.Children.Add(combo)
            panel.Children.Add(box)

    def on_rev_pick(self, sender, args):
        import json
        rid = self._rev_choices[max(sender.SelectedIndex, 0)][0]
        maps = self._saved_maps()
        key = self.revit.get("model_key") or u""
        mine = maps.setdefault(key, {})
        mine[u"%d" % int(sender.Tag)] = rid
        self.values["rev_issues"] = json.dumps(maps)
        self.revit["save_settings"](self.values)
        self._picking = True
        try:
            self._fill_lod()
        finally:
            self._picking = False

    def _fill_views(self):
        numbers = dict((i, n) for i, n, _ in self.sheet_list)
        self.rows["views"] = studio.view_rows(self.sheet_list, self.views, numbers,
                                              self.values.get("title_prefix") or u"")
        self._fill("views")

    def _rules(self, quiet=False):
        try:
            return keyplan.parse_rules(self.values.get("keyplan_rules"))
        except keyplan.RuleError as error:
            if not quiet:
                self._alert(u"%s\n\nFix them in Setup > Key plans." % error)
            return None

    def _fill_keys(self):
        rules = self._rules()
        if rules is None:
            self.rows["keys"] = []
        else:
            now = self.revit["keyplan_now"]([r["parameter"] for r in rules])
            self.rows["keys"] = studio.keyplan_rows(self.sheet_list, rules, now)
        self._fill("keys")

    def _fill_scope(self):
        self.rows["scope"] = studio.scope_rows(
            self.revit["plan_views"](), self.revit["scope_boxes"](),
            studio.parse_scope_rules(self.values.get("scope_rules")))
        self._fill("scope")

    def _fill_export(self):
        from_lod = bool(self.ExportUpdate.IsChecked) and self.table is not None
        counts = export.summary(self.sheets, self.table if from_lod else None,
                                self.values.get("title_prefix") or u"")
        self.rows["export"] = [studio.row(s or u"same", u"%d" % n, s or u"Unchanged")
                               for s, n in sorted(counts.items())]
        self._fill("export")

    # ------------------------------------------------------------ grids

    def _fill_all(self):
        for name in self.grids:
            self._fill(name)

    def _fill(self, name):
        rows = self.rows[name]
        search = (self.SearchText.Text or u"").strip()
        show = None
        if name == "views":
            show = SHOW[max(self.ViewsShowCombo.SelectedIndex, 0)][0]
        elif name == "keys":
            show = SHOW[max(self.KeyShowCombo.SelectedIndex, 0)][0]
        elif name == "scope":
            show = SHOW[max(self.ScopeShowCombo.SelectedIndex, 0)][0]
        shown = [r for r in rows if matches(r, search) and (show is None or show_filter(r, show))]
        self._show(name, self.grids[name], shown)
        self._tab_counts()

    def _show(self, name, grid, rows):
        from System import Boolean, String
        from System.Data import DataTable
        table = DataTable(name)
        for col in COLUMNS:
            table.Columns.Add(col, String).DefaultValue = u""
        table.Columns.Add("do", Boolean).DefaultValue = False
        table.Columns.Add("can", Boolean).DefaultValue = False
        for r in rows:
            row = table.NewRow()
            status, state = self.notes.get(r["key"], (r["status"], r["state"]))
            for col in COLUMNS:
                row[col] = r.get(col) or u""
            row["status"], row["state"] = status, state
            row["do"], row["can"] = bool(r["do"]), bool(r["can"])
            table.Rows.Add(row)
        table.ColumnChanged += lambda s, e: self._ticked(name, e)
        self.tables[name] = table
        grid.ItemsSource = table.DefaultView

    def _ticked(self, name, args):
        if args.Column.ColumnName != "do":
            return
        value = bool(args.Row["do"])
        key = args.Row["key"]
        for r in self.rows.get(name, []):
            if r["key"] == key:
                r["do"] = value
        # a tick box clicked on one of several selected rows ticks them all
        if not getattr(self, "_spreading", False):
            rows = self._selected_rows(self.grids[name])
            if len(rows) > 1 and any(r["key"] == key for r in rows):
                self._set_rows(rows, value)
        self._tab_counts()

    @staticmethod
    def _selected_rows(grid):
        return [item.Row for item in grid.SelectedItems if hasattr(item, "Row")]

    def _set_rows(self, rows, value):
        self._spreading = True
        try:
            for r in rows:
                if bool(r["can"]) and bool(r["do"]) != value:
                    r["do"] = value
        finally:
            self._spreading = False

    def _tick(self, value, selected):
        """Tick or untick the selected rows, or every row shown, of this tab."""
        name = TAB_NAMES[max(self.Steps.SelectedIndex, 0)]
        table = self.tables.get(name)
        if table is None:
            return
        if selected:
            rows = self._selected_rows(self.grids[name])
            if not rows:
                self._status(u"Select rows first (click, then Shift or Ctrl + click).", "warn")
                return
        else:
            rows = list(table.Rows)
        self._set_rows(rows, value)
        self._tab_counts()

    def on_key(self, sender, args):
        """Space ticks or unticks the selected rows."""
        from System.Windows.Input import Key
        if args.Key != Key.Space:
            return
        rows = [r for r in self._selected_rows(sender) if bool(r["can"])]
        if rows:
            self._set_rows(rows, not all(bool(r["do"]) for r in rows))
            self._tab_counts()
            args.Handled = True

    def _tab_counts(self):
        def todo(name):
            return sum(1 for r in self.rows[name] if r["do"] and r["can"])
        self.CreateTabText.Text = u"Create sheets (%d)" % todo("create")
        self.CompareTabText.Text = u"Compare + sync (%d)" % todo("compare")
        self.ViewsTabText.Text = u"Place views (%d)" % todo("views")
        self.KeyTabText.Text = u"Key plans (%d)" % todo("keys")
        self.ScopeTabText.Text = u"Scope boxes (%d)" % todo("scope")

    def _note(self, key, status, state):
        self.notes[u"%s" % key] = (status, state)

    # ------------------------------------------------------------ actions

    def on_create(self, sender, args):
        keys = set(studio.picked(self.rows["create"]))
        if not keys:
            self._alert(u"Tick the drawings to create sheets for.")
            return
        name = self.TitleBlockCombo.SelectedItem
        if not name:
            self._alert(u"Load a title block family first.")
            return
        if name != self.values.get("title_block"):
            self.values["title_block"] = name
            self.revit["save_settings"](self.values)
        rules = None
        if self.CreateKeyplans.IsChecked:
            rules = self._rules()
            if rules is None:
                return
        prefix = self.values.get("title_prefix") or u""
        from lod.table import sheet_name
        items, seen = [], set()
        for d in self.table.drawings:
            if d.number in keys and d.number not in seen:
                seen.add(d.number)
                items.append((d.number, sheet_name(d.title, prefix), d.rev, d.area))
        self._status(u"Creating %d sheets..." % len(items), "")
        fn = (lambda n: keyplan.values(n, rules)) if rules else None
        made, failed, notes = self.revit["create"](items, self.blocks[name], fn)
        placed = 0
        if self.CreateViews.IsChecked and made:
            self._refresh_model()
            new = set(n for n, _ in made)
            pairs = []
            for r in self.rows["views"]:
                if r["number"] in new and r["can"] and r["do"]:
                    sid, vid = r["key"].split(u":")
                    pairs.append((int(sid), int(vid)))
            if pairs:
                placed = len(self.revit["place"](pairs)[0])
        revised = 0
        if made:
            self.sheets = self.revit["sheets"]()
            self._fill_lod()
            new = set(n for n, _ in made)
            pairs = [p for p in studio.revision_pairs(studio.picked(self.rows["compare"]))
                     if p[0] in new]
            if pairs:
                revised = self.revit["add_revisions"](pairs)[0]
        self.reload(read_lod=False)
        for number, why in failed:
            self._note(number, u"Not created: %s" % why, studio.BAD)
        text = u"%d sheets created" % len(made)
        if self.CreateViews.IsChecked:
            text += u", %d views placed" % placed
        if revised:
            text += u", %d revisions added" % revised
        if failed:
            text += u", %d failed (red rows)" % len(failed)
        if notes:
            text += u"; %d parameters not set (see Key plans)" % len(notes)
        self._fill("create")
        self._status(text + u".", "bad" if failed else "ok")

    def on_sync(self, sender, args):
        keys = studio.picked(self.rows["compare"])
        changes = studio.tidy_changes(self.result, keys) if self.result else []
        revs = studio.revision_pairs(keys)
        if not changes and not revs:
            self._alert(u"Tick the differences to write to the sheets.")
            return
        self._status(u"Writing %d changes..." % (len(changes) + len(revs)), "")
        failed = self.revit["apply"](changes) if changes else []
        rev_failed = self.revit["add_revisions"](revs)[1] if revs else []
        self.reload(read_lod=False)
        for number, why in rev_failed:
            for r in self.rows["compare"]:
                if r["key"].startswith(u"rvt:%s:" % number):
                    self._note(r["key"], u"Not added: %s" % why, studio.BAD)
        failed = list(failed) + [(None, w) for _, w in rev_failed]
        for c, why in failed:
            if c is not None:
                self._note(studio.change_key(c), u"Not changed: %s" % why, studio.BAD)
        self._fill("compare")
        self._status(u"%d changes written%s." % (
            len(changes) + len(revs) - len(failed), u", %d failed (red rows)" % len(failed) if failed else u""),
            "bad" if failed else "ok")

    def on_place(self, sender, args):
        pairs = []
        for key in studio.picked(self.rows["views"]):
            sid, vid = key.split(u":")
            pairs.append((int(sid), int(vid)))
        if not pairs:
            self._alert(u"Tick the sheets to place views on.")
            return
        self._status(u"Placing %d views..." % len(pairs), "")
        placed, failed = self.revit["place"](pairs)
        self.reload(read_lod=False)
        for sid, why in failed:
            for r in self.rows["views"]:
                if r["key"].startswith(u"%s:" % sid):
                    self._note(r["key"], u"Not placed: %s" % why, studio.BAD)
        self._fill("views")
        self._status(u"%d views placed%s." % (
            len(placed), u", %d failed (red rows)" % len(failed) if failed else u""),
            "bad" if failed else "ok")

    def on_keys(self, sender, args):
        ids = [int(k) for k in studio.picked(self.rows["keys"])]
        if not ids:
            self._alert(u"Tick the sheets to set the key plan of.")
            return
        rules = self._rules()
        if rules is None:
            return
        self._status(u"Setting %d key plans..." % len(ids), "")
        done, problems = self.revit["keyplans"](ids, lambda n: keyplan.values(n, rules))
        self._fill_keys()
        grouped = {}
        for sid, param, why in problems:
            grouped.setdefault(sid, []).append(param)
        for sid, params in grouped.items():
            self._note(sid, u"Not set: %s" % u", ".join(params), studio.BAD)
        self._fill("keys")
        self._status(u"Key plans set on %d sheets%s." % (
            done, u"; %d sheets miss parameters (red rows)" % len(grouped) if grouped else u""),
            "warn" if grouped else "ok")

    def on_scope(self, sender, args):
        pairs = []
        for key in studio.picked(self.rows["scope"]):
            vid, bid = key.split(u":")
            pairs.append((int(vid), int(bid)))
        if not pairs:
            self._alert(u"Tick the views to set the scope box of.")
            return
        self._status(u"Setting %d scope boxes..." % len(pairs), "")
        done, failed = self.revit["set_scope_boxes"](pairs)
        self._fill_scope()
        for vid, why in failed:
            for r in self.rows["scope"]:
                if r["key"].startswith(u"%s:" % vid):
                    self._note(r["key"], u"Not set: %s" % why, studio.BAD)
        self._fill("scope")
        self._status(u"Scope box set on %d views%s." % (
            done, u", %d failed (red rows)" % len(failed) if failed else u""),
            "bad" if failed else "ok")

    def on_export(self, sender, args):
        from_lod = bool(self.ExportUpdate.IsChecked)
        if from_lod and self.table is None:
            self._alert(u"Pick the LOD with Browse... first, or choose a new LOD from the sheets.")
            return
        if not [s for s in self.sheets if not s.placeholder]:
            self._alert(u"This model has no sheets.")
            return
        project = self.revit.get("project") or u""
        default = u"%s Electrical LOD.xlsx" % project if project else u"Electrical LOD.xlsx"
        path = self.revit["save_file"](default)
        if not path:
            return
        lod = self.values.get("lod_path") or u""
        if lod and os.path.normcase(path) == os.path.normcase(lod):
            self._alert(u"Save the export as a new file, not over the LOD it was made from.")
            return
        prefix = self.values.get("title_prefix") or u""
        book = export.workbook(self.sheets, self.table if from_lod else None, prefix, project)
        try:
            book.save(path)
        except Exception as error:
            self._alert(u"Could not save %s:\n%s\n\nIs it open in Excel?" % (path, error))
            return
        self._status(u"LOD saved: %s" % path, "ok")
        if self._ask(u"LOD saved. Open it now?"):
            os.startfile(path)

    def show(self):
        self.win.ShowDialog()
