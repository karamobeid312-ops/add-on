# -*- coding: utf-8 -*-
"""EM Schedule: energy metering schedule (Estidama RE-R2, 90% metered) from
the boards and circuits of this model, to the office EM schedule Excel.
EM codes are worked out each run; nothing is written to Revit."""
__title__ = "EM\nSchedule"

from estidama.em_command import run

run()
