from odoo import models


class ResPartner(models.Model):
    _inherit = "res.partner"

    def get_base_url(self):
        """The account links of a Polish sponsor lead to the Polish website.

        The company is the one of their account. An invitation has no account
        yet, so it gives its company in the context.
        """
        self.ensure_one()
        users = self.sudo().user_ids
        if not any(user._is_internal() for user in users):
            company = users[:1].company_id
            if not company:
                company = company.browse(self.env.context.get("my2_invitation_company"))
            website = company.sudo()._my2_polish_website()
            if website:
                return website.get_base_url()
        return super().get_base_url()

    def _my2_polish_office(self):
        """The Polish company when it is the only office of the contact: the one
        of their sponsorships, else of their invoices, else of their account."""
        self.ensure_one()
        partner = self.sudo()
        companies = (
            self.env["recurring.contract"]
            .sudo()
            .search(
                [
                    ("state", "!=", "cancelled"),
                    "|",
                    ("partner_id", "=", partner.id),
                    ("correspondent_id", "=", partner.id),
                ]
            )
            .company_id
        )
        if not companies:
            groups = (
                self.env["account.move"]
                .sudo()
                ._read_group(
                    [
                        ("partner_id", "=", partner.id),
                        ("move_type", "=", "out_invoice"),
                        ("state", "=", "posted"),
                    ],
                    ["company_id"],
                )
            )
            companies = companies.union(*(company for (company,) in groups))
        companies = companies or partner.user_ids.company_id
        if len(companies) == 1 and companies._my2_is_polish():
            return companies
        return companies.browse()
