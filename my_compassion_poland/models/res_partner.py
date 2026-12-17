from odoo import models


class ResPartner(models.Model):
    _inherit = "res.partner"

    def get_base_url(self):
        """The links of a contact of the Polish office lead to its website."""
        self.ensure_one()
        website = self._my2_office()._my2_polish_website()
        return website.get_base_url() if website else super().get_base_url()

    def _my2_office(self):
        """The company a contact deals with: the one of their sponsorships, else of
        what they gave, else of their account."""
        self.ensure_one()
        contact = self.sudo()
        sponsorships = contact.env["recurring.contract"].search(
            [
                ("state", "!=", "cancelled"),
                "|",
                ("partner_id", "=", self.id),
                ("correspondent_id", "=", self.id),
            ]
        )
        running = sponsorships.filtered(lambda contract: contract.state != "terminated")
        company = (running or sponsorships).company_id
        if not company:
            # A bank donation without invoice is a journal entry.
            gifts = contact.env["account.move"]._read_group(
                [
                    ("partner_id", "=", self.id),
                    ("move_type", "in", ("out_invoice", "entry")),
                    ("state", "=", "posted"),
                ],
                ["company_id"],
            )
            company = company.union(*(company for (company,) in gifts))
        return company or contact.user_ids.company_id
