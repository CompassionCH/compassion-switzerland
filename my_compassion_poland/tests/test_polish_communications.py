from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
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

    def _create_swiss_staff(self):
        return self.env["res.users"].create(
            {
                "name": "Swiss staff",
                "login": "swiss-staff@example.com",
                "company_id": self.swiss_company.id,
                "company_ids": [(6, 0, self.swiss_company.ids)],
                "groups_id": [(6, 0, self.env.ref("base.group_user").ids)],
            }
        )

    def test_staff_of_the_swiss_office_get_no_other_right(self):
        """They may start a new communication, and do nothing else for the Polish
        office: the access rules stay for the rest."""
        rule = self._create_rule("Contact", "base.model_res_partner", "Kontakt")
        partner = self._signup(self.polish_company).partner_id
        waiting = self.env["partner.communication.job"].create(
            {"config_id": rule.id, "partner_id": partner.id, "auto_send": False}
        )
        self.env.flush_all()
        waiting.body_html = "<p>Poprawione</p>"
        attachment = self.env["ir.attachment"].create(
            {
                "name": "Contract",
                "raw": b"secret",
                "res_model": "res.company",
                "res_id": self.polish_company.id,
            }
        )
        jobs = self.env["partner.communication.job"].with_user(
            self._create_swiss_staff()
        )
        vals = {"config_id": rule.id, "partner_id": partner.id, "auto_send": False}
        for more in (
            {"ir_attachment_tmp": [(6, 0, attachment.ids)]},
            {"body_html": "<p>Cześć</p>"},
            {"state": "done"},
        ):
            with self.assertRaises(AccessError):
                jobs.create({**vals, **more})
        self.assertEqual(attachment.res_model, "res.company")
        # The options of the caller are left out, and what waits is not touched.
        job = jobs.with_context(
            default_state="done", default_email_vals={"email_to": "me@example.com"}
        ).create(vals)
        self.assertEqual(job.sudo().state, "pending")
        self.assertNotEqual(job, waiting)
        self.assertEqual(waiting.body_html, "<p>Poprawione</p>")
        self.assertEqual(waiting.object_ids, str(partner.id))
        # A sponsorship they cannot read gives them no communication either, nor
        # does one they do not name.
        contract = self._signup(self.polish_company)
        vals = {"config_id": self.translated.id, "partner_id": contract.partner_id.id}
        with self.assertRaises(AccessError):
            jobs.create({**vals, "object_ids": contract.ids})
        author = jobs._my2_polish_author([vals], self.polish_company)
        self.assertFalse(author.env.su)

    def test_staff_of_the_swiss_office_write_to_both(self):
        """The batch goes on, and each contact hears from their own office."""
        rule = self._create_rule("Contact", "base.model_res_partner", "Kontakt")
        polish = self._signup(self.polish_company).partner_id
        swiss = self._signup(self.swiss_company, lang="en_US").partner_id
        polish.email, swiss.email = "polish@example.com", "swiss@example.com"
        staff = self._create_swiss_staff()
        wizard_model = self.env["partner.communication.generate.wizard"]
        wizard = wizard_model.with_user(staff).with_company(self.swiss_company)
        wizard = wizard.create({"model_id": rule.id})
        for language in (False, "en_US"):
            for partner in polish | swiss:
                wizard.create_communication(
                    {
                        "partner_id": partner.id,
                        "object_ids": partner.id,
                        "config_id": rule.id,
                        "auto_send": False,
                    },
                    {"force_language": language},
                )
        jobs = self.env["partner.communication.job"].search(
            [("config_id", "=", rule.id)]
        )
        self.assertEqual(jobs.partner_id, polish | swiss)
        for job in jobs:
            office = (
                self.polish_company
                if job.partner_id == polish
                else (self.swiss_company)
            )
            self.assertEqual(job.company_id, office)
            self.assertEqual(job.user_id, staff)

    def test_portal_user_still_creates_nothing(self):
        contract = self._signup(self.polish_company)
        user = self._create_portal_user(self.swiss_company)
        with self.assertRaises(AccessError):
            self.env["partner.communication.job"].with_user(user).create(
                {
                    "config_id": self.translated.id,
                    "partner_id": contract.partner_id.id,
                    "object_ids": contract.ids,
                }
            )

    def _sponsor_of_both_offices(self):
        polish = self._signup(self.polish_company)
        swiss = self._signup(self.swiss_company)
        swiss.group_id.partner_id = polish.partner_id
        swiss.partner_id = polish.partner_id
        return polish, swiss

    def test_sponsor_of_both_offices_gets_the_rules_of_each(self):
        polish, swiss = self._sponsor_of_both_offices()
        self.assertFalse(self._communicate(self.swiss_only, polish))
        self.assertTrue(self._communicate(self.swiss_only, swiss))
        self.assertTrue(
            self._communicate(self.swiss_donor_rule, polish, polish.partner_id)
        )

    def test_one_communication_never_mixes_the_offices(self):
        polish, swiss = self._sponsor_of_both_offices()
        both = polish | swiss
        job = self._communicate(self.swiss_only, polish, both)
        self.assertEqual(job.get_objects(), swiss)
        jobs = self._communicate(self.translated, polish, both)
        self.assertEqual(len(jobs), 2)
        for job in jobs:
            self.assertEqual(job.get_objects().company_id, job.company_id)
        # Both leave by themselves.
        queued = self.env["queue.job"].search(
            [
                ("model_name", "=", "partner.communication.job"),
                ("method_name", "=", "send"),
                (
                    "identity_key",
                    "like",
                    f".send.{self.translated.id}+{polish.partner_id.id}",
                ),
            ]
        )
        self.assertEqual(len(queued), 2)
        # A pending communication takes the later ones of its office only.
        self._communicate(self.translated, polish)
        self.assertEqual(jobs[0].get_objects() | jobs[1].get_objects(), both)
        self.assertEqual(len(jobs[0].get_objects() & jobs[1].get_objects()), 0)

    def test_letters_of_both_offices_each_get_their_communication(self):
        contracts = self.env["recurring.contract"].union(
            *self._sponsor_of_both_offices()
        )
        letters = self.env["correspondence"].create(
            [
                {
                    "sponsorship_id": contract.id,
                    "direction": "Beneficiary To Supporter",
                    "state": "Published to Global Partner",
                }
                for contract in contracts
            ]
        )
        rule = self._create_rule(
            "Letter", "sbc_compassion.model_correspondence", "List"
        )
        letters._generate_communication(rule)
        for letter in letters:
            self.assertEqual(letter.communication_id.get_objects(), letter)
            self.assertEqual(
                letter.communication_id.company_id, letter.sponsorship_id.company_id
            )
        rule.email_template_id.update_field_translations("body_html", {"pl_PL": False})
        letters._generate_communication(rule)
        polish, swiss = letters
        self.assertFalse(polish.communication_id)
        self.assertEqual(swiss.communication_id.get_objects(), swiss)

    def test_polish_sponsor_who_gives_to_the_swiss_office(self):
        contract = self._signup(self.polish_company)
        self._bank_donation(contract.partner_id, self.swiss_company)
        self.assertTrue(
            self._communicate(self.swiss_donor_rule, contract, contract.partner_id)
        )

    def _bank_donation(self, partner, company):
        journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", company.id)], limit=1
        )
        line = self.env["account.bank.statement.line"].create(
            {
                "journal_id": journal.id,
                "date": fields.Date.today(),
                "payment_ref": "donation",
                "partner_id": partner.id,
                "amount": 50,
            }
        )
        self.assertEqual(line.move_id.state, "posted")

    def test_donor_known_by_a_bank_transfer_only(self):
        for company, expected in ((self.polish_company, 0), (self.swiss_company, 1)):
            partner = self.env["res.partner"].create({"name": company.name})
            self._bank_donation(partner, company)
            job = self.env["partner.communication.job"].create(
                {"config_id": self.swiss_donor_rule.id, "partner_id": partner.id}
            )
            self.assertEqual(len(job), expected)

    def test_pending_communication_without_polish_text_is_not_sent(self):
        """Created before the text was removed, or before this module."""
        polish = self._communicate(self.translated, self._signup(self.polish_company))
        swiss = self._communicate(
            self.translated, self._signup(self.swiss_company, lang="en_US")
        )
        self.translated.email_template_id.update_field_translations(
            "body_html", {"pl_PL": False}
        )
        with self.assertRaises(UserError):
            polish.send()
        with self.assertLogs(
            "odoo.addons.my_compassion_poland.models.partner_communication_job",
            "WARNING",
        ):
            (polish | swiss).send()
        self.assertEqual(polish.state, "pending")
        self.assertNotEqual(swiss.state, "pending")

    def test_staff_are_told_why_a_communication_is_refused(self):
        """The form would show nothing: no communication is created."""
        for company, refused in (
            (self.polish_company, True),
            (self.swiss_company, False),
        ):
            contract = self._signup(company)
            vals = {
                "config_id": self.swiss_only.id,
                "partner_id": contract.partner_id.id,
                "object_ids": f"[{contract.id}]",
            }
            job = self.env["partner.communication.job"]
            if refused:
                with self.assertRaises(UserError):
                    job.web_save(vals, {"id": {}})
            else:
                self.assertTrue(job.web_save(vals, {"id": {}}))

    def test_text_prepared_in_another_language_is_not_sent(self):
        """The stored text is the one that leaves: it may be older than the
        translation of its template."""
        english = (
            "<p>Thank you for your donation. With your help, children living in"
            " poverty can go to school and see a doctor.</p>"
        )
        polish = (
            "<p>Dziękujemy za darowiznę. Dzięki Twojej pomocy dzieci żyjące w"
            " ubóstwie mogą chodzić do szkoły i do lekarza.</p>"
        )
        job = self._communicate(self.translated, self._signup(self.polish_company))
        self.env.flush_all()
        job.body_html = english
        with self.assertRaises(UserError):
            job.send()
        self.assertEqual(job.state, "pending")
        job.body_html = polish
        job.send()
        self.assertNotEqual(job.state, "pending")
        swiss = self._communicate(self.translated, self._signup(self.swiss_company))
        self.env.flush_all()
        swiss.body_html = english
        swiss.send()
        self.assertNotEqual(swiss.state, "pending")

    def test_staff_send_to_a_polish_sponsor_registered_in_english(self):
        contract = self._signup(self.polish_company, lang="en_US")
        job = self._communicate(self.translated, contract)
        self.assertEqual(job.state, "pending")
        self.assertFalse(job.auto_send)

    def test_automatic_sending_asked_by_the_caller(self):
        """Letters and thank-yous ask for their sending, at creation or later:
        only the emails of the account leave in another language."""
        contract = self._signup(self.polish_company, lang="en_US")
        job = self._communicate(self.translated, contract, auto_send=True)
        self.assertFalse(job.auto_send)
        job.write({"auto_send": True, "need_call": "before_sending"})
        self.assertFalse(job.auto_send)
        self.assertFalse(job.need_call)
        reset = self.env.ref("partner_communication_switzerland.reset_password_email")
        reset.email_template_id.update_field_translations(
            "body_html", {"pl_PL": "<p>Hasło</p>"}
        )
        job = self._communicate(reset, contract, contract.partner_id, auto_send=True)
        self.assertTrue(job.auto_send)
        # Staff choose another rule: it waits again.
        job.config_id = self.translated
        self.assertFalse(job.auto_send)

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

    def test_printed_letter_has_the_polish_signature(self):
        report = self.env.ref("report_compassion.report_partner_communication")
        for company, expected in (
            (self.polish_company, True),
            (self.swiss_company, False),
        ):
            job = self._communicate(self.translated, self._signup(company))
            html = report._render_qweb_html(report, job.ids)[0].decode()
            self.assertEqual("Zespół Compassion Polska" in html, expected)

    def test_account_created_by_staff_comes_with_the_polish_invitation(self):
        contract = self._signup(self.polish_company)
        self.env.user.email = "staff@example.com"
        wizard = self.env["portal.wizard"].create(
            {
                "partner_ids": [(6, 0, contract.partner_id.ids)],
                "invitation_config_id": self.swiss_donor_rule.id,
            }
        )
        wizard.user_ids.action_grant_access()
        wizard.user_ids.create_uid_communication()
        invitation = wizard.user_ids.uid_communication_id
        self.assertEqual(invitation.company_id, self.polish_company)
        self.assertIn(f"{POLISH_URL}/web/signup?", invitation.body_html)

    def test_holiday_reply_of_the_polish_office(self):
        template = self.env.ref("crm_request.business_closed_email_template")
        template.write(
            {"lang": "{{object.language}}", "body_html": "<p>Office closed</p>"}
        )
        polish, swiss = self.env["crm.claim"].create(
            [
                {
                    "name": company.name,
                    "company_id": company.id,
                    "language": "en_US",
                    "email_from": "someone@example.com",
                }
                for company in (self.polish_company, self.swiss_company)
            ]
        )

        def replies(request):
            return self.env["mail.mail"].search(
                [("model", "=", "crm.claim"), ("res_id", "=", request.id)]
            )

        with patch.object(self.registry["mail.mail"], "send"):
            template.update_field_translations("body_html", {"pl_PL": False})
            (polish | swiss).send_holiday_answer()
            self.assertFalse(replies(polish))
            self.assertIn("Office closed", replies(swiss).body_html)
            template.update_field_translations(
                "body_html", {"pl_PL": "<p>Biuro zamknięte</p>"}
            )
            polish.send_holiday_answer()
        reply = replies(polish)
        self.assertIn("Biuro zamknięte", reply.body_html)
        self.assertNotIn("Office closed", reply.body_html)
        self.assertEqual(reply.reply_to, self.polish_company.email)
        self.assertEqual(reply.email_from, self.polish_company.email_formatted)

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
