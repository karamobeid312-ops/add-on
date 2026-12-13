# -*- coding: utf-8 -*-
"""PanelPro settings, per user in the pyRevit configuration: the ticked
boxes, the D.F of each load type and the locked feeders of each model.
(Room name style, capitals and spaces of this model stay in Circuit
Description's own settings, circuitdesc.settings.)"""
from panelpro import fill, loadtypes

SECTION = "ElectricalPanelPro"


def _config():
    from pyrevit import script
    return script.get_config(SECTION)


def _get(key, default=u""):
    try:
        return _config().get_option(key, default) or default
    except Exception:
        return default


def _set(key, value):
    try:
        from pyrevit import script
        cfg = _config()
        setattr(cfg, key, value)
        script.save_config()
    except Exception:
        pass


def boxes():
    return fill.boxes_from(_get("boxes"))


def save_boxes(values):
    _set("boxes", fill.boxes_text(values) or u"none")


def load_types():
    return loadtypes.load(_get("load_types2"))


def save_load_types(types):
    _set("load_types2", loadtypes.dump(types))


def model_key(doc):
    import re
    text = u"%s" % (getattr(doc, "PathName", u"") or getattr(doc, "Title", u"") or u"model")
    return u"locks_" + re.sub(r"[^A-Za-z0-9]+", u"_", text)[-80:]


def locks(doc):
    return set(n for n in _get(model_key(doc)).split(u"|") if n)


def save_locks(doc, names):
    _set(model_key(doc), u"|".join(sorted(names)))


def ring_w():
    return fill.ring_limit(_get("ring_w", u"%g" % fill.RING_ABOVE_W))


def save_ring_w(value):
    _set("ring_w", u"%g" % fill.ring_limit(value))
