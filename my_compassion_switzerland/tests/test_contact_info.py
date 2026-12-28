##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo.tests import TransactionCase, tagged

LINES = {
    "en_US": ("+41 (0)31 552 21 25", "tel:+41315522125"),
    "fr_CH": ("+41 (0)24 434 21 24", "tel:+41244342124"),
    "de_DE": ("+41 (0)31 552 21 21", "tel:+41315522121"),
}
DONATION_TEMPLATES = (
    "my_compassion.GivingLimitsModalComponent",
    "my_compassion.DonationFormLimitsInfo",
)
HOURS = "(Mon, Tue, Thu, Fri: 9.00-14.00)"


@tagged("post_install", "-at_install")
class TestContactInfo(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create(
            {
                "name": "Office",
                "phone": "+48 533 000 000",
                "country_id": cls.env.ref("base.ch").id,
            }
        )

    def _render(self, template, lang="en_US"):
        values = {"res_company": self.company.with_context(lang=lang), "limits": []}
        return str(
            self.env["ir.qweb"].with_context(lang=lang)._render(template, values)
        )

    def test_phone_line_of_each_language(self):
        for lang, (phone, _link) in LINES.items():
            self.env["res.lang"]._activate_lang(lang)
            self.company.with_context(lang=lang).commercial_phone = phone
        for lang, (phone, link) in LINES.items():
            for template in DONATION_TEMPLATES:
                with self.subTest(lang=lang, template=template):
                    html = self._render(template, lang)
                    self.assertIn(phone, html)
                    self.assertIn(f'href="{link}"', html)

    def test_swiss_opening_hours(self):
        for template in DONATION_TEMPLATES:
            with self.subTest(template=template):
                self.assertIn(HOURS, self._render(template))

    def test_other_country(self):
        """Compassion Poland has its own phone and no Swiss opening hours."""
        self.company.country_id = self.env.ref("base.pl")
        for template in DONATION_TEMPLATES:
            with self.subTest(template=template):
                html = self._render(template)
                self.assertIn('href="tel:+48533000000"', html)
                self.assertNotIn(HOURS, html)
