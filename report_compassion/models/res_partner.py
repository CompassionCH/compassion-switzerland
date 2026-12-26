##############################################################################
#
#    Copyright (C) 2017 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#    @author: Emanuel Cino <ecino@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from datetime import date, datetime

from babel.dates import format_date

from odoo import api, models
from odoo.osv import expression


class ResPartner(models.Model):
    """Add fields for retrieving values for communications."""

    _inherit = "res.partner"

    def get_receipt_text(self, year):
        """Formats the donation amount for the tax receipt."""
        return f"{self.get_receipt(year):,.2f}".replace(".00", ".-").replace(",", "'")

    def get_donations_intro(self):
        self.ensure_one()
        return self.env["ir.advanced.translation"].get(
            "Your donations in", plural=getattr(self, "plural", False)
        )

    def get_receipt(self, year):
        """
        Return the amount paid from the partner in the given year to the active
        company. The offices share the database, each with its own currency: their
        donations can't be added up. The company is in the domain as the receipts
        are printed as superuser, without the record rules.
        :param year: int: year of selection
        :return: float: total amount
        """
        try:
            self.ensure_one()
            year = int(year)
            start_date = date(year, 1, 1)
            end_date = date(year, 12, 31)
            product_domain = [
                "|",
                ("product_id.requires_thankyou", "=", True),
                ("product_id.default_code", "=", "SPN_BAL"),
            ]
            paid_invoices = [
                ("last_payment", ">=", start_date),
                ("last_payment", "<=", end_date),
                ("payment_state", "=", "paid"),
            ] + self._get_receipt_partner_domain("partner_id")
            # T3753: donations paid by bank transfer without any invoice are
            # posted journal entries, which have no payment state nor date.
            bank_entries = (
                [
                    ("move_id.move_type", "=", "entry"),
                    ("move_id.state", "=", "posted"),
                    ("date", ">=", start_date),
                    ("date", "<=", end_date),
                ]
                + self._get_receipt_partner_domain("move_id.partner_id")
                + self._get_bank_donation_domain()
            )
            lines = self.env["account.move.line"].search(
                expression.AND(
                    [
                        [("company_id", "=", self.env.company.id)],
                        expression.OR([paid_invoices, bank_entries]),
                        product_domain,
                    ]
                )
            )
            return sum(lines.mapped("credit")) - sum(lines.mapped("debit"))
        except (ValueError, TypeError, AttributeError):
            return 0.0

    @api.model
    def _get_bank_donation_domain(self):
        """Lines of a journal entry that are a donation received by bank
        transfer (credited to a product, from a bank statement line).

        Only the income accounts count: the bank line that settles an invoice
        holds its product too, on the receivable account, and the donation is
        already counted with the invoice."""
        return [
            ("account_id.account_type", "=", "income"),
            ("credit", ">", 0),
            ("product_id", "!=", False),
            ("statement_line_id", "!=", False),
        ]

    def _get_receipt_partner_domain(self, field):
        """Domain on the given partner field, matching the partner itself, the
        company (when self is an employee) or the employees (when self is a
        company), to obtain the same results when the tax receipt is computed
        from companies or employees."""
        return [
            "|",
            "|",
            (field, "=", self.id),
            (f"{field}.parent_id", "=", self.id),
            (f"{field}.child_ids", "=", self.id),
        ]

    @api.depends_context("lang", "company")
    def _compute_date_communication(self):
        """City and date displayed in the top right of a letter, for the city
        of the current company (Yverdon for Compassion Suisse)"""
        today = datetime.today()
        company = self.env.company
        city = company.commercial_city or company.city
        lang = self.env.context.get("lang") or self.env.lang
        for partner in self:
            date = format_date(today, format="long", locale=lang)
            formatted_date = f"le {date}" if "fr" in lang else date
            partner.date_communication = f"{city}, {formatted_date}"
