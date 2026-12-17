from odoo import models


class ResCompany(models.Model):
    _inherit = "res.company"

    def _my2_is_polish(self):
        """Whether these are companies, all of them Polish."""
        # sudo: staff of the other office may have no access to the Polish company.
        return bool(self) and all(
            company.country_id.code == "PL" for company in self.sudo()
        )

    def _my2_polish_website(self):
        """The MyCompassion website of the Polish company, else no website."""
        website = self.env["website"].sudo()
        if not self._my2_is_polish():
            return website
        return website.search(
            [
                ("company_id", "in", self.ids),
                ("is_my_compassion", "=", True),
                ("domain", "!=", False),
            ],
            limit=1,
        )
