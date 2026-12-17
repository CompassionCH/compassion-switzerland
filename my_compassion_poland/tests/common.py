from odoo import fields

from odoo.addons.my_compassion.tests.common import DigitalSeamCase

POLISH_URL = "https://portal-pl.example.com"
SWISS_URL = "https://portal-ch.example.com"


class PolishOfficeCase(DigitalSeamCase):
    """A Polish and a Swiss company, each with its sponsors."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_and_install_lang("pl_PL")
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

    def _signup(self, company, **partner_vals):
        """A sponsorship taken on the website of the company, paid by card."""
        contract = self._make_digital_contract(company=company)
        contract.my2_signup = True
        contract.partner_id.write(
            {"email": "new-sponsor@example.com", "lang": "pl_PL", **partner_vals}
        )
        return contract

    def _create_portal_user(self, company):
        return self.env["res.users"].create(
            {
                "name": f"Sponsor {company.name}",
                "login": f"sponsor-{company.id}@example.com",
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, self.env.ref("base.group_portal").ids)],
            }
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
