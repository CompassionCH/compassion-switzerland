from odoo import models


class RecurringContract(models.Model):
    _inherit = "recurring.contract"

    def _my2_portal_invitation_config(self):
        if self.company_id and all(c._my2_is_polish() for c in self.company_id):
            config = self.env.ref(
                "my_compassion_poland.config_portal_invitation",
                raise_if_not_found=False,
            )
            if config:
                return config
        return super()._my2_portal_invitation_config()

    def _my2_send_portal_invitation(self):
        """Polish sponsorships are invited in their company, which gives the
        email its sender and its link. They are confirmed from a payment or by
        staff of either office, so the current company may be another one.

        The link opens an account: it goes by email whatever the sponsor's
        delivery preference, never by SMS."""
        polish = self.filtered(lambda c: c.company_id._my2_is_polish())
        for company in polish.company_id:
            contracts = polish.filtered(lambda c, co=company: c.company_id == co)
            super(
                RecurringContract,
                contracts.with_company(company).with_context(
                    default_send_mode="digital", my2_invitation_company=company.id
                ),
            )._my2_send_portal_invitation()
        return super(RecurringContract, self - polish)._my2_send_portal_invitation()

    def get_bvr_gift_attachment(self, products, background=False):
        """The gift slips are payable to the Swiss company: none for a Polish
        sponsorship, whose gifts are made on the website."""
        swiss = self.filtered(lambda c: not c.company_id._my2_is_polish())
        if not swiss:
            return {}
        return super(RecurringContract, swiss).get_bvr_gift_attachment(
            products, background
        )
