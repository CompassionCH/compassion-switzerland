from odoo.tests import tagged

from .common import POLISH_URL, SWISS_URL, PolishOfficeCase


@tagged("post_install", "-at_install")
class TestPortalInvitation(PolishOfficeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.env.ref("my_compassion_poland.config_portal_invitation")

    def _confirm(self, contracts):
        """Activated while the Swiss company is the current one, as a payment
        job or staff of that office may do."""
        contracts.with_company(self.swiss_company).contract_active()

    def _invitations(self, contracts):
        return self.env["partner.communication.job"].search(
            [
                ("partner_id", "in", contracts.partner_id.ids),
                ("config_id", "=", self.config.id),
            ]
        )

    def test_polish_sponsor_is_invited_to_the_polish_website(self):
        contract = self._signup(self.polish_company)
        self._confirm(contract)
        invitation = self._invitations(contract)
        self.assertEqual(len(invitation), 1)
        self.assertTrue(invitation.auto_send)
        self.assertEqual(invitation.company_id, self.polish_company)
        self.assertEqual(invitation.reply_to, self.polish_company.email)
        self.assertIn(f"{POLISH_URL}/web/signup?", invitation.body_html)
        self.assertIn("token=", invitation.body_html)
        self.assertNotIn(SWISS_URL, invitation.body_html)
        self.assertIn("Utwórz konto", invitation.body_html)

    def test_invitation_never_goes_by_sms(self):
        for preference in ("sms", "none"):
            with self.subTest(preference=preference):
                contract = self._signup(
                    self.polish_company,
                    global_communication_delivery_preference=preference,
                )
                self._confirm(contract)
                self.assertEqual(self._invitations(contract).send_mode, "digital")

    def test_contact_assigned_to_the_swiss_company_before_the_confirmation(self):
        contract = self._signup(self.polish_company)
        contract.partner_id.company_id = self.swiss_company
        self._confirm(contract)
        invitation = self._invitations(contract)
        self.assertEqual(len(invitation), 1)
        self.assertEqual(invitation.reply_to, self.polish_company.email)
        self.assertEqual(invitation.email_from, self.polish_company.email_formatted)
        self.assertIn(f"{POLISH_URL}/web/signup?", invitation.body_html)
        self.assertIn(self.polish_company.email, invitation.body_html)

    def test_swiss_sponsor_gets_no_polish_invitation(self):
        polish = self._signup(self.polish_company)
        swiss = self._signup(self.swiss_company)
        self._confirm(polish | swiss)
        self.assertEqual(
            self._invitations(polish | swiss).partner_id, polish.partner_id
        )

    def test_confirmation_goes_on_without_the_communication_rule(self):
        contract = self._signup(self.polish_company)
        self.config.unlink()
        self._confirm(contract)
        self.assertEqual(contract.state, "active")

    def test_account_links_follow_the_company_of_the_account(self):
        for company, url in (
            (self.polish_company, POLISH_URL),
            (self.swiss_company, SWISS_URL),
        ):
            partner = self._create_portal_user(company).partner_id
            for current in self.polish_company | self.swiss_company:
                self.assertEqual(partner.with_company(current).get_base_url(), url)

    def test_sponsor_without_account_keeps_the_common_address(self):
        """A Swiss sponsor handled by someone working in the Polish company."""
        partner = self._signup(self.swiss_company).partner_id
        self.assertEqual(
            partner.with_company(self.polish_company).get_base_url(), SWISS_URL
        )

    def test_account_created_by_swiss_staff_is_polish(self):
        for company in self.polish_company | self.swiss_company:
            partner = self._signup(
                company, email=f"by-staff-{company.id}@example.com"
            ).partner_id
            wizard = self.env["portal.wizard"].create(
                {"partner_ids": [(6, 0, partner.ids)]}
            )
            wizard.user_ids.with_company(self.swiss_company).action_grant_access()
            self.assertEqual(partner.user_ids.company_id, company)
