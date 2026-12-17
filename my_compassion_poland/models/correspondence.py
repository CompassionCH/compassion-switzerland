from odoo import models


class Correspondence(models.Model):
    _inherit = "correspondence"

    def get_base_url(self):
        """The letters of a Polish sponsorship are read on the Polish website."""
        self.ensure_one()
        website = self.sponsorship_id.sudo().company_id._my2_polish_website()
        return website.get_base_url() if website else super().get_base_url()

    def _generate_communication(self, config):
        """One communication per office: someone who sponsors through both gets the
        letters of each from its own office."""
        polish = self.filtered(
            lambda letter: letter.sponsorship_id.sudo().company_id._my2_is_polish()
        )
        for letters in polish, self - polish:
            super(Correspondence, letters)._generate_communication(config)
        return True
