from odoo import models


class Correspondence(models.Model):
    _inherit = "correspondence"

    def get_base_url(self):
        """The letters of a Polish sponsorship are read on the Polish website."""
        self.ensure_one()
        website = self.sponsorship_id.sudo().company_id._my2_polish_website()
        return website.get_base_url() if website else super().get_base_url()
