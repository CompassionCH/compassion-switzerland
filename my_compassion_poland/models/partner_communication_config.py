from odoo import models


class PartnerCommunicationConfig(models.Model):
    _inherit = "partner.communication.config"

    def _my2_has_polish_text(self):
        """Whether the rule may be used by the Polish office. A rule without
        template has the text that staff write."""
        self.ensure_one()
        template = self.sudo().email_template_id
        if not template:
            return True
        texts = template._fields["body_html"]._get_stored_translations(template)
        return bool((texts or {}).get("pl_PL"))
