from odoo import models

# The emails a contact needs to use their account: they leave at once, whatever
# the language of the contact.
ACCOUNT_RULES = (
    "my_compassion.config_details_reminder",
    "my_compassion.user_account_confirmation",
    "my_compassion_poland.config_portal_invitation",
    "partner_communication_switzerland.reset_password_email",
)


class PartnerCommunicationConfig(models.Model):
    _inherit = "partner.communication.config"

    def _my2_has_polish_text(self):
        """Whether the Polish office may use the rule: staff write the text of the
        default one, and of one without template."""
        self.ensure_one()
        template = self.sudo().email_template_id
        return (
            not template or self._my2_is_free_text() or template._my2_has_polish_text()
        )

    def _my2_is_free_text(self):
        return self == self.env.ref("partner_communication.default_communication")

    def _my2_waits_for_staff(self, partner):
        """Whether staff send the communication to a contact of the Polish
        office: one who is not registered in Polish would get the text of another
        office, as would anybody with the default rule."""
        self.ensure_one()
        if self._my2_is_free_text():
            return True
        if not self.email_template_id or partner.lang == "pl_PL":
            return False
        return not set(self.get_external_id().values()) & set(ACCOUNT_RULES)
