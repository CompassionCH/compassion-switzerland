from odoo.tests import tagged

from .common import POLISH_URL, PolishOfficeCase


@tagged("post_install", "-at_install")
class TestPolishCommunications(PolishOfficeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        contract_model = "sponsorship_compassion.model_recurring_contract"
        cls.translated = cls._create_rule("Translated", contract_model, "Po polsku")
        cls.swiss_only = cls._create_rule("Swiss only", contract_model)
        cls.swiss_donor_rule = cls._create_rule("Receipt", "base.model_res_partner")

    @classmethod
    def _create_rule(cls, name, model, polish_text=None):
        template = cls.env["mail.template"].create(
            {
                "name": name,
                "model_id": cls.env.ref(
                    "partner_communication.model_partner_communication_job"
                ).id,
                "subject": name,
                "body_html": f"<p>{name} in English</p>",
                "lang": "{{object.partner_id.lang}}",
            }
        )
        if polish_text:
            template.update_field_translations(
                "body_html", {"pl_PL": f"<p>{polish_text}</p>"}
            )
        return cls.env["partner.communication.config"].create(
            {
                "name": name,
                "model_id": cls.env.ref(model).id,
                "send_mode": "auto_digital",
                "email_template_id": template.id,
            }
        )

    def _communicate(self, rule, contract, record=None, **vals):
        return self.env["partner.communication.job"].create(
            {
                "config_id": rule.id,
                "partner_id": contract.partner_id.id,
                "object_ids": (record or contract).ids,
                **vals,
            }
        )

    def test_polish_sponsor_gets_the_rules_with_a_polish_text(self):
        contract = self._signup(self.polish_company)
        job = self._communicate(self.translated, contract)
        self.assertIn("Po polsku", job.body_html)
        self.assertTrue(job.auto_send)
        self.assertFalse(self._communicate(self.swiss_only, contract))

    def test_swiss_sponsor_gets_every_rule(self):
        contract = self._signup(self.swiss_company, lang="en_US")
        for rule in self.translated | self.swiss_only:
            job = self._communicate(rule, contract)
            self.assertEqual(len(job), 1)
            self.assertTrue(job.auto_send)

    def test_a_batch_leaves_out_the_polish_sponsors_only(self):
        polish = self._signup(self.polish_company)
        swiss = self._signup(self.swiss_company)
        jobs = self.env["partner.communication.job"].create(
            [
                {
                    "config_id": self.swiss_donor_rule.id,
                    "partner_id": contract.partner_id.id,
                    "object_ids": str(contract.partner_id.id),
                }
                for contract in (polish, swiss)
            ]
        )
        self.assertEqual(jobs.partner_id, swiss.partner_id)

    def test_donor_known_by_a_bank_transfer_only(self):
        for company, expected in ((self.polish_company, 0), (self.swiss_company, 1)):
            partner = self.env["res.partner"].create({"name": company.name})
            self._bank_donation(partner, company)
            job = self.env["partner.communication.job"].create(
                {"config_id": self.swiss_donor_rule.id, "partner_id": partner.id}
            )
            self.assertEqual(len(job), expected)

    def test_sponsor_registered_in_english_waits_for_staff(self):
        """Except for the emails of the account, which they need."""
        contract = self._signup(self.polish_company, lang="en_US")
        contact = contract.partner_id
        about_contact = self._create_rule("Blog", "base.model_res_partner", "Blog")
        reset = self.env.ref("partner_communication_switzerland.reset_password_email")
        details = self.env.ref("my_compassion.config_details_reminder")
        for rule in reset | details:
            rule.email_template_id.update_field_translations(
                "body_html", {"pl_PL": "<p>Po polsku</p>"}
            )
        for rule, record, leaves in (
            (self.translated, contract, False),
            (about_contact, contact, False),
            (reset, contact, True),
            (details, contract, True),
        ):
            with self.subTest(rule=rule.email_template_id.name):
                job = self._communicate(rule, contract, record, auto_send=True)
                self.assertEqual(len(job), 1)
                self.assertEqual(job.auto_send, leaves)

    def test_sponsor_who_moved_belongs_to_the_new_office(self):
        former = self._signup(self.swiss_company)
        partner = former.partner_id
        contract = self._signup(self.polish_company)
        contract.group_id.partner_id = partner
        contract.write({"partner_id": partner.id, "correspondent_id": partner.id})
        self.assertFalse(partner._my2_office()._my2_is_polish())
        former.state = "terminated"
        self.assertEqual(partner._my2_office(), self.polish_company)
        self.assertEqual(partner.get_base_url(), POLISH_URL)

    def test_english_text_as_translation_stops_the_rule(self):
        """What Odoo stores when someone empties the translation."""
        template = self.translated.email_template_id
        template.with_context(lang="pl_PL").body_html = template.with_context(
            lang="en_US"
        ).body_html
        contract = self._signup(self.polish_company)
        self.assertFalse(self._communicate(self.translated, contract))

    def test_staff_write_their_own_text(self):
        contract = self._signup(self.polish_company)
        default = self.env.ref("partner_communication.default_communication")
        job = self._communicate(
            default, contract, contract.partner_id, body_html="<p>Dzień dobry</p>"
        )
        self.assertEqual(len(job), 1)
        self.assertFalse(job.auto_send)

    def test_no_call_is_planned_for_the_swiss_staff(self):
        self.translated.need_call = "before_sending"
        self.swiss_only.need_call = "before_sending"
        polish = self._communicate(self.translated, self._signup(self.polish_company))
        swiss = self._communicate(self.swiss_only, self._signup(self.swiss_company))
        self.assertFalse(polish.activity_ids)
        self.assertTrue(swiss.activity_ids)

    def test_contact_known_by_the_account_only(self):
        for company, expected in ((self.polish_company, 0), (self.swiss_company, 1)):
            partner = self._create_portal_user(company).partner_id
            job = self.env["partner.communication.job"].create(
                {"config_id": self.swiss_donor_rule.id, "partner_id": partner.id}
            )
            self.assertEqual(len(job), expected)

    def test_no_swiss_gift_slip_for_a_polish_sponsorship(self):
        contract = self._signup(self.polish_company)
        gift = self.env["product.product"].search([], limit=1)
        self.assertEqual(contract.get_bvr_gift_attachment(gift), {})
