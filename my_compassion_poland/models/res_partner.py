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
