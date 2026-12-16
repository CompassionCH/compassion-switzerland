from odoo import models


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    def _get_specific_rendering_values(self, processing_values):
        """PostFinance leaves a payment draft until it answers, and Odoo only locks
        the cart of a pending one: set it pending at the redirect (T3763)."""
        res = super()._get_specific_rendering_values(processing_values)
        if (
            self.provider_code == "postfinance"
            and self.state == "draft"
            and self.provider_reference
            and self.sale_order_ids
        ):
            self._set_pending()
        return res
