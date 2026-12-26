#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from datetime import date, datetime
from unittest.mock import patch

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

TODAY = date(2026, 12, 23)


@tagged("post_install", "-at_install")
class TestDonationsContext(TransactionCase):
    """Donations context of the partner form, seen on
    23.12.2026."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(
            context=dict(
                cls.env.context,
                lang="en_US",
                tracking_disable=True,
                mail_create_nolog=True,
            )
        )
        clock = freeze_time(TODAY)
        clock.start()
        cls.addClassCleanup(clock.stop)
        company = cls.env.company
        account_obj = cls.env["account.account"]
        cls.income, cls.receivable, cls.bank = (
            account_obj.create(
                {
                    "name": f"Donations test {account_type}",
                    "code": code,
                    "account_type": account_type,
                    "reconcile": account_type == "asset_receivable",
                    "company_ids": [Command.set(company.ids)],
                }
            )
            for code, account_type in (
                ("T3795I", "income"),
                ("T3795R", "asset_receivable"),
                ("T3795B", "asset_cash"),
            )
        )
        cls.sale_journal, cls.bank_journal = cls.env["account.journal"].create(
            [
                {
                    "name": "Donations test",
                    "code": "T95S",
                    "type": "sale",
                    "company_id": company.id,
                    "default_account_id": cls.income.id,
                },
                {
                    "name": "Bank test",
                    "code": "T95B",
                    "type": "bank",
                    "company_id": company.id,
                    "default_account_id": cls.bank.id,
                },
            ]
        )
        gift_category = cls.env.ref("sponsorship_compassion.product_category_gift")
        fund_category = cls.env.ref("sponsorship_compassion.product_category_fund")
        sponsorship_category = cls.env.ref(
            "sponsorship_compassion.product_category_sponsorship"
        )
        cls.water = cls._product("Water", fund_category)
        cls.food = cls._product("Food crisis", fund_category)
        cls.general = cls._product("General fund", fund_category)
        cls.sponsoring = cls._product("Monthly sponsorship", sponsorship_category)
        cls.birthday = cls._product("Birthday gift", gift_category)
        cls.donor = cls._partner("Nadia", "Keller")
        cls.plain_user = new_test_user(
            cls.env, login="donations_context_user", groups="base.group_user"
        )

    @classmethod
    def _product(cls, name, category):
        return cls.env["product.product"].create(
            {
                "name": name,
                "categ_id": category.id,
                "requires_thankyou": True,
                "type": "service",
                "taxes_id": False,
            }
        )

    @classmethod
    def _partner(cls, firstname, lastname, **vals):
        return cls.env["res.partner"].create(
            {
                "firstname": firstname,
                "lastname": lastname,
                "property_account_receivable_id": cls.receivable.id,
                **vals,
            }
        )

    @classmethod
    def _force(cls, records, **vals):
        """Write columns directly: the state and the dates of these records are
        set by their workflow."""
        assignments = ", ".join(f'"{name}" = %s' for name in vals)
        cls.env.flush_all()
        cls.env.cr.execute(
            f'UPDATE "{records._table}" SET {assignments} WHERE id IN %s',
            [*vals.values(), records._ids],
        )
        cls.env.invalidate_all()

    @classmethod
    def _invoice(cls, partner, due, lines, paid=None):
        """A posted invoice of (product, amount, contract) lines, paid on the
        given day."""
        invoice = cls.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": partner.id,
                "journal_id": cls.sale_journal.id,
                "invoice_date": due,
                "invoice_date_due": due,
                "invoice_payment_term_id": False,
                "avoid_thankyou_letter": False,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "quantity": 1,
                            "price_unit": amount,
                            "account_id": cls.income.id,
                            "contract_id": contract and contract.id,
                            "tax_ids": False,
                        }
                    )
                    for product, amount, contract in lines
                ],
            }
        )
        invoice.action_post()
        cls._force(invoice.invoice_line_ids, due_date=due)
        if paid:
            cls._force(invoice, payment_state="paid", last_payment=paid)
            cls._force(invoice.line_ids, payment_state="paid", last_payment=paid)
        return invoice

    @classmethod
    def _donation(cls, partner, paid, amount, product=None, contract=False):
        return cls._invoice(
            partner, paid, [(product or cls.water, amount, contract)], paid=paid
        )

    @classmethod
    def _bank_entry(cls, partner, day, amount, account, product=None):
        """A bank transfer booked on an account. On the receivable account, it
        settles an invoice and still holds its product."""
        statement_line = cls.env["account.bank.statement.line"].create(
            {
                "journal_id": cls.bank_journal.id,
                "date": day,
                "payment_ref": "Transfer",
                "partner_id": partner.id,
                "amount": amount,
            }
        )
        line = statement_line.move_id.line_ids.filtered("credit")
        cls._force(
            line,
            account_id=account.id,
            product_id=(product or cls.water).id,
            statement_line_id=statement_line.id,
            partner_id=partner.id,
        )
        return statement_line.move_id

    @classmethod
    def _contract(cls, partner, contract_type="S", amount=42, child=None, **group_vals):
        """A running contract, without its workflow: the context only reads the
        result."""
        group = cls.env["recurring.contract.group"].create(
            {"partner_id": partner.id, **group_vals}
        )
        contract = cls.env["recurring.contract"].create(
            {
                "partner_id": partner.id,
                "correspondent_id": partner.id,
                "group_id": group.id,
                "type": "S",
                "contract_line_ids": [
                    Command.create(
                        {
                            "product_id": cls.general.id
                            if contract_type == "O"
                            else cls.sponsoring.id,
                            "amount": amount,
                            "quantity": 1,
                        }
                    )
                ],
            }
        )
        cls._force(
            contract,
            type=contract_type,
            child_id=child.id if child else None,
            state="active",
        )
        return contract

    @classmethod
    def _child(cls, name, index):
        return cls.env["compassion.child"].create(
            {
                "local_id": f"TZ08{index:02d}TEST",
                "global_id": f"86420{index:03d}",
                "firstname": name,
                "preferred_name": name,
                "gender": "F",
            }
        )

    def _data(self, partner=None, user=None):
        partner = partner or self.donor
        return partner.with_user(user or self.env.user).get_partner_context_data(
            "donations"
        )

    def _overview(self, partner=None):
        return (partner or self.donor).get_partner_context_data("overview")

    def _figures(self, data):
        return {figure["key"]: figure for figure in data["figures"]}

    def _label(self, amount):
        return self.donor._given_label(amount)

    def _years(self, data):
        return {
            line["year"]: {part["key"]: part["amount"] for part in line["parts"]}
            for line in data["years"]["lines"]
        }

    def test_never_gave(self):
        data = self._data()
        self.assertEqual(data["figures"], [])
        self.assertEqual(data["years"]["lines"], [])
        for part in ("last", "donations", "once", "invoices", "major", "group"):
            self.assertIs(data[part], False, part)
        self.assertEqual(data["payment"]["lines"], [])

    def test_only_money_received_counts(self):
        """An invoice counts once it is paid, on the day it is paid."""
        self._invoice(self.donor, date(2026, 11, 1), [(self.water, 70, False)])
        self._invoice(
            self.donor,
            date(2025, 12, 30),
            [(self.water, 30, False)],
            paid=date(2026, 1, 4),
        )
        data = self._data()
        self.assertEqual(self._years(data), {2026: {"once": 30.0}})
        figures = self._overview()["figures"]
        self.assertEqual(figures["given_amount"], 30.0)
        self.assertEqual(figures["since"], 2026)

    def test_bank_transfer_without_invoice(self):
        self._bank_entry(self.donor, date(2026, 5, 6), 80, self.income)
        data = self._data()
        self.assertEqual(self._years(data), {2026: {"once": 80.0}})
        (entry,) = data["donations"]["entries"]
        self.assertEqual(entry["detail"], "bank transfer")

    def test_transfer_that_pays_an_invoice_counts_once(self):
        """The bank line that settles an invoice holds the product too."""
        self._donation(self.donor, date(2026, 5, 6), 80)
        self._bank_entry(self.donor, date(2026, 5, 6), 80, self.receivable)
        self.assertEqual(self._years(self._data()), {2026: {"once": 80.0}})
        self.assertEqual(self._overview()["figures"]["given_amount"], 80.0)

    def test_product_without_receipt_is_not_a_donation(self):
        fee = self._product("Registration fee", self.water.categ_id)
        fee.requires_thankyou = False
        self._donation(self.donor, date(2026, 5, 6), 80, fee)
        self.assertEqual(self._data()["years"]["lines"], [])

    def test_kinds(self):
        """The general fund share belongs to its sponsorship."""
        sponsorship = self._contract(self.donor, child=self._child("Luz", 1))
        regular = self._contract(self.donor, "O", 25)
        day = date(2026, 12, 1)
        self._invoice(
            self.donor,
            day,
            [(self.sponsoring, 42, sponsorship), (self.general, 8, sponsorship)],
            paid=day,
        )
        self._donation(self.donor, day, 25, self.general, regular)
        self._donation(self.donor, day, 60, self.birthday, sponsorship)
        self._donation(self.donor, day, 100, self.food)
        expected = {"sponsorships": 50.0, "gifts": 60.0, "once": 100.0, "regular": 25.0}
        data = self._data()
        self.assertEqual(self._years(data), {2026: expected})
        self.assertEqual(
            [kind["key"] for kind in data["years"]["kinds"]],
            ["sponsorships", "gifts", "once", "regular"],
        )
        self.assertEqual(
            {entry["name"] for entry in data["donations"]["entries"]},
            {
                "Sponsorship of Luz",
                "Birthday gift for Luz",
                "Food crisis",
                "General fund",
            },
        )
        parts = self._overview()["donations"]["parts"]
        self.assertEqual(
            [(part["key"], part["amount"]) for part in parts],
            sorted(expected.items(), key=lambda part: part[1], reverse=True),
        )

    def test_payments_of_a_contract_fold(self):
        contract = self._contract(self.donor, child=self._child("Luz", 1))
        for month in (10, 11, 12):
            self._donation(
                self.donor, date(2026, month, 1), 42, self.sponsoring, contract
            )
        self._donation(self.donor, date(2026, 3, 1), 20)
        gift, sponsorship = self._data()["donations"]["entries"]
        self.assertEqual((gift["kind"], gift["payments"]), ("once", []))
        self.assertEqual(sponsorship["amount"], 126.0)
        self.assertEqual(sponsorship["date"], "3 payment(s)")
        self.assertEqual(
            [payment["amount_label"] for payment in sponsorship["payments"]],
            [self._label(42)] * 3,
        )

    def test_years(self):
        """Five years, then the years before in one line. The donations shown
        are those of the last year with one."""
        for year, amount in ((2018, 10), (2021, 15), (2023, 20), (2025, 40)):
            self._donation(self.donor, date(year, 12, 24), amount)
        data = self._data()
        self.assertEqual(
            [(line["year"], line["amount"]) for line in data["years"]["lines"]],
            [(2026, 0.0), (2025, 40.0), (2024, 0.0), (2023, 20.0), (2022, 0.0)],
        )
        self.assertEqual(
            data["years"]["earlier"],
            {"label": "2018 – 2021", "amount_label": self._label(25)},
        )
        self.assertEqual(data["donations"]["year"], 2025)
        figures = self._figures(data)
        self.assertEqual(figures["total"]["value"], self._label(85))
        self.assertEqual(figures["given"]["value"], self._label(40))
        entries = self.donor.get_partner_donations(2023)["entries"]
        self.assertEqual([entry["amount"] for entry in entries], [20.0])
        self.assertEqual(self.donor.get_partner_donations(2024)["entries"], [])

    def test_trend(self):
        self._donation(self.donor, date(2025, 6, 1), 100)
        self._donation(self.donor, date(2026, 6, 1), 150)
        self.assertEqual(self._figures(self._data())["given"]["trend"], 50)
        self.assertEqual(self._overview()["figures"]["trend"], 50)

    def test_nothing_for_a_year(self):
        self._donation(self.donor, date(2024, 12, 8), 50)
        data = self._data()
        self.assertEqual(data["last"]["name"], "Water")
        self.assertEqual(data["last"]["amount"], self._label(50))
        self.assertEqual(set(self._figures(data)), {"once"})

    def test_major_donor(self):
        """One-time donations of one calendar year, among the last three."""
        contract = self._contract(self.donor, "O", 6000)
        self._donation(self.donor, date(2026, 2, 1), 6000, self.general, contract)
        self._donation(self.donor, date(2025, 2, 1), 4999)
        self._donation(self.donor, date(2023, 2, 1), 9000)
        self.assertIs(self._data()["major"], False)
        self._donation(self.donor, date(2025, 3, 1), 1)
        expected = {"year": 2025, "amount": self._label(5000)}
        self.assertEqual(self._data()["major"], expected)
        self.assertEqual(self._overview()["donations"]["major"], expected)

    def test_one_time_donations(self):
        self._donation(self.donor, date(2026, 12, 4), 150, self.general)
        self.assertIs(self._data()["once"], False)
        self._donation(self.donor, date(2025, 12, 18), 100, self.general)
        self._donation(self.donor, date(2024, 3, 14), 200, self.food)
        once = self._data()["once"]
        self.assertEqual(
            [(cause["name"], cause["amount"]) for cause in once["causes"]],
            [("General fund", 250.0), ("Food crisis", 200.0)],
        )
        self.assertEqual(once["largest"]["name"], "Food crisis")
        self.assertIs(once["usual"], False)
        self._donation(self.donor, date(2022, 12, 1), 10, self.general)
        usual = self._data()["once"]["usual"]
        self.assertEqual((usual["month"], usual["count"]), ("December", 3))

    def test_thanks(self):
        config = self.env["partner.communication.config"].search([], limit=1)

        def thanks(state, **vals):
            move = self._donation(self.donor, date(2026, 12, 4), 10)
            job = self.env["partner.communication.job"].create(
                {
                    "partner_id": self.donor.id,
                    "config_id": config.id,
                    "object_ids": str(self.donor.id),
                }
            )
            self._force(job, state=state, send_mode="digital", **vals)
            self._force(move, communication_id=job.id)
            result = self.donor._donation_thanks(move)
            return result["state"], result["mode"]

        sent = datetime(2026, 12, 7, 10)
        self.assertEqual(thanks("done", sent_date=sent), ("done", "by e-mail"))
        self.assertEqual(thanks("pending"), ("waiting", ""))
        self.assertEqual(thanks("failure"), ("failed", ""))
        self.assertEqual(thanks("cancel"), ("none", ""))
        self.donor.thankyou_preference = "none"
        self.assertEqual(thanks("cancel"), ("unwanted", ""))
        self.donor.thankyou_preference = "auto_digital"
        move = self._donation(self.donor, date(2026, 12, 4), 10)
        self._force(move, communication_id=None, avoid_thankyou_letter=True)
        self.assertEqual(self.donor._donation_thanks(move)["state"], "unwanted")

    def test_tax_receipts(self):
        """A receipt sent in a year is for the year before."""
        self._donation(self.donor, date(2025, 5, 1), 10)
        self._donation(self.donor, date(2026, 5, 1), 10)
        job = self.env["partner.communication.job"].create(
            {
                "partner_id": self.donor.id,
                "config_id": self.env.ref(
                    "partner_communication_switzerland.tax_receipt_config"
                ).id,
                "object_ids": str(self.donor.id),
            }
        )
        sent = datetime(2026, 1, 22, 9)
        self._force(job, state="done", send_mode="digital", date=sent, sent_date=sent)
        current, previous = self._data()["years"]["lines"]
        self.assertEqual(current["receipt"], "to come in January 2027")
        self.assertRegex(previous["receipt"], r"^sent on .*2026, by e-mail$")
        self.donor.tax_certificate = "no"
        self.assertEqual(self._data()["years"]["lines"][0]["receipt"], "not wanted")

    def test_payment_groups(self):
        """Each payment group with what it pays; the late one first."""
        on_time = self._contract(self.donor, amount=100, child=self._child("Ana", 1))
        self._donation(self.donor, date(2026, 12, 1), 100, self.sponsoring, on_time)
        late = self._contract(self.donor, amount=42, child=self._child("Luz", 2))
        for month in (10, 11, 12):
            self._invoice(
                self.donor, date(2026, month, 1), [(self.sponsoring, 42, late)]
            )
        data = self._data()
        first, second = data["payment"]["lines"]
        self.assertEqual(
            (first["names"], first["late"], first["until"]), ("Luz", 2, "")
        )
        self.assertEqual(
            (second["names"], second["late"], second["until"]),
            ("Ana", 0, "December 2026"),
        )
        figures = self._figures(data)
        self.assertEqual(figures["regular"]["value"], self._label(142))
        self.assertEqual(figures["regular"]["detail"], "a month · 2 sponsorship(s)")
        self.assertEqual(figures["overdue"]["value"], self._label(84))
        self.assertNotIn("once", figures)

    def test_open_invoices(self):
        """The open invoices show when one is overdue, without those billed in
        advance."""
        contract = self._contract(self.donor, child=self._child("Luz", 1))

        def bill(month, year=2026):
            day = date(year, month, 1)
            return self._invoice(self.donor, day, [(self.sponsoring, 42, contract)])

        december = bill(12)
        bill(1, 2027)
        self.assertIs(self._data()["invoices"], False)
        october = bill(10)
        transfer = self._bank_entry(self.donor, date(2026, 12, 12), 50, self.receivable)
        self._force(
            transfer.line_ids.filtered("credit"),
            amount_residual=-50,
            reconciled=False,
        )
        invoices = self._data()["invoices"]
        self.assertEqual(
            [(line["id"], line["overdue"]) for line in invoices["lines"]],
            [(october.id, True), (december.id, False)],
        )
        self.assertEqual(invoices["lines"][0]["name"], "1 sponsorship(s), October 2026")
        self.assertEqual(invoices["ahead"], self._label(42))
        self.assertEqual(invoices["unlinked"]["amount"], self._label(50))

    def test_mandate_only_with_a_direct_debit(self):
        method = self.env["account.payment.method"].create(
            {
                "name": "Direct debit test",
                "code": "manual",
                "payment_type": "inbound",
                "mandate_required": True,
            }
        )
        debit, order = self.env["account.payment.mode"].create(
            [
                {
                    "name": name,
                    "company_id": self.env.company.id,
                    "bank_account_link": "variable",
                    "payment_method_id": payment_method.id,
                }
                for name, payment_method in (
                    ("Debit test", method),
                    (
                        "Order test",
                        self.env.ref("account.account_payment_method_manual_in"),
                    ),
                )
            ]
        )
        account = self.env["res.partner.bank"].create(
            {"partner_id": self.donor.id, "acc_number": "CH93 0076 2011 6238 5295 7"}
        )
        mandate = self.env["account.banking.mandate"].create(
            {
                "partner_bank_id": account.id,
                "company_id": self.env.company.id,
                "signature_date": date(2015, 3, 12),
            }
        )
        self._force(mandate, state="valid", partner_id=self.donor.id)
        contract = self._contract(self.donor, payment_mode_id=order.id)
        self.donor.customer_payment_mode_id = order
        (group,) = self._data()["payment"]["lines"]
        self.assertIs(group["mandate"], False)
        self.assertFalse(self._overview()["donations"]["mandate"])
        self._force(contract.group_id, payment_mode_id=debit.id)
        self.donor.customer_payment_mode_id = debit
        (group,) = self._data()["payment"]["lines"]
        self.assertTrue(group["mandate"]["valid"])
        self.assertEqual(group["mandate"]["account"], "2957")
        self.assertTrue(self._overview()["donations"]["mandate"])

    def test_supporter_group(self):
        """The group shows what its members give, with who paid; a member shows
        its own donations and a link to the group."""
        group = self._partner(False, "Berger", partner_kind="supporter_group")
        thomas = self._partner("Thomas", "Berger", parent_id=group.id, type="contact")
        claire = self._partner("Claire", "Berger", parent_id=group.id, type="contact")
        self._donation(group, date(2026, 5, 1), 100)
        self._donation(thomas, date(2026, 6, 1), 30)
        data = self._data(group)
        self.assertEqual(self._years(data), {2026: {"once": 130.0}})
        self.assertIn(
            f"paid by {thomas.name}", data["donations"]["entries"][0]["detail"]
        )
        self.assertNotIn("paid by", data["donations"]["entries"][1]["detail"])
        self.assertEqual(self._overview(group)["figures"]["given_amount"], 130.0)
        self.assertEqual(self._years(self._data(thomas)), {2026: {"once": 30.0}})
        self.assertEqual(self._data(claire)["group"]["id"], group.id)
        self.assertEqual(self._data(claire)["years"]["lines"], [])

    def test_receipts_of_a_supporter_group(self):
        """Each gift is on the receipt of its payer only: the group and its
        members don't add up. An other address counts for its person."""
        group = self._partner(False, "Berger", partner_kind="supporter_group")
        thomas = self._partner("Thomas", "Berger", parent_id=group.id, type="contact")
        claire = self._partner("Claire", "Berger", parent_id=group.id, type="contact")
        office = self._partner("Thomas", "Berger", parent_id=thomas.id, type="other")
        for payer, amount in ((group, 100), (thomas, 30), (claire, 7), (office, 5)):
            self._donation(payer, date(2026, 6, 1), amount)
        self._bank_entry(group, date(2026, 5, 6), 1000, self.income)
        self.assertEqual(
            [p.get_receipt(2026) for p in (group, thomas, claire)], [1100, 35, 7]
        )

    def test_receipt_link_of_a_swiss_company(self):
        """The tax receipt is a Swiss certificate: another office can't print it."""
        office, _journal, _income = self._other_office()
        donor = self.donor.with_context(allowed_company_ids=office.ids)
        for country, offered in (("base.ch", True), ("base.pl", False)):
            with self.subTest(country=country):
                office.country_id = self.env.ref(country)
                self.assertEqual(self._data(donor)["can_print_receipt"], offered)

    def test_receipt_to_come_of_a_supporter_group(self):
        """A group whose members only gave gets no receipt: none is announced."""
        group = self._partner(False, "Berger", partner_kind="supporter_group")
        thomas = self._partner("Thomas", "Berger", parent_id=group.id, type="contact")
        self._donation(thomas, date(2026, 6, 1), 30)
        coming = "to come in January 2027"
        for partner, receipt in ((group, ""), (thomas, coming)):
            (year,) = self._data(partner)["years"]["lines"]
            self.assertEqual((year["amount"], year["receipt"]), (30.0, receipt))
        self._donation(group, date(2026, 7, 1), 10)
        (year,) = self._data(group)["years"]["lines"]
        self.assertEqual(year["receipt"], coming)

    def _other_office(self):
        """Another company with its own currency, and what an invoice needs."""
        currency = self.env["res.currency"].create({"name": "TZL", "symbol": "TZL"})
        office = self.env["res.company"].create(
            {"name": "Other office", "currency_id": currency.id}
        )
        income, receivable = (
            self.env["account.account"]
            .with_company(office)
            .create(
                {
                    "name": f"Other office {account_type}",
                    "code": code,
                    "account_type": account_type,
                    "reconcile": account_type == "asset_receivable",
                    "company_ids": [Command.set(office.ids)],
                }
            )
            for code, account_type in (
                ("T3758I", "income"),
                ("T3758R", "asset_receivable"),
            )
        )
        journal = self.env["account.journal"].create(
            {
                "name": "Other office",
                "code": "T58S",
                "type": "sale",
                "company_id": office.id,
                "default_account_id": income.id,
            }
        )
        self.donor.with_company(office).property_account_receivable_id = receivable
        return office, journal, income

    def test_companies_are_not_added_up(self):
        """With two offices selected, the figures are those of the active one, in
        its currency."""
        office, journal, income = self._other_office()
        ours = self.env.company
        day = date(2026, 5, 1)
        self._donation(self.donor, day, 30)
        with (
            patch.object(type(self), "sale_journal", journal),
            patch.object(type(self), "income", income),
        ):
            self._donation(self.donor, day, 100)
            self._invoice(self.donor, date(2026, 9, 1), [(self.water, 70, False)])
        for company, amount, overdue in ((ours, 30.0, False), (office, 100.0, True)):
            with self.subTest(company=company.name):
                donor = self.donor.with_context(
                    allowed_company_ids=[company.id, *(ours + office - company).ids]
                )
                data = self._data(donor)
                self.assertEqual(self._years(data), {2026: {"once": amount}})
                self.assertEqual(bool(data["invoices"]), overdue)
                overview = self._overview(donor)
                self.assertEqual(overview["figures"]["given_amount"], amount)
                self.assertEqual(
                    "invoices" in [entry["key"] for entry in overview["attention"]],
                    overdue,
                )

    def test_around(self):
        """The strong relations who gave in the last 12 months, never added to
        the figures."""
        company = self.env["res.partner"].create(
            {"name": "Keller Bau AG", "partner_kind": "organisation"}
        )
        friend = self._partner("Marc", "Dubois")
        relation_type = "partner_supporter_group_switzerland.relation_type_board_member"
        strong = self.env.ref(relation_type)
        weak = self.env["res.partner.relation.type"].create(
            {"name": "knows", "name_inverse": "is known by", "influence": "weak"}
        )
        self.env["res.partner.relation"].create(
            [
                {
                    "left_partner_id": self.donor.id,
                    "right_partner_id": other.id,
                    "type_id": relation.id,
                }
                for other, relation in ((company, strong), (friend, weak))
            ]
        )
        self._donation(company, date(2025, 1, 5), 500)
        self.assertEqual(self._data()["around"]["lines"], [])
        self._donation(company, date(2026, 11, 18), 1200)
        self._donation(friend, date(2026, 11, 18), 70)
        data = self._data()
        self.assertEqual(
            [(line["id"], line["amount"]) for line in data["around"]["lines"]],
            [(company.id, 1200.0)],
        )
        self.assertEqual(data["figures"], [])

    def test_church_donors_gave_money(self):
        """A member with an unpaid invoice only is no donor of its church."""
        church = self.env["res.partner"].create(
            {"name": "Church of Bochud", "partner_kind": "church"}
        )
        self.donor.church_id = church
        self._invoice(self.donor, date(2026, 11, 1), [(self.water, 70, False)])
        self.assertEqual(church._involvement_members()["donors"], 0)
        self._donation(self.donor, date(2026, 11, 1), 70)
        self.assertEqual(church._involvement_members()["donors"], 1)

    def test_without_the_accounting_rights(self):
        """The amounts are hidden, and the form tells it: nothing says that the
        partner gave nothing."""
        self._donation(self.donor, date(2026, 5, 1), 100)
        data = self._data(user=self.plain_user)
        self.assertTrue(data["no_access"])
        self.assertNotIn("years", data)
        self.assertIn("Donations and invoices", data["hidden"])
        donor = self.donor.with_user(self.plain_user)
        overview = donor.get_partner_context_data("overview")
        self.assertEqual(overview["donations"], {"no_access": True})
        self.assertNotIn("given", overview["figures"])
        self.assertIn("Donations and invoices", overview["hidden"])
        with self.assertRaises(AccessError):
            donor.get_partner_donations(2026)

    def test_with_the_sponsorship_rights_only(self):
        """The sponsorship team reads the donations, but not the contracts without
        a child: the money of these contracts still shows, named by its product,
        and a note tells that they are hidden."""
        user = new_test_user(
            self.env,
            login="donations_context_sponsorship",
            groups="base.group_user,child_compassion.group_sponsorship",
        )
        regular = self._contract(self.donor, "O", 25)
        self._donation(self.donor, date(2026, 5, 1), 25, self.general, regular)
        survival = self._contract(self.donor, "CSP", 40)
        programme = self._product("Survival sponsorship", self.water.categ_id)
        programme.default_code = "csp_TEST"
        self._donation(self.donor, date(2026, 5, 1), 40, programme, survival)
        with self.assertRaises(AccessError):
            regular.with_user(user).check_access("read")
        data = self._data(user=user)
        self.assertEqual(
            self._years(data), {2026: {"sponsorships": 40.0, "regular": 25.0}}
        )
        self.assertEqual(
            {entry["name"] for entry in data["donations"]["entries"]},
            {"General fund", "Survival sponsorship"},
        )
        self.assertIn("Survival sponsorships and regular donations", data["hidden"])
        self.assertNotIn("Donations and invoices", data["hidden"])

    def test_church_donors_hidden(self):
        """Without the donations, a donor is not counted as not giving."""
        church = self.env["res.partner"].create(
            {"name": "Church of Bochud", "partner_kind": "church"}
        )
        self.donor.church_id = church
        self._donation(self.donor, date(2026, 11, 1), 70)
        line_model = type(self.env["account.move.line"])
        with patch.object(line_model, "has_access", return_value=False):
            members = church._involvement_members()
        self.assertEqual((members["donors"], members["others"]), (False, False))
        self.assertEqual(members["total"], 1)

    def test_partner_rights_apply_to_the_donations_of_a_year(self):
        self._donation(self.donor, date(2026, 5, 1), 100)
        self.env["ir.rule"].create(
            {
                "name": "Hide the donor",
                "model_id": self.env.ref("base.model_res_partner").id,
                "domain_force": f"[('id', '!=', {self.donor.id})]",
            }
        )
        with self.assertRaises(AccessError):
            self.donor.with_user(self.plain_user).get_partner_donations(2026)

    def test_lists_behind_the_figures(self):
        """The lists hold the lines the figures count."""
        old = self._donation(self.donor, date(2023, 5, 1), 10)
        recent = self._donation(self.donor, TODAY - relativedelta(months=2), 100)
        unpaid = self._invoice(self.donor, date(2026, 11, 1), [(self.water, 70, False)])
        line_obj = self.env["account.move.line"]
        received = self.donor.action_view_received_donations()["domain"]
        self.assertEqual(line_obj.search(received).move_id, old | recent)
        once = self.donor.action_view_one_time_donations()["domain"]
        self.assertEqual(line_obj.search(once).move_id, recent)
        opened = self.donor.action_view_open_invoices()["domain"]
        self.assertEqual(self.env["account.move"].search(opened), unpaid)
