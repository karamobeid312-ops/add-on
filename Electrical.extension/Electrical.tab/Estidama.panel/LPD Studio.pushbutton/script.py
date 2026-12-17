# -*- coding: utf-8 -*-
"""LPD Studio: interior lighting power density (Estidama, ASHRAE 90.1-2007
space-by-space) from the arch link's rooms and this model's light fittings,
to the office Interior LPD Excel. Nothing is written to Revit."""
__title__ = "LPD\nStudio"

from estidama.lpd_command import run

run()
