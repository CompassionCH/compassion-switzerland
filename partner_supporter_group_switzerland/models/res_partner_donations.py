#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from collections import Counter, defaultdict
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import _, fields, models
from odoo.exceptions import AccessError
from odoo.osv import expression
from odoo.tools import format_amount, format_date

from .res_partner import (
    ACTIVE_SPONSORSHIP_STATES,
    OVERVIEW_COMMUNITIES_TYPE,
    OVERVIEW_SURVIVAL_TYPE,
)

GIVING_KINDS = ("sponsorships", "gifts", "once", "regular")
GIVING_REGULAR_TYPES = ("O", "G")
GIVING_FOLDED_KINDS = ("sponsorships", "regular")
GIVEN_FIELDS = (
    "date",
    "last_payment",
    "payment_state",
    "balance",
    "partner_id",
    "move_id",
    "contract_id",
    "product_id",
)
DONATION_YEARS = 5
DONATION_ENTRIES = 50
DONATION_CAUSES = 4
DONATION_USUAL_YEARS = 3
DONATION_PAYMENT_GROUPS = 5
DONATION_PAYMENT_NAMES = 4
DONATION_INVOICES = 6
DONATION_LINKED_PARTNERS = 5
MAJOR_DONOR_AMOUNT = 5000
MAJOR_DONOR_YEARS = 3
TAX_RECEIPT_RULE = "partner_communication_switzerland.tax_receipt_config"


class ResPartner(models.Model):
    """Donations context of the partner form (roadmap D8.11): what the partner
    gives, how it pays, and what is stuck.

    Everyone who may open the partner sees it, so the accounting is read as
    superuser: only what these methods return is shown. The lists behind the
    links keep their own rights."""

    _inherit = "res.partner"  # pylint: disable=consider-merging-classes-inherited

    ##########################################################################
    #                              MONEY GIVEN                               #
    ##########################################################################

    def _given_domain(self, since=None, until=None):
        """Money received from these partners, from a day (included) to
        another (left out): the income lines of the paid invoices, on the day
        of the payment, and the ones booked from the bank without an invoice.

        Same donations as the tax receipt (report_compassion), on the income
        accounts only: the bank line that settles an invoice also holds the
        product, and would count the donation a second time.

        The state is the one of the line, not of the invoice: beside the
        other condition, PostgreSQL would read all the paid invoices. The
        company is the one of the journal: with the one of the line, it reads
        the index of all the lines of the company."""
        paid = [("payment_state", "=", "paid"), ("last_payment", "!=", False)]
        booked = [("credit", ">", 0), ("statement_line_id", "!=", False)]
        for field, domain in (("last_payment", paid), ("date", booked)):
            if since:
                domain.append((field, ">=", since))
            if until:
                domain.append((field, "<", until))
        return expression.AND(
            [
                [
                    ("partner_id", "in", self.ids),
                    ("journal_id.company_id", "in", self.env.companies.ids),
                    ("account_id.account_type", "=", "income"),
                    ("parent_state", "=", "posted"),
                    "|",
                    ("product_id.requires_thankyou", "=", True),
                    ("product_id.default_code", "=", "SPN_BAL"),
                ],
                expression.OR([paid, booked]),
            ]
        )

    def _given_lines(self, since=None, until=None):
        return (
            self.env["account.move.line"]
            .sudo()
            .search_fetch(
                self._given_domain(since, until), GIVEN_FIELDS, order="id desc"
            )
        )

    @staticmethod
    def _given_date(line):
        """The day the money of a line was received."""
        if line.payment_state == "paid" and line.last_payment:
            return line.last_payment
        return line.date

    def _given_amount(self, lines):
        """Amount of the lines, never -0.0."""
        currency = self.env.company.currency_id
        return currency.round(-sum(lines.mapped("balance"))) or 0.0

    def _given_label(self, amount):
        return format_amount(self.env, amount, self.env.company.currency_id)

    def _given_summary(self):
        """Everything these partners ever gave: {total, first, last}, the days
        are False when they never gave."""
        groups = (
            self.env["account.move.line"]
            .sudo()
            ._read_group(
                self._given_domain(),
                groupby=["payment_state"],
                aggregates=[
                    "balance:sum",
                    "last_payment:min",
                    "last_payment:max",
                    "date:min",
                    "date:max",
                ],
            )
        )
        first, last, total = [], [], 0.0
        for state, balance, paid_min, paid_max, date_min, date_max in groups:
            paid = state == "paid" and paid_min
            first.append(paid_min if paid else date_min)
            last.append(paid_max if paid else date_max)
            total -= balance
        return {
            "total": self.env.company.currency_id.round(total) or 0.0,
            "first": min(first, default=False),
            "last": max(last, default=False),
        }

    def _giving_kind_labels(self):
        return {
            "sponsorships": _("Sponsorships"),
            "gifts": _("Gifts to children"),
            "once": _("One-time donations"),
            "regular": _("Regular donations"),
        }

    def _giving_by_kind(self, lines):
        """The lines of each kind of giving, only the kinds with a line, in the
        order they show. A gift to a child is known by its product, the others
        by their contract: the general fund share of a sponsorship belongs to
        the sponsorship."""
        gifts = self.env.ref("sponsorship_compassion.product_category_gift").sudo()

        def kind(line):
            path = line.product_id.categ_id.parent_path or ""
            if path.startswith(gifts.parent_path):
                return "gifts"
            if not line.contract_id:
                return "once"
            if line.contract_id.type in GIVING_REGULAR_TYPES:
                return "regular"
            return "sponsorships"

        groups = lines.grouped(kind)
        return {key: groups[key] for key in GIVING_KINDS if key in groups}

    def _giving_parts(self, lines):
        """Amount of each kind of giving, for a bar and its legend."""
        labels = self._giving_kind_labels()
        parts = []
        for kind, kind_lines in self._giving_by_kind(lines).items():
            amount = self._given_amount(kind_lines)
            parts.append(
                {
                    "key": kind,
                    "label": labels[kind],
                    "amount": amount,
                    "amount_label": self._given_label(amount),
                }
            )
        return parts

    def _giving_year_ago(self):
        return fields.Date.context_today(self) - relativedelta(years=1)

    def _giving_last_year(self, lines):
        """Amount of the last 12 months and its trend in percent, False
        without a donation in the year before. The lines cover both years."""
        year_ago = self._giving_year_ago()
        start = year_ago - relativedelta(years=1)
        amount = self._given_amount(
            lines.filtered(lambda line: self._given_date(line) >= year_ago)
        )
        before = self._given_amount(
            lines.filtered(lambda line: start <= self._given_date(line) < year_ago)
        )
        return {
            "amount": amount,
            "trend": round(100 * (amount - before) / before) if before > 0 else False,
        }

    def _major_donor(self, lines=None):
        """The most recent of the last three calendar years with enough
        one-time donations, or False. Without the lines of the donations, they
        are read."""
        this_year = fields.Date.context_today(self).year
        first_year = this_year - MAJOR_DONOR_YEARS + 1
        if lines is None:
            lines = self._sponsorship_partners()._given_lines(date(first_year, 1, 1))
        once = self._giving_by_kind(lines).get("once", lines.browse())
        years = once.grouped(lambda line: self._given_date(line).year)
        for year in range(this_year, first_year - 1, -1):
            amount = self._given_amount(years.get(year, lines.browse()))
            if amount >= MAJOR_DONOR_AMOUNT:
                return {"year": year, "amount": self._given_label(amount)}
        return False

    ##########################################################################
    #                                CONTEXT                                 #
    ##########################################################################

    def _context_donations(self):
        """Data of the donations context. The parts that come from other
        partners and from the opportunities keep the rights of the user: one
        it may not read doesn't hide the others."""
        today = fields.Date.context_today(self)
        partners = self._sponsorship_partners()
        lines = partners._given_lines(date(today.year - DONATION_YEARS + 1, 1, 1))
        summary = partners._given_summary()
        data = {
            "major": self._major_donor(lines),
            "years": self._donation_years(lines, summary),
            "last": self._donation_last(partners, summary),
            "once": self._donation_once(lines),
            "payment": self._donation_payment(),
            "invoices": self._donation_invoices(),
            "can_open_donations": self._can_open_donations(),
            "can_open_invoices": self.env["account.move"].has_access("read"),
            "can_open_thanks": self.env["partner.communication.job"].has_access("read"),
            "can_print_receipt": self.env["print.tax_receipt"].has_access("create"),
            "can_print_slip": self.env["print.sponsorship.bvr"].has_access("create"),
        }
        selected = max((self._given_date(line).year for line in lines), default=False)
        data["donations"] = selected and self._donation_year(
            selected,
            lines.filtered(lambda line: self._given_date(line).year == selected),
        )
        for name, method in (
            ("around", self._donation_around),
            ("relationship", self._involvement_relationship),
            ("group", self._donation_group),
        ):
            try:
                data[name] = method()
            except AccessError:
                data[name] = {"no_access": True}
        data["figures"] = self._donation_figures(lines, summary, data)
        return data

    def _can_open_donations(self):
        return self.env["account.move.line"].has_access("read")

    def _donation_figures(self, lines, summary, data):
        """Key figures. What is overdue takes the place of the one-time
        donations. A partner who gave nothing for a year has no figure on what
        it gave: one line says when it last did."""
        figures = []
        opens = data["can_open_donations"] and "action_view_received_donations"
        if not data["last"] and summary["last"]:
            last_year = self._giving_last_year(lines)
            figures.append(
                {
                    **self._involvement_figure(
                        "given",
                        _("Given, last 12 months"),
                        self._given_label(last_year["amount"]),
                        "",
                        opens,
                    ),
                    "trend": last_year["trend"],
                }
            )
        figures.append(self._donation_regular_figure(data["payment"]))
        figures.append(
            self._donation_overdue_figure(data["invoices"], data["can_open_invoices"])
            or self._donation_once_figure(lines, data["can_open_donations"])
        )
        if not data["last"] and summary["last"]:
            figures.append(
                self._involvement_figure(
                    "total",
                    _("Given in total"),
                    self._given_label(summary["total"]),
                    _("from %s on", summary["first"].year),
                    opens,
                )
            )
        return [figure for figure in figures if figure]

    def _donation_regular_figure(self, payment):
        """What the running contracts are worth a month."""
        if not payment["monthly"]:
            return False
        details = []
        if payment["sponsorships"]:
            details.append(_("%s sponsorship(s)", payment["sponsorships"]))
        if payment["regular"]:
            details.append(_("%s regular donation(s)", payment["regular"]))
        return self._involvement_figure(
            "regular",
            _("Regular giving"),
            self._given_label(payment["monthly"]),
            _("a month · %s", ", ".join(details)),
            False,
        )

    def _donation_overdue_figure(self, invoices, can_open):
        if not invoices:
            return False
        overdue = invoices["overdue"]
        return {
            **self._involvement_figure(
                "overdue",
                _("Overdue"),
                overdue["amount_label"],
                _(
                    "%(count)s invoice(s), since %(date)s",
                    count=overdue["count"],
                    date=overdue["since"],
                ),
                can_open and "action_view_open_invoices",
            ),
            "danger": True,
        }

    def _donation_once_figure(self, lines, can_open):
        """The one-time donations of the last 12 months, for a partner who made
        one in the years shown."""
        once = self._giving_by_kind(lines).get("once")
        if not once:
            return False
        year_ago = self._giving_year_ago()
        recent = once.filtered(lambda line: self._given_date(line) >= year_ago)
        last = format_date(self.env, max(map(self._given_date, once)))
        return self._involvement_figure(
            "once",
            _("One-time donations, 12 months"),
            self._given_label(self._given_amount(recent)),
            _(
                "%(count)s donation(s), the last on %(date)s",
                count=len(self._donation_groups(recent)),
                date=last,
            )
            if recent
            else _("the last on %s", last),
            can_open and "action_view_one_time_donations",
        )

    ##########################################################################
    #                            GIVEN PER YEAR                              #
    ##########################################################################

    def _donation_years(self, lines, summary):
        """What was given in each of the last calendar years, by kind, with the
        tax receipt of the year, then the years before in one line."""
        if not summary["first"]:
            return {"lines": [], "kinds": [], "earlier": False}
        this_year = fields.Date.context_today(self).year
        first_shown = this_year - DONATION_YEARS + 1
        first_given = summary["first"].year
        by_year = lines.grouped(lambda line: self._given_date(line).year)
        receipts = self._donation_receipts()
        years = []
        for year in range(this_year, max(first_shown, first_given) - 1, -1):
            year_lines = by_year.get(year, lines.browse())
            amount = self._given_amount(year_lines)
            years.append(
                {
                    "year": year,
                    "current": year == this_year,
                    "parts": self._giving_parts(year_lines),
                    "amount": amount,
                    "amount_label": self._given_label(amount),
                    "receipt": receipts.get(year)
                    or (amount > 0 and self._donation_receipt_to_come(year))
                    or "",
                }
            )
        labels = self._giving_kind_labels()
        return {
            "lines": years,
            "kinds": [
                {"key": kind, "label": labels[kind]}
                for kind in self._giving_by_kind(lines)
            ],
            "earlier": first_given < first_shown
            and {
                "label": str(first_given)
                if first_given == first_shown - 1
                else f"{first_given} – {first_shown - 1}",
                "amount_label": self._given_label(
                    summary["total"] - self._given_amount(lines)
                ),
            },
        }

    def _donation_send_mode(self, send_mode):
        return {
            "digital": _("by e-mail"),
            "physical": _("by post"),
            "both": _("by e-mail and by post"),
            "sms": _("by SMS"),
        }.get(send_mode, "")

    def _donation_receipts(self):
        """What became of the tax receipt of each year: {year: text}. A receipt
        made again replaces the one before."""
        jobs = (
            self.env["partner.communication.job"]
            .sudo()
            .search(
                [
                    ("config_id", "=", self.env.ref(TAX_RECEIPT_RULE).id),
                    ("partner_id", "=", self.id),
                    ("state", "!=", "cancel"),
                ],
                order="date, id",
            )
        )
        receipts = {}
        for job in jobs:
            if job.state == "done":
                text = ", ".join(
                    part
                    for part in (
                        _("sent on %s", self._followup_date(job.sent_date)),
                        self._donation_send_mode(job.send_mode),
                    )
                    if part
                )
            elif job.state == "failure":
                text = _("sending failed")
            else:
                text = _("waiting to be sent")
            receipts[job._tax_receipt_year()] = text
        return receipts

    def _donation_receipt_to_come(self, year):
        """The receipts of a year are sent in January of the next one."""
        if date(year + 1, 2, 1) <= fields.Date.context_today(self):
            return ""
        if self.tax_certificate == "no":
            return _("not wanted")
        return _("to come in January %s", year + 1)

    def _donation_last(self, partners, summary):
        """The last donation of a partner who gave nothing for a year."""
        last = summary["last"]
        if not last or last >= self._giving_year_ago():
            return False
        lines = partners._given_lines(last, last + relativedelta(days=1))
        kind, kind_lines = next(iter(self._giving_by_kind(lines).items()))
        return {
            "date": format_date(self.env, last),
            "amount": self._given_label(self._given_amount(lines)),
            "name": self._donation_name(kind, kind_lines[0]),
            "total": self._given_label(summary["total"]),
            "since": summary["first"].year,
        }

    ##########################################################################
    #                          DONATIONS OF A YEAR                           #
    ##########################################################################

    def get_partner_donations(self, year):
        """The donations of one calendar year, for the list of the donations
        context."""
        self.ensure_one()
        self.check_access("read")
        year = int(year)
        lines = self._sponsorship_partners()._given_lines(
            date(year, 1, 1), date(year + 1, 1, 1)
        )
        return self._donation_year(year, lines)

    def _donation_groups(self, lines):
        """The lines of each donation: one payment for one product. A payment
        may be for several funds."""
        return lines.grouped(
            lambda line: (line.move_id, line.product_id, line.contract_id)
        )

    def _donation_year(self, year, lines):
        """The donations of a year, the most recent first. The payments of a
        contract fold into one entry, after the others."""
        labels = self._giving_kind_labels()
        kinds, entries = [], []
        for kind, kind_lines in self._giving_by_kind(lines).items():
            if kind in GIVING_FOLDED_KINDS:
                found = self._donation_contract_entries(kind, kind_lines)
            else:
                found = self._donation_entries(kind, kind_lines)
            kinds.append({"key": kind, "label": labels[kind], "count": len(found)})
            entries += found[:DONATION_ENTRIES]
        entries.sort(key=lambda entry: entry["day"], reverse=True)
        return {"year": year, "kinds": kinds, "entries": entries}

    def _donation_entries(self, kind, lines):
        """The gifts to children or one-time donations, the most recent
        first."""
        return [
            self._donation_entry(kind, donation)
            for donation in sorted(
                self._donation_groups(lines).values(),
                key=lambda group: (self._given_date(group[0]), group[0].id),
                reverse=True,
            )
        ]

    def _donation_contract_entries(self, kind, lines):
        """The contracts paid, the largest first."""
        return sorted(
            (
                self._donation_contract_entry(kind, contract, contract_lines)
                for contract, contract_lines in lines.grouped("contract_id").items()
            ),
            key=lambda entry: entry["amount"],
            reverse=True,
        )

    def _donation_entry(self, kind, lines):
        """One gift to a child or one-time donation, with its thank-you."""
        line = lines[0]
        amount = self._given_amount(lines)
        day = self._given_date(line)
        return {
            "key": f"{kind}-{line.id}",
            "kind": kind,
            "day": fields.Date.to_string(day),
            "date": format_date(self.env, day),
            "name": self._donation_name(kind, line),
            "detail": self._donation_detail(line),
            "amount": amount,
            "amount_label": self._given_label(amount),
            "move_id": line.move_id.id,
            "payments": [],
            "thanks": self._donation_thanks(line.move_id),
        }

    def _donation_contract_entry(self, kind, contract, lines):
        """The payments of a contract in a year: one entry, that opens to
        them."""
        payments = sorted(
            lines.grouped("move_id").items(),
            key=lambda item: (self._given_date(item[1][0]), item[0].id),
            reverse=True,
        )
        amount = self._given_amount(lines)
        return {
            "key": f"{kind}-{contract.id}",
            "kind": kind,
            "day": "",
            "date": _("%s payment(s)", len(payments)),
            "name": self._donation_name(kind, lines[0]),
            "detail": self._donation_detail(payments[0][1][0]),
            "amount": amount,
            "amount_label": self._given_label(amount),
            "move_id": False,
            "payments": [
                {
                    "move_id": move.id,
                    "date": format_date(self.env, self._given_date(paid[0])),
                    "amount_label": self._given_label(self._given_amount(paid)),
                }
                for move, paid in payments
            ],
            "thanks": False,
        }

    def _donation_programme_name(self, contract):
        """What a contract without a child is for."""
        if contract.type not in (OVERVIEW_SURVIVAL_TYPE, OVERVIEW_COMMUNITIES_TYPE):
            return ", ".join(contract.contract_line_ids.product_id.mapped("name"))
        programme = self._sponsorship_programme(contract)
        project = programme["project"]
        place = project["code"] if project else programme["country"]
        name = (
            _("Compassion Communities")
            if programme["communities"]
            else _("Survival sponsorship")
        )
        return f"{name} ({place})" if place else name

    def _donation_name(self, kind, line):
        contract = line.contract_id
        product = line.product_id.name or line.name or ""
        child = self._overview_child_name(contract.child_id)
        if kind == "gifts" and child:
            return _("%(gift)s for %(child)s", gift=product, child=child)
        if kind == "sponsorships" and child:
            return _("Sponsorship of %s", child)
        if kind in GIVING_FOLDED_KINDS:
            return self._donation_programme_name(contract) or product
        return product

    def _donation_detail(self, line):
        """Where a donation comes from, how it was paid and by whom."""
        move = line.move_id
        parts = [line.event_id.name]
        if not line.event_id and "campaign_id" in move._fields:
            parts.append(move.campaign_id.title or move.campaign_id.name)
        if line.user_id and line.user_id != line.partner_id:
            parts.append(_("for %s", line.user_id.name))
        parts.append(
            _("bank transfer") if line.statement_line_id else move.payment_mode_id.name
        )
        if line.partner_id != self:
            parts.append(_("paid by %s", line.partner_id.name))
        return " · ".join(part for part in parts if part)

    def _donation_thanks(self, move):
        """What became of the thank-you of a donation, in plain words."""
        job = move.communication_id
        result = {"id": job.id, "date": "", "mode": ""}
        if job.state == "done":
            mode = self._donation_send_mode(job.send_mode)
            opened = job.email_id.mail_tracking_ids[:1].state == "opened"
            return {
                **result,
                "state": "done",
                "date": self._followup_date(job.sent_date),
                "mode": _("%s, opened", mode) if opened and mode else mode,
            }
        if job.state in ("pending", "processing"):
            date_waiting = self._followup_date(job.date)
            return {**result, "state": "waiting", "date": date_waiting}
        if job.state == "failure":
            return {**result, "state": "failed"}
        unwanted = (
            move.avoid_thankyou_letter or move.partner_id.thankyou_preference == "none"
        )
        return {**result, "id": False, "state": "unwanted" if unwanted else "none"}

    ##########################################################################
    #                          ONE-TIME DONATIONS                            #
    ##########################################################################

    def _donation_once(self, lines):
        """The one-time donations of the years shown at a glance, from two
        donations on."""
        once = self._giving_by_kind(lines).get("once", lines.browse())
        donations = self._donation_groups(once)
        if len(donations) < 2:
            return False
        causes = sorted(
            (
                (product.name or "", self._given_amount(product_lines))
                for product, product_lines in once.grouped("product_id").items()
            ),
            key=lambda cause: cause[1],
            reverse=True,
        )
        others = sum(amount for _name, amount in causes[DONATION_CAUSES:])
        causes = causes[:DONATION_CAUSES]
        if others:
            causes.append((_("Other causes"), others))
        largest = max(donations.values(), key=self._given_amount)
        return {
            "since": min(map(self._given_date, once)).year,
            "causes": [
                {
                    "name": name,
                    "amount": amount,
                    "amount_label": self._given_label(amount),
                }
                for name, amount in causes
                if amount > 0
            ],
            "largest": {
                "amount": self._given_label(self._given_amount(largest)),
                "name": largest[0].product_id.name or "",
                "date": format_date(self.env, self._given_date(largest[0])),
            },
            "usual": self._donation_usual_month(once),
        }

    def _donation_usual_month(self, lines):
        """The month the partner gives in, year after year."""
        days = {self._given_date(line) for line in lines}
        years = Counter(month for _year, month in {(d.year, d.month) for d in days})
        month, count = max(years.items(), key=lambda item: (item[1], item[0]))
        if count < DONATION_USUAL_YEARS:
            return False
        return {
            "month": format_date(self.env, date(2000, month, 1), date_format="MMMM"),
            "count": count,
            "years": DONATION_YEARS,
        }

    ##########################################################################
    #                             HOW THEY PAY                               #
    ##########################################################################

    def _donation_running_contracts(self, groups):
        return groups.contract_ids.filtered(
            lambda contract: contract.state in ACTIVE_SPONSORSHIP_STATES
        )

    def _donation_payment(self):
        """How the partners pay their running contracts, by payment group: what
        is late first, then what is suspended, then the largest."""
        groups = (
            self.env["recurring.contract.group"]
            .sudo()
            .search(
                [
                    ("partner_id", "in", self._sponsorship_partners().ids),
                    ("contract_ids.state", "in", ACTIVE_SPONSORSHIP_STATES),
                ]
            )
        )
        contracts = self._donation_running_contracts(groups)
        paid_until = self.sudo()._sponsorship_paid_until(contracts)
        late = self._donation_late_months(contracts)
        lines = [
            self._donation_payment_group(group, paid_until, late.get(group, 0))
            for group in groups
        ]
        lines.sort(
            key=lambda line: (
                not line["late"],
                not line["suspended"],
                -line["amount"],
            )
        )
        charged = contracts.filtered("total_amount")
        regular = charged.filtered(lambda c: c.type in GIVING_REGULAR_TYPES)
        return {
            "lines": lines[:DONATION_PAYMENT_GROUPS],
            "more": max(len(lines) - DONATION_PAYMENT_GROUPS, 0),
            "contract_ids": contracts.ids,
            "monthly": sum(charged.mapped("total_amount")),
            "sponsorships": len(charged - regular),
            "regular": len(regular),
        }

    def _donation_late_months(self, contracts):
        """Months overdue of each payment group, gifts left out."""
        invoice_lines = (
            self.env["account.move.line"]
            .sudo()
            .search(
                [
                    ("contract_id", "in", contracts.ids),
                    ("move_id.invoice_category", "!=", "gift"),
                ]
                + self._overdue_invoice_domain("move_id.")
            )
        )
        months = defaultdict(set)
        for line in invoice_lines:
            due = line.move_id.invoice_date_due
            months[line.contract_id.group_id].add((due.year, due.month))
        return {group: len(late) for group, late in months.items()}

    def _donation_payment_group(self, group, paid_until, late):
        """One payment group. Its contracts are worth their total each month:
        "Generate every" only says how the invoices are made ahead."""
        contracts = self._donation_running_contracts(group)
        amount = sum(contracts.mapped("total_amount"))
        names = [
            self._overview_child_name(contract.child_id)
            or self._donation_programme_name(contract)
            for contract in contracts
        ]
        names = [name for name in names if name]
        until = [paid_until[c.id] for c in contracts if paid_until.get(c.id)]
        today = fields.Date.context_today(self)
        suspended = group.invoice_suspended_until
        debit = group.payment_mode_id.payment_method_id.mandate_required
        return {
            "id": group.id,
            "mode": group.payment_mode_id.name or _("No payment mode"),
            "amount": amount,
            "amount_label": self._given_label(amount),
            "names": ", ".join(names[:DONATION_PAYMENT_NAMES]),
            "more_names": max(len(names) - DONATION_PAYMENT_NAMES, 0),
            "payer": group.partner_id.name if group.partner_id != self else "",
            "reference": "" if debit else group.bvr_reference or "",
            "mandate": debit and self._donation_mandate(group.partner_id),
            "until": self._sponsorship_month(min(until, default=False)),
            "late": late,
            "suspended": format_date(self.env, suspended)
            if suspended and suspended > today
            else "",
        }

    def _donation_mandate(self, partner):
        """The mandate the invoices of a direct debit take, without the
        account number: only its end shows."""
        mandate = (
            self.env["account.banking.mandate"]
            .sudo()
            .search([("partner_id", "=", partner.id), ("state", "=", "valid")], limit=1)
        )
        account = mandate.partner_bank_id.sanitized_acc_number or ""
        return {
            "valid": bool(mandate),
            "since": format_date(self.env, mandate.signature_date)
            if mandate.signature_date
            else "",
            "account": account[-4:],
        }

    ##########################################################################
    #                             OPEN INVOICES                              #
    ##########################################################################

    def _donation_open_invoice_domain(self):
        return [
            ("partner_id", "in", self._sponsorship_partners().ids),
            ("company_id", "in", self.env.companies.ids),
            ("move_type", "=", "out_invoice"),
            ("state", "=", "posted"),
            ("payment_state", "in", ("not_paid", "partial")),
        ]

    def _donation_invoices(self):
        """The invoices to pay, only when one is overdue: nearly everyone has
        an open one, billed ahead."""
        invoices = (
            self.env["account.move"]
            .sudo()
            .search(self._donation_open_invoice_domain(), order="invoice_date_due, id")
        )
        overdue = invoices.filtered_domain(self._overdue_invoice_domain())
        if not overdue:
            return False
        today = fields.Date.context_today(self)
        ahead = invoices.filtered(
            lambda invoice: invoice.invoice_date_due
            and invoice.invoice_date_due > today
        )
        due = invoices - ahead
        return {
            "overdue": {
                "count": len(overdue),
                "amount_label": self._given_label(
                    sum(overdue.mapped("amount_residual"))
                ),
                "since": format_date(self.env, overdue[0].invoice_date_due),
            },
            "lines": [
                {
                    "id": invoice.id,
                    "date": format_date(self.env, invoice.invoice_date_due),
                    "name": self._donation_invoice_name(invoice),
                    "amount_label": self._given_label(invoice.amount_residual),
                    "overdue": invoice in overdue,
                }
                for invoice in due[:DONATION_INVOICES]
            ],
            "more": max(len(due) - DONATION_INVOICES, 0),
            "ahead": self._given_label(sum(ahead.mapped("amount_residual")))
            if ahead
            else "",
            "unlinked": self._donation_unlinked_money(),
        }

    def _donation_invoice_name(self, invoice):
        """What an invoice is for, and its month."""
        kinds = self._giving_by_kind(invoice.invoice_line_ids)
        sponsorships = kinds.pop("sponsorships", invoice.line_ids.browse())
        parts = []
        if sponsorships:
            parts.append(_("%s sponsorship(s)", len(sponsorships.contract_id)))
        for lines in kinds.values():
            parts += dict.fromkeys(
                line.product_id.name or line.name or "" for line in lines
            )
        parts.append(self._sponsorship_month(invoice.invoice_date_due))
        return ", ".join(part for part in parts if part)

    def _donation_unlinked_money(self):
        """Money received that pays no invoice yet."""
        lines = (
            self.env["account.move.line"]
            .sudo()
            .search(
                [
                    ("partner_id", "in", self._sponsorship_partners().ids),
                    ("company_id", "in", self.env.companies.ids),
                    ("account_id.account_type", "=", "asset_receivable"),
                    ("parent_state", "=", "posted"),
                    ("reconciled", "=", False),
                    ("amount_residual", "<", 0),
                ],
                order="date desc",
            )
            .filtered(lambda line: line.move_id.move_type == "entry")
        )
        if not lines:
            return False
        return {
            "amount": self._given_label(-sum(lines.mapped("amount_residual"))),
            "date": format_date(self.env, lines[0].date),
        }

    ##########################################################################
    #                              AROUND THEM                               #
    ##########################################################################

    def _donation_group(self):
        """For a member of a supporter group: the group, when it gave."""
        if not self._is_supporter_group_member():
            return False
        group = self.parent_id
        others = group._sponsorship_partners() - self
        if not others._given_summary()["last"]:
            return False
        return {"id": group.id, "name": group.display_name}

    def _donation_linked_partners(self):
        """The partners close to this one, with their link: strong relations,
        its supporter group, its group of companies."""
        links = {}
        for relation in self.relation_all_ids:
            if relation.influence == "strong":
                links.setdefault(
                    relation.other_partner_id, relation.type_selection_id.display_name
                )
        if self._is_supporter_group_member():
            links.setdefault(self.parent_id, _("supporter group"))
        if self.company_group_id:
            links.setdefault(self.company_group_id, _("group of companies"))
        for company in self.company_group_member_ids:
            links.setdefault(company, _("member company"))
        own = self._sponsorship_partners()
        return {partner: link for partner, link in links.items() if partner not in own}

    def _donation_around(self):
        """The linked partners who gave in the last 12 months. Shown, never
        added to what the partner gave: soft giving is open (roadmap D4)."""
        links = self._donation_linked_partners()
        if not links:
            return {"lines": [], "more": 0}
        givers = {partner: partner._sponsorship_partners() for partner in links}
        by_partner = (
            self.browse()
            .union(*givers.values())
            ._given_lines(self._giving_year_ago())
            .grouped("partner_id")
        )
        around = []
        for partner, link in links.items():
            lines = (
                self.env["account.move.line"]
                .sudo()
                .union(*(by_partner[p] for p in givers[partner] if p in by_partner))
            )
            if not lines:
                continue
            amount = self._given_amount(lines)
            around.append(
                {
                    "id": partner.id,
                    "name": partner.display_name,
                    "link": link or "",
                    "amount": amount,
                    "amount_label": self._given_label(amount),
                    "date": format_date(self.env, max(map(self._given_date, lines))),
                }
            )
        around.sort(key=lambda line: line["amount"], reverse=True)
        return {
            "lines": around[:DONATION_LINKED_PARTNERS],
            "more": max(len(around) - DONATION_LINKED_PARTNERS, 0),
        }

    ##########################################################################
    #                                ACTIONS                                 #
    ##########################################################################

    def _donation_action(self, name, domain):
        return self._sponsorship_action(
            name,
            "account.move.line",
            domain,
            list_view_ref="sponsorship_compassion.view_move_line_donations",
            search_view_ref="sponsorship_compassion.view_donation_filter",
        )

    def action_view_received_donations(self):
        return self._donation_action(
            _("Donations received from %s", self.name),
            self._sponsorship_partners()._given_domain(),
        )

    def action_view_one_time_donations(self):
        """The one-time donations of the last 12 months, as in the key
        figure."""
        lines = self._sponsorship_partners()._given_lines(self._giving_year_ago())
        once = self._giving_by_kind(lines).get("once", lines.browse())
        return self._donation_action(
            _("One-time donations of %s", self.name), [("id", "in", once.ids)]
        )

    def action_view_open_invoices(self):
        return self._sponsorship_action(
            _("Open invoices of %s", self.name),
            "account.move",
            self._donation_open_invoice_domain(),
        )
