# -*- coding: utf-8 -*-
"""A project's LOD Studio setup, kept in a small file next to the LOD Excel
('<LOD name>.lodstudio.json'), so everyone opening that LOD gets the same
setup: title prefix, sheet parameters, title block, key plan rules, scope
box rules, building words and the LOD column headings. Nothing is put in
the Revit model. Plain Python (no Revit)."""
import io
import json
import os

KEYS = ("title_prefix", "rev_param", "area_param", "title_block", "keyplan_rules",
        "scope_rules", "buildings", "numbered", "headings")
SUFFIX = u".lodstudio.json"


def path_for(lod_path):
    """The setup file of the LOD workbook; '' when there is no workbook."""
    if not lod_path:
        return u""
    return os.path.splitext(lod_path)[0] + SUFFIX


def load(lod_path):
    """{key: text} saved for this LOD, or None when it has no setup file
    (or the file cannot be read)."""
    path = path_for(lod_path)
    if not path or not os.path.isfile(path):
        return None
    try:
        with io.open(path, "r", encoding="utf-8") as f:
            data = json.loads(f.read())
    except (IOError, OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return dict((k, u"%s" % data[k]) for k in KEYS if data.get(k) is not None)


def save(lod_path, values):
    """Write the setup next to the LOD; returns the file path ('' when no LOD)."""
    path = path_for(lod_path)
    if not path:
        return u""
    data = dict((k, u"%s" % (values.get(k) or u"")) for k in KEYS)
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=True)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(u"%s" % text)
    return path


def merged(values, lod_path):
    """`values` (user settings) with the LOD's project setup on top; and
    whether a project file was found."""
    out = dict(values)
    saved = load(lod_path)
    if saved is not None:
        out.update(saved)
    return out, saved is not None
