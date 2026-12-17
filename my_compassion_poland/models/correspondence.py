from odoo import models


class Correspondence(models.Model):
    _inherit = "correspondence"

    def get_base_url(self):
        """The letters of a Polish sponsorship are read on the Polish website."""
        self.ensure_one()
        website = self.sponsorship_id.sudo().company_id._my2_polish_website()
        return website.get_base_url() if website else super().get_base_url()

    def _my2_is_read_in_polish(self):
        """A sponsor of the Polish office registered in Polish reads the letters of
        their child in Polish, whatever other languages are on their file: a
        contact created in English keeps English there."""
        self.ensure_one()
        return (
            self.direction == "Beneficiary To Supporter"
            and self.partner_id.lang == "pl_PL"
            and self.sponsorship_id.sudo().company_id._my2_is_polish()
        )

    def _sponsor_can_read_letter(self):
        if not self._my2_is_read_in_polish():
            return super()._sponsor_can_read_letter()
        language, has_opinion = self._letter_language_verdict()
        if not has_opinion:
            language = self.translation_language_id
        return language == self.env.ref("advanced_translation.lang_compassion_polish")

    def _compute_sponsor_needs_final_letter(self):
        res = super()._compute_sponsor_needs_final_letter()
        polish = self.env.ref("advanced_translation.lang_compassion_polish")
        for letter in self:
            if letter._my2_is_read_in_polish():
                letter.sponsor_needs_final_letter = (
                    letter.original_language_id != polish
                )
        return res

    def _get_translation_langs(self):
        """A letter in Polish is translated into English, which every field office
        accepts: some also speak Spanish, French or Portuguese, and no queue leads
        there from Polish."""
        source, destination = super()._get_translation_langs()
        polish = self.env.ref("advanced_translation.lang_compassion_polish")
        if self.direction == "Supporter To Beneficiary" and source == polish:
            destination = self.env.ref("advanced_translation.lang_compassion_english")
        return source, destination

    def _generate_communication(self, config):
        """One communication per office: someone who sponsors through both gets the
        letters of each from its own office."""
        polish = self.filtered(
            lambda letter: letter.sponsorship_id.sudo().company_id._my2_is_polish()
        )
        for letters in polish, self - polish:
            super(Correspondence, letters)._generate_communication(config)
        return True
