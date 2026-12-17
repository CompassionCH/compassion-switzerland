from odoo import models


class Correspondence(models.Model):
    _inherit = "correspondence"

    def get_base_url(self):
        """The letters of a Polish sponsorship are read on the Polish website."""
        self.ensure_one()
        website = self.sponsorship_id.sudo().company_id._my2_polish_website()
        return website.get_base_url() if website else super().get_base_url()

    def _get_translation_langs(self):
        """A letter in Polish is translated into English, which every field office
        accepts: some also speak Spanish, French or Portuguese, and no queue leads
        there from Polish."""
        source, destination = super()._get_translation_langs()
        polish = self.env.ref("advanced_translation.lang_compassion_polish")
        if self.direction == "Supporter To Beneficiary" and source == polish:
            destination = self.env.ref("advanced_translation.lang_compassion_english")
        return source, destination
