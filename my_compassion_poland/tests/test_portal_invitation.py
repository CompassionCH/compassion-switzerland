from odoo.tests import tagged

from odoo.addons.my_compassion.tests.common import DigitalSeamCase

POLISH_URL = "https://portal-pl.example.com"
SWISS_URL = "https://portal-ch.example.com"


@tagged("post_install", "-at_install")
class TestPortalInvitation(DigitalSeamCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("pl_PL")
        cls.env["ir.config_parameter"].set_param("web.external.url", SWISS_URL)
        cls.polish_company = cls._create_company("Test Polska", "base.pl")
        cls.swiss_company = cls._create_company("Test Suisse", "base.ch")
        cls.env["website"].create(
            {
                "name": "Test MyCompassion PL",
                "company_id": cls.polish_company.id,
                "domain": POLISH_URL,
                "is_my_compassion": True,
            }
        )
        cls.config = cls.env.ref("my_compassion_poland.config_portal_invitation")

    @classmethod
    def _create_company(cls, name, country):
        company = cls.env["res.company"].create(
            {
                "name": name,
                "country_id": cls.env.ref(country).id,
                "email": f"office@{country}.example.com",
            }
        )
        cls.env["account.chart.template"].try_loading(
            "generic_coa", company=company, install_demo=False
        )
        return company

    def _signup(self, company):
        contract = self._make_digital_contract(company=company)
        contract.partner_id.write({"email": "new-sponsor@example.com", "lang": "pl_PL"})
        return contract

    def _invitations(self, contract):
        return self.env["partner.communication.job"].search(
            [
                ("partner_id", "=", contract.partner_id.id),
                ("config_id", "=", self.config.id),
            ]
        )

    def test_polish_sponsor_is_invited_to_the_polish_website(self):
        """Confirmed from the Swiss company, as staff or a payment job may do."""
        contract = self._signup(self.polish_company)
        contract.with_company(self.swiss_company)._my2_send_portal_invitation()
        invitation = self._invitations(contract)
        self.assertEqual(len(invitation), 1)
        self.assertTrue(invitation.auto_send)
        self.assertEqual(invitation.company_id, self.polish_company)
        self.assertEqual(invitation.reply_to, self.polish_company.email)
        self.assertIn(f"{POLISH_URL}/web/signup?", invitation.body_html)
        self.assertNotIn(SWISS_URL, invitation.body_html)
        self.assertIn("Utwórz konto", invitation.body_html)

    def test_swiss_sponsor_gets_no_polish_invitation(self):
        contract = self._signup(self.swiss_company)
        contract._my2_send_portal_invitation()
        self.assertFalse(self._invitations(contract))
        partner = contract.partner_id.with_company(self.swiss_company)
        self.assertEqual(partner.get_base_url(), SWISS_URL)

    def test_account_links_follow_the_company_of_the_account(self):
        for company, url in (
            (self.polish_company, POLISH_URL),
            (self.swiss_company, SWISS_URL),
        ):
            user = self.env["res.users"].create(
                {
                    "name": f"Sponsor {company.name}",
                    "login": f"sponsor-{company.id}@example.com",
                    "company_id": company.id,
                    "company_ids": [(6, 0, company.ids)],
                    "groups_id": [(6, 0, self.env.ref("base.group_portal").ids)],
                }
            )
            for current in self.polish_company | self.swiss_company:
                self.assertEqual(
                    user.partner_id.with_company(current).get_base_url(), url
                )
