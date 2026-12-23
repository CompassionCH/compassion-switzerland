#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import Command
from odoo.tests import TransactionCase


class DonationCase(TransactionCase):
    """Donations paid by bank transfer, with and without an invoice, on own
    accounts, journals and product.

    The books of the company are opened first: Odoo moves an entry dated in a
    locked period after it, to another year. A hard lock cannot be lifted: the
    tests need a company without one in the periods they use."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        company.write(
            {
                "fiscalyear_lock_date": False,
                "sale_lock_date": False,
                "purchase_lock_date": False,
            }
        )
        cls.income, cls.receivable, cls.bank = (
            cls.env["account.account"].create(
                {
                    "name": f"Receipt test {account_type}",
                    "code": code,
                    "account_type": account_type,
                    "reconcile": account_type == "asset_receivable",
                    "company_ids": [Command.set(company.ids)],
                }
            )
            for code, account_type in (
                ("T3753I", "income"),
                ("T3753R", "asset_receivable"),
                ("T3753B", "asset_cash"),
            )
        )
        cls.sale_journal, cls.bank_journal = cls.env["account.journal"].create(
            [
                {
                    "name": "Receipt test sales",
                    "code": "T53S",
                    "type": "sale",
                    "company_id": company.id,
                    "default_account_id": cls.income.id,
                },
                {
                    "name": "Receipt test bank",
                    "code": "T53B",
                    "type": "bank",
                    "company_id": company.id,
                    "default_account_id": cls.bank.id,
                },
            ]
        )
        category = cls.env["product.category"].create({"name": "Receipt test"})
        cls.fund = cls.env["product.product"].create(
            {
                "name": "Receipt test fund",
                "categ_id": category.id,
                "requires_thankyou": True,
                "type": "service",
                "taxes_id": False,
            }
        )
        cls.donor = cls.env["res.partner"].create(
            {
                "name": "Receipt test donor",
                "property_account_receivable_id": cls.receivable.id,
            }
        )

    @classmethod
    def _invoice(cls, day, amount):
        invoice = cls.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": cls.donor.id,
                "journal_id": cls.sale_journal.id,
                "invoice_date": day,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": cls.fund.id,
                            "quantity": 1,
                            "price_unit": amount,
                            "account_id": cls.income.id,
                            "tax_ids": False,
                        }
                    )
                ],
            }
        )
        invoice.action_post()
        return invoice

    @classmethod
    def _transfer(cls, day, amount, invoice=None):
        """A bank transfer for the fund: a donation of its own, or the payment
        of the invoice, whose bank line holds the product too."""
        account = cls.receivable if invoice else cls.income
        statement_line = cls.env["account.bank.statement.line"].create(
            {
                "journal_id": cls.bank_journal.id,
                "date": day,
                "payment_ref": "Transfer",
                "partner_id": cls.donor.id,
                "amount": amount,
                "counterpart_account_id": account.id,
            }
        )
        line = statement_line.move_id.line_ids.filtered("credit")
        line.write({"product_id": cls.fund.id, "account_id": account.id})
        if invoice:
            due = invoice.line_ids.filtered(lambda li: li.account_id == cls.receivable)
            (line + due).reconcile()
        return line
