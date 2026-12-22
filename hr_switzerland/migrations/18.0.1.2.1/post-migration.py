import logging

from openupgradelib import openupgrade

from odoo.tools import float_compare

_logger = logging.getLogger(__name__)


@openupgrade.migrate()
def migrate(env, version):
    # Archived (empty) attendances now have 0 worked hours: set it on the
    # existing ones, then spread again the extra hours of their employees on
    # their attendances (a negative day could sit on an archived attendance,
    # out of the extra hours balance). Extra hours changed by hand are kept,
    # as Odoo does when it recomputes them.
    env.cr.execute(
        """
        SELECT DISTINCT employee_id FROM hr_attendance
         WHERE active IS NOT TRUE
           AND (worked_hours <> 0 OR overtime_hours <> 0
                OR validated_overtime_hours <> 0)
        """
    )
    employee_ids = [row[0] for row in env.cr.fetchall()]
    env.cr.execute(
        "UPDATE hr_attendance SET worked_hours = 0"
        " WHERE active IS NOT TRUE AND worked_hours <> 0"
    )
    _logger.info(
        "Archived attendances: worked hours set to 0 (%s employees)", len(employee_ids)
    )
    if not employee_ids:
        return
    Attendance = env["hr.attendance"].with_context(active_test=False)
    Attendance.invalidate_model(["worked_hours"])
    attendances = Attendance.search([("employee_id", "in", employee_ids)])
    unchanged = attendances.filtered(
        lambda a: not float_compare(
            a.overtime_hours, a.validated_overtime_hours, precision_digits=2
        )
    )
    env.add_to_compute(Attendance._fields["overtime_hours"], attendances)
    attendances.flush_recordset(["overtime_hours"])
    env.add_to_compute(Attendance._fields["validated_overtime_hours"], unchanged)
    env.add_to_compute(Attendance._fields["expected_hours"], attendances)
    attendances.flush_recordset()
    _logger.info(
        "Extra hours spread again on %s attendances (%s changed by hand kept)",
        len(attendances),
        len(attendances - unchanged),
    )
