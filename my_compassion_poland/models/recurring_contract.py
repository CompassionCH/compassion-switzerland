from odoo import models


class RecurringContract(models.Model):
    _inherit = "recurring.contract"

    def _my2_portal_invitation_config(self):
        if self.company_id._my2_is_polish():
            return self.env.ref(
                "my_compassion_poland.config_portal_invitation",
                raise_if_not_found=False,
            )
        return super()._my2_portal_invitation_config()

    def _my2_send_portal_invitation(self):
        """The invitation comes from the office of the sponsorship, whoever confirms
        it. Its link opens an account: it goes by email whatever the sponsor's
        delivery preference, never by SMS."""
        for company, contracts in self.grouped("company_id").items():
            super(
                RecurringContract,
                contracts.with_company(company).with_context(
                    default_send_mode="digital"
                ),
            )._my2_send_portal_invitation()
        return True

    def get_bvr_gift_attachment(self, products, background=False):
        """The gift slips are payable to the Swiss company: none for a Polish
        sponsorship, whose gifts are made on the website."""
        swiss = self.filtered(lambda contract: not contract.company_id._my2_is_polish())
        if self and not swiss:
            return {}
        return super(RecurringContract, swiss).get_bvr_gift_attachment(
            products, background
        )
