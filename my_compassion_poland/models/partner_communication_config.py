from odoo import models

# The emails a contact needs to use their account.
ACCOUNT_RULES = (
    "my_compassion.config_details_reminder",
    "my_compassion.user_account_confirmation",
    "my_compassion_poland.config_portal_invitation",
    "partner_communication_switzerland.reset_password_email",
)


class PartnerCommunicationConfig(models.Model):
    _inherit = "partner.communication.config"

    def _my2_has_polish_text(self):
        """Whether the template is translated into Polish. Staff write the text of
        the default rule, and of one without template. Odoo stores the English text
        as the translation when someone empties it."""
        self.ensure_one()
        template = self.sudo().email_template_id
        default = self.env.ref("partner_communication.default_communication")
        if not template or self == default:
            return True
        texts = template._fields["body_html"]._get_stored_translations(template) or {}
        return bool(texts.get("pl_PL")) and texts["pl_PL"] != texts.get("en_US")

    def _my2_is_account_email(self):
        self.ensure_one()
        return self.get_external_id()[self.id] in ACCOUNT_RULES
