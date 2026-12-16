from odoo.tests import tagged

from .common import POLISH_URL, SWISS_URL, PolishOfficeCase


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

    def test_sponsor_of_both_offices_gets_the_rules_of_each(self):
        """Their Swiss sponsorship keeps the Swiss communications."""
        polish = self._signup(self.polish_company)
        swiss = self._signup(self.swiss_company)
        swiss.partner_id = swiss.group_id.partner_id = polish.partner_id
        self.assertFalse(self._communicate(self.swiss_only, polish))
        self.assertTrue(self._communicate(self.swiss_only, swiss))
        self.assertTrue(
            self._communicate(self.swiss_donor_rule, polish, polish.partner_id)
        )

    def test_staff_send_to_a_polish_sponsor_registered_in_english(self):
        contract = self._signup(self.polish_company, lang="en_US")
        job = self._communicate(self.translated, contract)
        self.assertEqual(job.state, "pending")
        self.assertFalse(job.auto_send)

    def test_answer_to_the_sponsor_leaves_at_once(self):
        """A password reset does not wait for staff, whatever the language."""
        contract = self._signup(self.polish_company, lang="en_US")
        job = self._communicate(self.translated, contract, auto_send=True)
        self.assertTrue(job.auto_send)

    def test_communication_about_the_contact_comes_from_the_polish_office(self):
        """Created by staff or a job of the Swiss company."""
        rule = self._create_rule("Account", "base.model_res_partner", "Konto")
        rule.email_template_id.update_field_translations(
            "body_html", {"pl_PL": '<p>Konto <t t-out="object.user_id.signature"/></p>'}
        )
        contract = self._signup(self.polish_company)
        job = self.env["partner.communication.job"].with_company(self.swiss_company)
        job = job.create({"config_id": rule.id, "partner_id": contract.partner_id.id})
        self.assertEqual(job.company_id, self.polish_company)
        self.assertEqual(job.email_from, self.polish_company.email_formatted)
        self.assertEqual(job.reply_to, self.polish_company.email)
        self.assertIn("Zespół Compassion Polska", job.body_html)
        self.assertIn(self.polish_company.email, job.body_html)
        self.assertNotIn("compassion.ch", job.body_html)

    def test_swiss_signature_is_unchanged(self):
        rule = self._create_rule("Account", "base.model_res_partner")
        rule.email_template_id.body_html = '<t t-out="object.user_id.signature"/>'
        contract = self._signup(self.swiss_company, lang="en_US")
        job = self._communicate(rule, contract, contract.partner_id)
        self.assertNotIn("Compassion Polska", job.body_html)
        self.assertIn(
            job.user_id.with_context(lang="en_US").signature.striptags()[:20].strip(),
            job.body_html.striptags(),
        )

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

    def test_letters_are_read_on_the_website_of_the_sponsorship(self):
        for company, url in (
            (self.polish_company, POLISH_URL),
            (self.swiss_company, SWISS_URL),
        ):
            letter = self.env["correspondence"].new(
                {"sponsorship_id": self._signup(company).id}
            )
            self.assertEqual(letter.get_base_url(), url)
