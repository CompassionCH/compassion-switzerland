from odoo import models


class ResPartner(models.Model):
    _inherit = "res.partner"

    def get_base_url(self):
        """The account links of a Polish sponsor lead to the Polish website.

        The company is the one of their account, else their own, else the
        current one: a sponsor without an account has no company.
        """
        self.ensure_one()
        users = self.sudo().user_ids
        if not any(user._is_internal() for user in users):
            company = users[:1].company_id or self.company_id or self.env.company
            website = company.sudo()._my2_polish_website()
            if website:
                return website.get_base_url()
        return super().get_base_url()
