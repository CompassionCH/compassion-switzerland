from odoo import models


class MailTemplate(models.Model):
    _inherit = "mail.template"

    def _my2_has_polish_text(self):
        """Whether the body is translated into Polish. One without text is for
        what staff write. Odoo stores the English text again as the translation
        when someone empties it."""
        self.ensure_one()
        texts = self._fields["body_html"]._get_stored_translations(self.sudo()) or {}
        english, polish = (
            (texts.get(lang) or "").strip() for lang in ("en_US", "pl_PL")
        )
        return not english or (bool(polish) and polish != english)
