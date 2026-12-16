from odoo import models


class ResCompany(models.Model):
    _inherit = "res.company"

    def _my2_is_polish(self):
        return self.country_id.code == "PL"

    def _my2_polish_website(self):
        """The MyCompassion website of a Polish company, else no website."""
        website = self.env["website"].sudo()
        if not self or not self._my2_is_polish():
            return website
        return website.search(
            [
                ("company_id", "=", self.id),
                ("is_my_compassion", "=", True),
                ("domain", "!=", False),
            ],
            limit=1,
        )
