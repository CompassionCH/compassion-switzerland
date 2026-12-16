from odoo import models


class CrmClaim(models.Model):
    _inherit = "crm.claim"

    def send_holiday_answer(self):
        """The Polish office answers with a Polish text, or not at all."""
        template = self.env.ref("crm_request.business_closed_email_template")
        requests = self
        if not template._my2_has_polish_text():
            requests = self.filtered(lambda r: not r.company_id._my2_is_polish())
        return super(CrmClaim, requests).send_holiday_answer()
