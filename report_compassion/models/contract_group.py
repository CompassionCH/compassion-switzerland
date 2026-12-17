##############################################################################
#
#    Copyright (C) 2015 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#    @author: Emanuel Cino <ecino@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import logging
from datetime import datetime

from babel.dates import format_date
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError

logger = logging.getLogger(__name__)


class ContractGroup(models.Model):
    _inherit = ["recurring.contract.group", "translatable.model"]
    _name = "recurring.contract.group"

    def get_months(self, months, sponsorships):
        """
        Given the list of months to print,
        returns the list of months grouped by the frequency payment
        of the contract group and only containing unpaid sponsorships.
        :param months: list of dates (date, datetime or string)
        :param sponsorships: recordset of included sponsorships
        :return: list of dates grouped in string format
        """
        self.ensure_one()
        freq = self.advance_billing_months
        payment_mode = self.with_context(lang="en_US").payment_mode_id
        # Take first open invoice or next_invoice_date
        open_invoice = min(i for i in sponsorships.mapped("first_open_invoice") if i)
        if open_invoice:
            first_invoice_date = open_invoice.replace(day=1)
        else:
            raise UserError(_("No open invoice found !"))

        for i, month in enumerate(months):
            if isinstance(month, str):
                months[i] = fields.Date.from_string(month)
            if isinstance(month, datetime):
                months[i] = month.date()

        # Next year's invoices exist before the slip period moves on (15 Dec).
        if first_invoice_date > months[-1]:
            if "Permanent" in (payment_mode.name or ""):
                return [fields.Date.to_string(first_invoice_date)]
            return []

        # Only keep unpaid months
        valid_months = [
            fields.Date.to_string(month)
            for month in months
            if month >= first_invoice_date
        ]
        if "Permanent" in payment_mode.name:
            return valid_months[:1]
        if freq == 1:
            return valid_months
        else:
            # Group months
            result = list()
            count = 1
            month_start = ""
            month = ""
            for month in valid_months:
                if not month_start:
                    month_start = month
                if count < freq:
                    count += 1
                else:
                    result.append(month_start + " - " + month)
                    month_start = ""
                    count = 1
            if not result and valid_months:
                result.append(month_start + " - " + month)
            return result

    def get_communication(self, start, stop, sponsorships, plain=False):
        """
        Get the communication to print on the payment slip for sponsorship
        :param start: the month start for which we print the payment slip (string)
        :param stop: the month stop for which we print the payment slip (string)
        :param sponsorships: recordset of sponsorships for which to print the
                             payment slips
        :param plain: return a single-line, comma-separated plain string
        instead of a <br/>-separated Markup, for contexts that can't render
        real HTML - built directly from the unescaped parts.
        :return: string of the communication
        """
        self.ensure_one()
        payment_mode = self.with_context(lang="en_US").payment_mode_id
        amount = self.get_amount(start, stop, sponsorships)
        valid = sponsorships
        number_sponsorship = len(sponsorships)
        date_start = fields.Date.to_date(start)
        date_stop = fields.Date.to_date(stop)
        vals = {
            "amount": f"CHF {amount:.0f}",
            "subject": _("for") + " ",
            "date": "",
        }
        locale = self.env.context.get("lang") or self.partner_id.lang
        if start and stop:
            start_date = format_date(date_start, format="MMMM yyyy", locale=locale)
            stop_date = format_date(date_stop, format="MMMM yyyy", locale=locale)
            if start == stop:
                vals["date"] = start_date
            else:
                vals["date"] = f"{start_date} - {stop_date}"
        if "Permanent" in payment_mode.name:
            vals["payment_type"] = _("ISR for standing order")
            vals["date"] = ""
        else:
            vals["payment_type"] = (
                _("ISR")
                + " "
                + self.contract_ids[0].with_context(lang=locale).group_freq
            )
        if number_sponsorship > 1:
            vals["subject"] += str(number_sponsorship) + " " + _("sponsorships")
        elif number_sponsorship and valid.child_id:
            vals["subject"] = (
                valid.child_id.preferred_name + f" ({valid.child_id.local_id})"
            )
        elif number_sponsorship and not valid.child_id and valid.display_name:
            # The sponsorship balance line is an internal adjustment of the
            # amount: it is paid but not named on the slip.
            products = (
                valid.mapped("contract_line_ids.product_id")
                .filtered(lambda p: p.default_code != "SPN_BAL")
                .with_context(lang=locale)
            )
            # A survival sponsorship is named alone: the fund lines added to it
            # are part of its amount, not a purpose of their own.
            products = products.filtered("survival_sponsorship_sale") or products
            # Different products can share a label (the field office variants
            # of the survival sponsorship): each label is printed once.
            labels = [product._get_payment_slip_label() for product in products]
            vals["subject"] = ", ".join(dict.fromkeys(labels))

        sep = ", " if plain else Markup("<br/>")
        return sep.join(
            [
                f"{vals['payment_type']} {vals['amount']}",
                f"{vals['subject']}",
                f"{vals['date']}",
            ]
        )

    @api.model
    def get_company_qrr_account(self):
        """
        Utility to find the bvr account of the company.

        Looks for a bank account with a `l10n_ch_qr_iban` set, on the company
        of the records first, then on the current company, and finally on any
        other company.

        :return: the company bank account to print on the payment slip
        :raise UserError: when no company has a QR-IBAN bank account
        """
        companies = (
            self.mapped("company_id")
            | self.env.company
            | self.env["res.company"].search([])
        )
        for company in companies:
            account = company.bank_ids.filtered("l10n_ch_qr_iban")[:1]
            if account:
                return account
        raise UserError(
            _(
                "No bank account with a QR-IBAN was found for %(company)s. "
                "Please set the QR-IBAN on the bank account of the company "
                "in order to print payment slips.",
                company=(companies[:1] or self.env.company).display_name,
            )
        )

    def get_amount(self, start, stop, sponsorships):
        self.ensure_one()
        amount = sum(sponsorships.mapped("total_amount"))
        months = (
            (int(stop.split("-")[0]) - int(start.split("-")[0])) * 12
            + int(stop.split("-")[1])
            - int(start.split("-")[1])
            + 1
        )
        payment_mode = self.with_context(lang="en_US").payment_mode_id
        if "Permanent" in payment_mode.name:
            months = self.advance_billing_months
        return amount * months
