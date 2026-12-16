from odoo import api, models


class CorrespondenceS2bGenerator(models.Model):
    _inherit = "correspondence.s2b.generator"

    @api.model_create_multi
    def create(self, vals_list):
        """A letter too short for the language detection is taken as written in
        the language of the sponsor: taken as English, it would leave without a
        translation."""
        polish = self.env.ref("advanced_translation.lang_compassion_polish")
        for vals in vals_list:
            sponsor = self.env["res.partner"].browse(vals.get("partner_id"))
            if (
                not vals.get("language_id")
                and sponsor.lang == "pl_PL"
                and sponsor._my2_polish_office()
                and not self.env["langdetect"]
                .sudo()
                .detect_language(vals.get("body") or "")
            ):
                vals["language_id"] = polish.id
        return super().create(vals_list)
