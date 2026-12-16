from odoo import models


class CrmClaim(models.Model):
    _inherit = "crm.claim"

    def send_holiday_answer(self):
        """The Polish office answers in Polish, from its own address, or not at
        all when the reply has no Polish text."""
        polish = self.filtered(lambda r: r.company_id._my2_is_polish())
        template = self.env.ref("crm_request.business_closed_email_template")
        if template._my2_has_polish_text():
            for request in polish:
                company = request.company_id
                values = {"email_to": request.email_from}
                if company.email:
                    values.update(
                        email_from=company.email_formatted, reply_to=company.email
                    )
                # The template is in the language of the request otherwise.
                template.with_context(template_preview_lang="pl_PL").send_mail(
                    request.id, force_send=True, email_values=values
                )
        return super(CrmClaim, self - polish).send_holiday_answer()
