##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import base64
from datetime import date
from unittest.mock import patch

from odoo import Command
from odoo.tests import TransactionCase, tagged

from ..wizards import print_tax_receipt
from .common import DonationCase


@tagged("post_install", "-at_install")
class TestTaxReceipt(TransactionCase):
    def _render(self, partner):
        data = {"doc_ids": partner.ids, "year": 2025, "lang": "en_US"}
        html, _ = self.env["ir.actions.report"]._render_qweb_html(
            "report_compassion.tax_receipt_report", partner.ids, data=data
        )
        return html.decode()

    def test_a_donor_without_company_is_signed_by_the_current_company(self):
        """A donor created by the website belongs to no company: the receipt
        is signed as for a donor of the current company."""
        company = self.env.company
        donor = self.env["res.partner"].create(
            {"name": "Anna Nowak", "lang": "en_US", "company_id": False}
        )
        director = company.official_signer_id
        expected = (
            director.user_id.signature_letter
            if director
            else company._get_signature_closing_line()
        )
        self.assertIn(expected, self._render(donor))

    def _paid_invoice(self, donor, company, amount):
        """An invoice of a company, with the accounts it needs. The state of the
        payment is written directly: it is set by the reconciliation."""
        env = self.env(context=dict(self.env.context, allowed_company_ids=company.ids))
        income, receivable = env["account.account"].create(
            [
                {
                    "name": f"Receipt test {account_type}",
                    "code": code,
                    "account_type": account_type,
                    "reconcile": account_type == "asset_receivable",
                    "company_ids": [Command.set(company.ids)],
                }
                for code, account_type in (
                    ("T3758I", "income"),
                    ("T3758R", "asset_receivable"),
                )
            ]
        )
        journal = env["account.journal"].create(
            {
                "name": "Receipt test",
                "code": "T58S",
                "type": "sale",
                "company_id": company.id,
                "default_account_id": income.id,
            }
        )
        donor.with_env(env).property_account_receivable_id = receivable
        product = env["product.product"].create(
            {"name": "Water", "requires_thankyou": True, "taxes_id": False}
        )
        invoice = env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": donor.id,
                "journal_id": journal.id,
                "invoice_date": date(2025, 5, 1),
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "price_unit": amount,
                            "account_id": income.id,
                            "tax_ids": False,
                        }
                    )
                ],
            }
        )
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE account_move_line SET payment_state = 'paid', last_payment = %s "
            "WHERE move_id = %s",
            [date(2025, 5, 1), invoice.id],
        )
        self.env.invalidate_all()

    def test_offices_are_not_added_up(self):
        """With two offices selected, the receipt is for the donations to the active
        one, also as superuser. Without any, there is nothing to certify."""
        ours = self.env.company
        currency = self.env["res.currency"].create({"name": "TZL", "symbol": "TZL"})
        theirs, other = self.env["res.company"].create(
            [
                {"name": "Other office", "currency_id": currency.id},
                {"name": "Third office", "currency_id": currency.id},
            ]
        )
        donor = self.env["res.partner"].create({"name": "Anna Nowak"})
        self._paid_invoice(donor, ours, 30)
        self._paid_invoice(donor, theirs, 100)
        for company, amount in ((ours, 30), (theirs, 100), (other, 0)):
            with self.subTest(company=company.name):
                companies = company + (ours + theirs + other - company)
                self.assertEqual(
                    donor.with_context(allowed_company_ids=companies.ids)
                    .sudo()
                    .get_receipt(2025),
                    amount,
                )


@tagged("post_install", "-at_install")
class TestTaxReceiptLanguage(TransactionCase):
    """T3627: a receipt is in the language of its donor when someone prints it
    from the backend, and in the language of the website on MyCompassion."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for lang in ("de_DE", "fr_CH"):
            cls.env["res.lang"]._activate_lang(lang)
        cls.german = cls.env["res.partner"].create(
            {"name": "Anna Keller", "lang": "de_DE"}
        )
        cls.french = cls.env["res.partner"].create(
            {"name": "Marie Dubois", "lang": "fr_CH"}
        )

    def _wizard(self, partners, **context):
        return (
            self.env["print.tax_receipt"]
            .with_context(lang="en_US", active_ids=partners.ids, **context)
            .create({"year": 2025})
        )

    def _download(self, wizard):
        # Reports are HTML in tests: join them instead of merging PDFs
        with patch(f"{print_tax_receipt.__name__}.merge_pdf", b"".join):
            wizard.get_report()
        return base64.b64decode(wizard.pdf_download).decode()

    def test_backend_print_is_in_the_donor_language(self):
        action = self._wizard(self.german).get_report()
        self.assertEqual(action["data"]["lang"], "de_DE")
        self.assertEqual(action["context"]["lang"], "de_DE")

    def test_several_donors_each_get_their_language(self):
        wizard = self._wizard(self.german + self.french)
        html = self._download(wizard)
        self.assertEqual(wizard.state, "pdf")
        self.assertIn("Spenden", html)
        self.assertIn("Vos dons", html)
        self.assertNotIn("Your donations", html)

    def test_mycompassion_uses_the_website_language(self):
        wizard = self._wizard(self.german, tax_receipt_lang="fr_CH")
        wizard.pdf = True
        html = self._download(wizard)
        self.assertIn("Vos dons", html)
        self.assertNotIn("Spenden", html)
        self.assertTrue(wizard.pdf_name.endswith("_2025.pdf"))


@tagged("post_install", "-at_install")
class TestLetterhead(TransactionCase):
    """A letter is printed on the letterhead of its company: the Swiss one
    for Compassion Suisse, the logo and address of the company otherwise."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.swiss = cls.env.company
        cls.swiss.write(
            {"country_id": cls.env.ref("base.ch").id, "commercial_city": "Yverdon"}
        )
        cls.polish = cls.env["res.company"].create(
            {
                "name": "Fundacja Compassion Polska",
                "country_id": cls.env.ref("base.pl").id,
                "street": "ul. Warszawska 40/2A",
                "zip": "40-008",
                "city": "Katowice",
                "email": "info@compassionpolska.pl",
                "website": "https://compassionpolska.pl",
                # A 1x1 PNG
                "logo": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4"
                "nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg==",
            }
        )
        cls.env.user.company_ids |= cls.polish

    def _render(self, partner):
        data = {"doc_ids": partner.ids, "year": 2025, "lang": "en_US"}
        html, _ = self.env["ir.actions.report"]._render_qweb_html(
            "report_compassion.tax_receipt_report", partner.ids, data=data
        )
        return html.decode()

    def _donor(self, company):
        return self.env["res.partner"].create(
            {"name": "Anna Nowak", "lang": "en_US", "company_id": company.id}
        )

    def test_polish_letter_has_the_polish_letterhead(self):
        html = self._render(self._donor(self.polish))
        self.assertIn("FUNDACJA COMPASSION POLSKA", html)
        self.assertIn("ul. Warszawska 40/2A, 40-008 Katowice", html)
        self.assertIn("info@compassionpolska.pl", html)
        self.assertIn(">compassionpolska.pl<", html)
        self.assertIn("data:image/png;base64,", html)
        # Its city, as its commercial city is not set
        self.assertIn("Katowice, ", html)
        self.assertNotIn("False, ", html)
        for swiss in ("Yverdon", "compassion.ch", "Swiss_logo", "P.P."):
            self.assertNotIn(swiss, html)

    def test_swiss_letter_keeps_the_swiss_letterhead(self):
        html = self._render(self._donor(self.swiss))
        self.assertIn("Swiss_logo_blue_wtagline_en.png", html)
        self.assertIn("Rue Galilée 3, 1400 Yverdon-les-Bains", html)
        self.assertIn("P.P.", html)
        self.assertIn("Yverdon, ", html)
        self.assertNotIn("Katowice", html)


@tagged("post_install", "-at_install")
class TestTaxReceiptAmount(DonationCase):
    """A donation paid by bank transfer counts once, with or without an
    invoice."""

    def test_transfer_that_pays_an_invoice_counts_once(self):
        invoice = self._invoice(date(2025, 3, 1), 100)
        line = self._transfer(date(2025, 3, 10), 100, invoice)
        self.assertEqual(invoice.payment_state, "paid")
        self.assertEqual(invoice.last_payment, date(2025, 3, 10))
        self.assertEqual(line.product_id, self.fund)
        self.assertEqual(self.donor.get_receipt(2025), 100)

    def test_transfer_without_invoice_counts(self):
        self._transfer(date(2025, 4, 10), 70)
        self.assertEqual(self.donor.get_receipt(2025), 70)
        self.assertEqual(self.donor.get_receipt(2024), 0)

    def test_both_kinds_of_transfer_add_up(self):
        invoice = self._invoice(date(2025, 3, 1), 100)
        self._transfer(date(2025, 3, 10), 100, invoice)
        self._transfer(date(2025, 4, 10), 70)
        self.assertEqual(self.donor.get_receipt(2025), 170)

    def test_part_payment_waits_for_the_invoice_to_be_paid(self):
        invoice = self._invoice(date(2025, 3, 1), 100)
        self._transfer(date(2025, 3, 10), 40, invoice)
        self.assertEqual(self.donor.get_receipt(2025), 0)
        self._transfer(date(2025, 5, 10), 60, invoice)
        self.assertEqual(self.donor.get_receipt(2025), 100)
