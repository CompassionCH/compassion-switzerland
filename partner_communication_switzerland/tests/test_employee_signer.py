from datetime import datetime, timedelta

from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestEmployeeSigner(TransactionCase):
    """Event thank-you letters switched to an employee signer get the
    employee's signature in their text."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.external = users.create(
            {"name": "External Signer", "login": "external.signer"}
        )
        cls.employee_user = users.create(
            {"name": "Employee Signer", "login": "employee.signer"}
        )
        cls.env["hr.employee"].create(
            {
                "name": "Employee Signer",
                "user_id": cls.employee_user.id,
                "job_title": "Tester",
            }
        )
        now = datetime.now()
        cls.event = cls.env["crm.event.compassion"].create(
            {
                "name": "Signer test event",
                "type": "sport",
                "start_date": now,
                "end_date": now + timedelta(days=1),
                "hold_start_date": now.date(),
                "user_id": cls.external.id,
                "staff_ids": [(6, 0, cls.employee_user.partner_id.ids)],
            }
        )
        # Own template: the default one has no text on a new database
        template = cls.env["mail.template"].create(
            {
                "name": "Signer test template",
                "model_id": cls.env.ref(
                    "partner_communication.model_partner_communication_job"
                ).id,
                "body_html": '<p>Hello</p><t t-out="object.user_id.signature"/>',
            }
        )
        cls.config = cls.env.ref("partner_communication.default_communication").copy(
            {"name": "Signer test communication", "email_template_id": template.id}
        )
        cls.partner = cls.env["res.partner"].create(
            {"name": "Signer Test Partner", "email": "signer@example.com"}
        )

    def test_employee_signer_regenerates_text(self):
        job = self.env["partner.communication.job"].create(
            {
                "config_id": self.config.id,
                "partner_id": self.partner.id,
                "object_ids": self.partner.id,
                "user_id": self.external.id,
                "event_id": self.event.id,
                "send_mode": "digital",
            }
        )
        lang = self.partner.lang
        employee_signature = str(self.employee_user.with_context(lang=lang).signature)
        self.assertNotIn(employee_signature, str(job.body_html))

        job._ensure_employee_signer()

        self.assertEqual(job.user_id, self.employee_user)
        self.assertIn(employee_signature, str(job.body_html))
