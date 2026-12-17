# -*- coding: utf-8 -*-
"""What LPD Studio and EM Schedule remember, in the pyRevit configuration
(nothing in Revit): the Setup of each tool for this user, and per model
the arch link, the rooms ticked out, the space types picked by hand, the
level multipliers and the project name."""
from estidama import em, lpd, store

CONFIG = store.Config("ElectricalEstidama")


def _words(text):
    return tuple(w.strip() for w in (text or u"").split(u",") if w.strip())


def _join(words):
    return u", ".join(words)


# ---------------------------------------------------------------- LPD

def lpd_setup(model):
    rules = [(r[0], _words(r[1])) for r in store.unpack(CONFIG.get("lpd_rules")) if len(r) >= 2
             and r[0].strip()]
    limits = []
    for r in store.unpack(CONFIG.get("lpd_limits")):
        if len(r) >= 2 and r[0].strip():
            v = store.number(r[1], None)
            if v is not None and v > 0:
                limits.append((r[0].strip(), v))
    code_watts = {}
    for r in store.unpack(CONFIG.get("lpd_codew")):
        if len(r) >= 2 and r[0].strip():
            v = store.number(r[1], None)
            if v is not None and v >= 0:
                code_watts[r[0].strip()] = v
    words = CONFIG.get("lpd_emwords", None)
    marks = CONFIG.get("lpd_emmarks", None)
    return lpd.Setup(
        watts=store.number(CONFIG.get("lpd_watts", u"30"), lpd.WATTS),
        code_watts=code_watts, rules=rules or lpd.RULES, limits=limits or lpd.LIMITS,
        emergency_words=_words(words) if words is not None else lpd.EMERGENCY_WORDS,
        emergency_marks=_words(marks) if marks is not None else lpd.EMERGENCY_MARKS,
        skip_unlit=CONFIG.get("lpd_skipunlit", u"1") != u"0",
        project=CONFIG.get("proj_" + model, u"").strip())


def save_lpd_setup(model, setup):
    CONFIG.set("lpd_watts", u"%g" % setup.watts)
    CONFIG.set("lpd_rules", store.pack([[t, _join(w)] for t, w in setup.rules]))
    CONFIG.set("lpd_limits", store.pack([[t, u"%g" % v] for t, v in setup.limits]))
    CONFIG.set("lpd_codew", store.pack([[c, u"%g" % w] for c, w in
                                        sorted(setup.code_watts.items())]) or u" ")
    CONFIG.set("lpd_emwords", _join(setup.emergency_words) or u" ")
    CONFIG.set("lpd_emmarks", _join(setup.emergency_marks) or u" ")
    CONFIG.set("lpd_skipunlit", u"1" if setup.skip_unlit else u"0")
    CONFIG.set("proj_" + model, setup.project or u" ")


def link(model, tool):
    return CONFIG.get("%s_link_%s" % (tool, model), u"").strip()


def save_link(model, tool, name):
    CONFIG.set("%s_link_%s" % (tool, model), name or u" ")


def excluded(model):
    return set(r[0] for r in store.unpack(CONFIG.get("lpd_excl_" + model)) if r and r[0].strip())


def save_excluded(model, keys):
    CONFIG.set("lpd_excl_" + model, store.pack([[k] for k in sorted(keys)]) or u" ")


def chosen_types(model):
    return dict((r[0], r[1]) for r in store.unpack(CONFIG.get("lpd_types_" + model))
                if len(r) >= 2 and r[0].strip())


def save_chosen_types(model, types):
    CONFIG.set("lpd_types_" + model, store.pack([[k, v] for k, v in sorted(types.items())])
               or u" ")


def multipliers(model):
    out = {}
    for r in store.unpack(CONFIG.get("lpd_mult_" + model)):
        if len(r) >= 2:
            v = store.number(r[1], None)
            if v is not None:
                out[r[0]] = int(max(v, 0))
    return out


def save_multipliers(model, values):
    CONFIG.set("lpd_mult_" + model, store.pack([[k, u"%d" % v] for k, v in
                                                sorted(values.items()) if v != 1]) or u" ")


# ---------------------------------------------------------------- EM

def em_setup(model):
    from panelpro import settings as pp
    uses = [(r[0].strip(), _words(r[1])) for r in store.unpack(CONFIG.get("em_uses"))
            if len(r) >= 2 and r[0].strip()]
    cts = []
    for r in store.unpack(CONFIG.get("em_cts")):
        if len(r) >= 2:
            a = store.number(r[0], None)
            if a and r[1].strip():
                cts.append((int(a), r[1].strip()))
    leave = CONFIG.get("em_leave", None)
    try:
        types = pp.load_types()
    except Exception:
        types = None
    return em.Setup(
        hours=store.number(CONFIG.get("em_hours", u"10"), 10.0),
        days=store.number(CONFIG.get("em_days", u"5"), 5.0),
        weeks=store.number(CONFIG.get("em_weeks", u"52"), 52.0),
        limit_kw=store.number(CONFIG.get("em_limit", u"10"), 10.0),
        target=store.number(CONFIG.get("em_target", u"90"), 90.0) / 100.0,
        end_uses=uses or em.END_USES, leave_out=_words(leave) if leave is not None
        else em.LEAVE_OUT, ct_models=cts or em.CT_MODELS, types=types,
        project=CONFIG.get("proj_" + model, u"").strip())


def save_em_setup(model, setup):
    CONFIG.set("em_hours", u"%g" % setup.hours)
    CONFIG.set("em_days", u"%g" % setup.days)
    CONFIG.set("em_weeks", u"%g" % setup.weeks)
    CONFIG.set("em_limit", u"%g" % setup.limit_kw)
    CONFIG.set("em_target", u"%g" % (setup.target * 100))
    CONFIG.set("em_uses", store.pack([[u, _join(w)] for u, w in setup.end_uses]))
    CONFIG.set("em_leave", _join(setup.leave_out) or u" ")
    CONFIG.set("em_cts", store.pack([[u"%d" % a, m] for a, m in sorted(setup.ct_models.items())]))
    CONFIG.set("proj_" + model, setup.project or u" ")
