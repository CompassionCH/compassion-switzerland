from odoo import models


class PortalWizardUser(models.TransientModel):
    _inherit = "portal.wizard.user"

    def _create_user(self):
        """The account of a Polish sponsor belongs to the Polish company, also
        when staff of the other office create it: an account of another company
        does not see the sponsorship."""
        companies = (
            self.env["recurring.contract"]
            .sudo()
            .search(
                [
                    "|",
                    ("partner_id", "=", self.partner_id.id),
                    ("correspondent_id", "=", self.partner_id.id),
                    ("state", "not in", ("cancelled", "terminated")),
                ]
            )
            .company_id
        )
        if len(companies) == 1 and companies._my2_is_polish():
            self = self.with_company(companies)
        return super()._create_user()

    def create_uid_communication(self):
        """A Polish sponsor gets the invitation of the Polish office when the
        chosen one has no Polish text."""
        self.ensure_one()
        config = self.env.ref(
            "my_compassion_poland.config_portal_invitation", raise_if_not_found=False
        )
        partner = self.partner_id
        if (
            not config
            or self.wizard_id.invitation_config_id._my2_has_polish_text()
            or not partner._my2_polish_office()
        ):
            return super().create_uid_communication()
        self.uid_communication_id = self.env["partner.communication.job"].create(
            {
                "partner_id": partner.id,
                "object_ids": partner.id,
                "config_id": config.id,
            }
        )
        return None
