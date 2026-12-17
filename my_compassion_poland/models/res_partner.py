from odoo import api, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    def write(self, vals):
        """A contact registered in Polish later reads Polish, as one created in
        Polish does."""
        res = super().write(vals)
        if vals.get("lang") == "pl_PL":
            self.sudo()._my2_speak_polish()
        return res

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
        of all their sponsorships, invoices and bank donations, or of their
        account when they have none."""
        self.ensure_one()
        contracts = (
            self.env["recurring.contract"]
            .sudo()
            ._read_group(
                [
                    ("state", "!=", "cancelled"),
                    "|",
                    ("partner_id", "=", self.id),
                    ("correspondent_id", "=", self.id),
                ],
                ["company_id"],
            )
        )
        # A bank donation without invoice is a journal entry.
        moves = (
            self.env["account.move"]
            .sudo()
            ._read_group(
                [
                    ("partner_id", "=", self.id),
                    ("move_type", "in", ("out_invoice", "entry")),
                    ("state", "=", "posted"),
                ],
                ["company_id"],
            )
        )
        companies = self.env["res.company"].union(
            *(company for (company,) in contracts + moves)
        )
        companies = companies or self.sudo().user_ids.company_id
        if len(companies) == 1 and companies._my2_is_polish():
            return companies
        return companies.browse()

    @api.model
    def _my2_add_polish_spoken_language(self):
        """Give Polish to the sponsors of the Polish office registered in Polish.

        A child's letter is translated into the spoken language that is the
        language of the sponsor. It is set when a contact is created: those who
        came before Polish was a letter language have none."""
        contracts = self.env["recurring.contract"].search(
            [("company_id", "in", self.env["res.company"]._my2_polish_companies().ids)]
        )
        sponsors = contracts.partner_id | contracts.correspondent_id
        sponsors.filtered(lambda p: p.lang == "pl_PL")._my2_speak_polish()

    def _my2_speak_polish(self):
        polish = self.env.ref("advanced_translation.lang_compassion_polish")
        self.filtered(lambda p: polish not in p.spoken_lang_ids).write(
            {"spoken_lang_ids": [(4, polish.id)]}
        )
