##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo import api, models


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    @api.depends("active")
    def _compute_worked_hours(self):
        """Archived attendances are the empty attendances of the theoretical
        time report (one minute on each day without check-in): they are not
        worked time. Odoo puts the negative extra hours of a day on its last
        attendance with worked hours, archived ones included, where the
        extra hours balance does not count them: the hours were lost and the
        technical attendance of the absence detection was removed as giving
        0 extra hours. The report already counts archived attendances as 0.
        """
        res = super()._compute_worked_hours()
        for attendance in self.filtered(lambda a: not a.active):
            attendance.worked_hours = 0
        return res

    def _update_overtime(self, employee_attendance_dates=None):
        """Public holidays are only in calendar_public_holiday (OCA): the
        schedule leaves them out only with "exclude_public_holidays"
        (hr_holidays_public). Without it, Odoo expects a normal working day
        on a public holiday: the absence detection ("Absence Management")
        gives every employee negative extra hours for it, and the hours worked
        that day count only above the schedule.
        """
        return super(
            HrAttendance, self.with_context(exclude_public_holidays=True)
        )._update_overtime(employee_attendance_dates)
