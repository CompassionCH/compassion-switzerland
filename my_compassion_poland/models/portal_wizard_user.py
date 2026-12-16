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
