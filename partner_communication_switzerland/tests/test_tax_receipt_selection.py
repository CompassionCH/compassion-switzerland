#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from datetime import date
from unittest.mock import patch

from odoo.tests import tagged

from odoo.addons.report_compassion.tests.common import DonationCase


@tagged("post_install", "-at_install")
class TestTaxReceiptSelection(DonationCase):
    """Donors selected for the tax receipts of last year."""

    def _is_selected(self):
        """Whether the yearly job prepares a receipt for the donor. The job
        reads the database directly: the donations are written to it first."""
        self.env.flush_all()
        partner_class = type(self.env["res.partner"])
        with patch.object(partner_class, "with_delay_sh", autospec=True) as delayed:
            self.env["res.partner"].generate_tax_receipts()
        return self.donor in delayed.call_args.args[0]

    def test_transfer_without_invoice_is_selected(self):
        self._transfer(date(date.today().year - 1, 4, 10), 70)
        self.assertTrue(self._is_selected())

    def test_paid_invoice_is_selected(self):
        year = date.today().year - 1
        self._transfer(date(year, 3, 10), 100, self._invoice(date(year, 3, 1), 100))
        self.assertTrue(self._is_selected())

    def test_part_payment_is_not_selected(self):
        year = date.today().year - 1
        self._transfer(date(year, 3, 10), 40, self._invoice(date(year, 3, 1), 100))
        self.assertFalse(self._is_selected())
