from datetime import date, datetime

from odoo.tests import TransactionCase, freeze_time


class TestAbsencePublicHoliday(TransactionCase):
    """Absence detection and extra hours: public holidays of
    calendar_public_holiday (OCA) and empty attendances of the theoretical
    time report."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.absence_management = True
        cls.calendar = cls.env["resource.calendar"].create(
            {
                "name": "Full time 8h",
                "tz": "Europe/Zurich",
                "attendance_ids": [
                    (
                        0,
                        0,
                        {
                            "name": f"{day} {period}",
                            "dayofweek": day,
                            "day_period": period,
                            "hour_from": hour_from,
                            "hour_to": hour_to,
                        },
                    )
                    for day in "01234"
                    for period, hour_from, hour_to in (
                        ("morning", 8, 12),
                        ("afternoon", 13, 17),
                    )
                ],
            }
        )
        cls.employee = cls.env["hr.employee"].create(
            {
                "name": "Holiday Employee",
                "tz": "Europe/Zurich",
                "resource_calendar_id": cls.calendar.id,
            }
        )
        cls.env["hr.contract"].create(
            {
                "name": "Holiday Employee contract",
                "employee_id": cls.employee.id,
                "resource_calendar_id": cls.calendar.id,
                "date_start": date(2031, 1, 1),
                "wage": 5000,
                "state": "open",
            }
        )
        # Thursday 25 December 2031
        cls.env["calendar.public.holiday"].create(
            {
                "year": 2031,
                "line_ids": [(0, 0, {"name": "Christmas", "date": date(2031, 12, 25)})],
            }
        )

    def _overtime(self, day):
        return self.env["hr.attendance.overtime"].search(
            [
                ("employee_id", "=", self.employee.id),
                ("date", "=", day),
                ("adjustment", "=", False),
            ]
        )

    def _technical_attendances(self):
        return self.env["hr.attendance"].search(
            [("employee_id", "=", self.employee.id), ("in_mode", "=", "technical")]
        )

    @freeze_time("2031-12-24 10:00:00")
    def test_absence_on_working_day(self):
        """Control: a working day without check-in gives -8h."""
        self.env["hr.attendance"]._cron_absence_detection()
        self.assertEqual(len(self._technical_attendances()), 1)
        self.assertAlmostEqual(self._overtime(date(2031, 12, 23)).duration, -8, 2)

    @freeze_time("2031-12-26 10:00:00")
    def test_no_absence_on_public_holiday(self):
        """A public holiday without check-in is not an absence."""
        self.env["hr.attendance"]._cron_absence_detection()
        self.assertFalse(self._technical_attendances())
        self.assertFalse(self._overtime(date(2031, 12, 25)))
        self.assertEqual(self.employee.total_overtime, 0)

    @freeze_time("2031-12-24 10:00:00")
    def test_absence_with_empty_attendance(self):
        """The empty attendance of the theoretical time report (archived, one
        minute at 8:00) does not take the negative extra hours of the day."""
        empty = self.env["hr.attendance"].create(
            {
                "employee_id": self.employee.id,
                "check_in": datetime(2031, 12, 23, 7, 0),
                "check_out": datetime(2031, 12, 23, 7, 1),
                "active": False,
            }
        )
        self.assertEqual(empty.worked_hours, 0)
        self.env["hr.attendance"]._cron_absence_detection()
        technical = self._technical_attendances()
        self.assertEqual(len(technical), 1)
        self.assertAlmostEqual(technical.overtime_hours, -8, 2)
        self.assertAlmostEqual(self.employee.total_overtime, -8, 2)

    def test_worked_public_holiday(self):
        """Hours worked on a public holiday are all extra hours."""
        self.env["hr.attendance"].create(
            {
                "employee_id": self.employee.id,
                # 9:00-13:00 Europe/Zurich (UTC+1)
                "check_in": datetime(2031, 12, 25, 8, 0),
                "check_out": datetime(2031, 12, 25, 12, 0),
            }
        )
        self.assertAlmostEqual(self._overtime(date(2031, 12, 25)).duration, 4, 2)
