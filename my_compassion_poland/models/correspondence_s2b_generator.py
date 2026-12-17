from odoo import models


class CorrespondenceS2bGenerator(models.Model):
    _inherit = "correspondence.s2b.generator"

    def generate_letters_job(self, preview_mode=False):
        """A letter too short for the language detection is taken as written in the
        language of the sponsor: taken as English, it would leave without a
        translation. Decided on the final text, since the portal saves a draft
        while the sponsor is writing."""
        polish = self.env.ref("advanced_translation.lang_compassion_polish")
        for generator in self:
            if (
                generator.source == "mycompassion"
                and not generator.my2_language_chosen
                and generator.partner_id.lang == "pl_PL"
                and generator.sponsorship_ids[:1].sudo().company_id._my2_is_polish()
                and not self.env["langdetect"]
                .sudo()
                .detect_language(generator.body or "")
            ):
                generator.language_id = polish
        return super().generate_letters_job(preview_mode=preview_mode)
