from odoo import models


class PartnerCommunicationJob(models.Model):
    _inherit = "partner.communication.job"

    def _my2_invitation_company(self):
        """The Polish company of the sponsorships the invitation is about.

        The company of the communication is the one of the contact when the
        contact has one, and staff may have assigned it to the other office."""
        self.ensure_one()
        companies = (
            self.env["recurring.contract"]
            .sudo()
            .search([("partner_id", "=", self.partner_id.id)])
            .company_id.filtered(lambda company: company._my2_is_polish())
        )
        return companies[:1] or self.company_id

    def _set_company_sender(self):
        res = super()._set_company_sender()
        config = self.env.ref(
            "my_compassion_poland.config_portal_invitation", raise_if_not_found=False
        )
        for job in self.filtered(lambda j: config and j.config_id == config):
            company = job._my2_invitation_company()
            if company.email:
                job.email_from = company.email_formatted
                job.reply_to = company.email
        return res
