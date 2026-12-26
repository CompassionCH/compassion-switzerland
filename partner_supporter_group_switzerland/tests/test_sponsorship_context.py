#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from datetime import timedelta
from unittest.mock import patch

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tests import TransactionCase, new_test_user, tagged

RES_PARTNER = "odoo.addons.partner_supporter_group_switzerland.models.res_partner"


@tagged("post_install", "-at_install")
class TestSponsorshipContext(TransactionCase):
    """Sponsorship context of the partner form."""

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
        cls.today = fields.Date.context_today(cls.env.user)
        cls.now = fields.Datetime.now()
        cls.sponsor = cls._partner("Nadia", "Keller")
        cls.sds_user = new_test_user(
            cls.env,
            login="sponsorship_context_user",
            groups="base.group_user,child_compassion.group_sponsorship",
        )
        cls.other_user = new_test_user(
            cls.env, login="sponsorship_context_other", groups="base.group_user"
        )

    @classmethod
    def _partner(cls, firstname, lastname, **vals):
        return cls.env["res.partner"].create(
            {"firstname": firstname, "lastname": lastname, **vals}
        )

    @classmethod
    def _child(cls, name, index, **vals):
        return cls.env["compassion.child"].create(
            {
                "local_id": f"TZ09{index:02d}TEST",
                "global_id": f"97531{index:03d}",
                "firstname": name,
                "preferred_name": name,
                "gender": "F",
                "birthdate": cls.today - relativedelta(years=9, months=6),
                **vals,
            }
        )

    @classmethod
    def _sponsorship(cls, partner, child, state="active", months=24, **vals):
        """A sponsorship in the given state, without the workflow: the context
        only reads the result."""
        group = cls.env["recurring.contract.group"].create({"partner_id": partner.id})
        contract = cls.env["recurring.contract"].create(
            {
                "partner_id": partner.id,
                "correspondent_id": partner.id,
                "group_id": group.id,
                "type": "S",
            }
        )
        cls._force(
            contract,
            child_id=child.id or None,
            state=state,
            start_date=cls.now - relativedelta(months=months),
            **vals,
        )
        return contract

    @classmethod
    def _force(cls, record, **vals):
        """Write columns directly: the state and the dates of a record are set
        by its workflow and by Connect."""
        assignments = ", ".join(f'"{name}" = %s' for name in vals)
        cls.env.flush_all()
        cls.env.cr.execute(
            f'UPDATE "{record._table}" SET {assignments} WHERE id = %s',
            [*vals.values(), record.id],
        )
        cls.env.invalidate_all()

    @classmethod
    def _letter(cls, contract, received, days, state, **vals):
        letter = cls.env["correspondence"].create(
            {
                "sponsorship_id": contract.id,
                "partner_id": contract.correspondent_id.id,
                "direction": "Beneficiary To Supporter"
                if received
                else "Supporter To Beneficiary",
            }
        )
        moment = cls.now - timedelta(days=days)
        cls._force(letter, state=state, create_date=moment, status_date=moment, **vals)
        return letter

    @classmethod
    def _programme(cls, contract_type, product_vals):
        """A sponsorship without a child, with its product."""
        contract = cls._sponsorship(cls.sponsor, cls.env["compassion.child"])
        product = cls.env["product.product"].create({"name": "Programme"})
        cls._force(product, **product_vals)
        cls.env["recurring.contract.line"].create(
            {
                "contract_id": contract.id,
                "product_id": product.id,
                "amount": 42,
                "quantity": 1,
            }
        )
        cls._force(contract, type=contract_type)
        return contract

    @classmethod
    def _invoice(cls, contract, months, paid=False):
        """A posted invoice of the sponsorship, due on the first of a month."""
        due = cls.today.replace(day=1) + relativedelta(months=months)
        invoice = cls.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": contract.partner_id.id,
                "invoice_date": due,
                "invoice_date_due": due,
                "invoice_payment_term_id": False,
                "invoice_line_ids": [
                    fields.Command.create(
                        {
                            "name": "Sponsorship",
                            "quantity": 1,
                            "price_unit": 42,
                            "contract_id": contract.id,
                            "tax_ids": False,
                        }
                    )
                ],
            }
        )
        invoice.action_post()
        lines = invoice.invoice_line_ids
        cls._force(lines, due_date=due)
        if paid:
            cls._force(invoice, payment_state="paid")
            cls._force(lines, payment_state="paid")
        return invoice

    def _month(self, months):
        return self.sponsor._sponsorship_month(
            self.today.replace(day=1) + relativedelta(months=months)
        )

    def _data(self, partner=None, user=None):
        partner = partner or self.sponsor
        return partner.with_user(user or self.sds_user).get_partner_context_data(
            "sponsorship"
        )

    def _figures(self, data):
        return {figure["key"]: figure["value"] for figure in data["figures"]}

    def test_no_sponsorship(self):
        data = self._data()
        self.assertEqual(data["figures"], [])
        self.assertEqual(data["children"]["lines"], [])
        self.assertEqual(data["leaving"], [])
        self.assertEqual(data["former"]["series"], [])
        self.assertEqual(data["letters"]["total"], 0)
        self.assertFalse(data["group"])

    def test_one_child(self):
        contract = self._sponsorship(self.sponsor, self._child("Luz", 1))
        published = "Published to Global Partner"
        self._letter(contract, True, 100, published)
        self._letter(contract, True, 40, published)
        self._letter(contract, True, 3, "Global Partner translation queue")
        self._letter(contract, False, 20, "Printed and sent to ICP")
        data = self._data()
        self.assertEqual(
            self._figures(data),
            {
                "sponsorships": "1",
                "letters": "4",
                "gifts": "0",
                "since": str((self.now - relativedelta(months=24)).year),
            },
        )
        (line,) = data["children"]["lines"]
        self.assertEqual(line["contract_id"], contract.id)
        self.assertEqual((line["name"], line["age"]), ("Luz", 9))
        self.assertEqual(line["alerts"], [])
        self.assertEqual(line["people"], [])
        self.assertEqual((line["code"], line["global_id"]), ("TZ0901TEST", "97531001"))
        self.assertEqual(line["payment"], {"until": "", "late": False})

    def test_silent_child(self):
        """No letter for 9 months: from the last letter that reached the
        sponsor, or from the start. A letter on its way doesn't count."""
        published = "Published to Global Partner"
        silent = self._sponsorship(self.sponsor, self._child("Luz", 1))
        self._letter(silent, True, 320, published)
        self._letter(silent, True, 5, "Field Office translation queue")
        recent = self._sponsorship(self.sponsor, self._child("Ana", 2))
        self._letter(recent, True, 200, published)
        never = self._sponsorship(self.sponsor, self._child("Eva", 3), months=11)
        self._sponsorship(self.sponsor, self._child("Ida", 4), months=2)
        silences = self.sponsor._sponsorship_silences(
            self.sponsor._overview_sponsorships()
        )
        self.assertEqual(silences, {silent: 10, never: 11})
        entries = {
            entry["key"]: entry["level"]
            for entry in self.sponsor.with_user(self.sds_user).get_partner_context_data(
                "overview"
            )["attention"]
        }
        self.assertEqual(entries.get(f"silent-{silent.id}"), "warning")
        self.assertEqual(entries.get(f"silent-{never.id}"), "warning")
        self.assertNotIn(f"silent-{recent.id}", entries)

    def test_lines_limit_and_order(self):
        """Five lines: the children with an alert first, even the oldest
        sponsorship, then the most recent ones."""
        waiting = self._sponsorship(
            self.sponsor, self._child("Old", 1), state="waiting", months=60
        )
        contracts = [
            self._sponsorship(
                self.sponsor, self._child(f"C{month}", month), months=month
            )
            for month in range(2, 8)
        ]
        children = self._data()["children"]
        self.assertEqual(
            [line["contract_id"] for line in children["lines"]],
            [waiting.id] + [contract.id for contract in contracts[:4]],
        )
        self.assertEqual(children["more"], 2)

    def test_leaving_within_a_year(self):
        self._sponsorship(
            self.sponsor,
            self._child("Grace", 1, completion_date=self.today + timedelta(days=180)),
            months=3,
        )
        self._sponsorship(
            self.sponsor,
            self._child("Luz", 2, completion_date=self.today + timedelta(days=800)),
            months=4,
        )
        grace, luz = self._data()["children"]["lines"]
        self.assertEqual([alert["key"] for alert in grace["alerts"]], ["leaves"])
        self.assertEqual(luz["alerts"], [])

    def test_sub(self):
        """The SUB procedure shows on its own line until there is a new
        child, then on the new child."""
        ended = self._sponsorship(
            self.sponsor,
            self._child("Kofi", 1),
            state="terminated",
            sds_state="sub_waiting",
            sds_state_date=self.today,
            end_date=self.now,
        )
        data = self._data()
        self.assertEqual([c["contract_id"] for c in data["leaving"]], [ended.id])
        self.assertEqual(data["children"]["lines"], [])
        new = self._sponsorship(
            self.sponsor, self._child("Ama", 2), months=0, parent_id=ended.id
        )
        data = self._data()
        self.assertEqual(data["leaving"], [])
        (line,) = data["children"]["lines"]
        self.assertEqual(line["contract_id"], new.id)
        self.assertEqual(line["sub"], ended.id)
        self.assertEqual(line["alerts"][0]["key"], "sub")
        self.assertIn("Kofi", line["alerts"][0]["detail"])

    def test_former_children(self):
        """A series of replacements is one line. A sponsorship ended as a
        mistake is left out, and one that replaces itself shows once."""
        depart = self.env.ref("sponsorship_compassion.end_reason_depart")
        financial = self.env.ref("sponsorship_compassion.end_reason_financial")
        mistake = self.env.ref("sponsorship_compassion.end_reason_mistake")

        def end(name, index, reason, months, **vals):
            return self._sponsorship(
                self.sponsor,
                self._child(name, index),
                state="terminated",
                months=months + 12,
                end_date=self.now - relativedelta(months=months),
                end_reason_id=reason.id,
                **vals,
            )

        first = end("Luz", 1, depart, 40)
        second = end("Ana", 2, financial, 10, parent_id=first.id)
        end("Error", 3, mistake, 5)
        loop = end("Eva", 4, depart, 60)
        self._force(loop, parent_id=loop.id)
        former = self._data()["former"]
        self.assertEqual(
            [
                [link["contract_id"] for link in series["links"]]
                for series in former["series"]
            ],
            [[first.id, second.id], [loop.id]],
        )
        links = former["series"][0]["links"]
        self.assertEqual([link["by_child"] for link in links], [True, False])
        self.assertEqual(links[1]["reason"], financial.name)

    def test_blocked_letters(self):
        """A refused letter is blocked, unless Compassion generated it."""
        contract = self._sponsorship(self.sponsor, self._child("Luz", 1))
        blocked = self._letter(contract, False, 4, "Exception", source="letter")
        held = self._letter(contract, False, 5, "Exception", on_hold=True)
        batch = self._letter(contract, False, 6, "Exception", source="compassion")
        letters = self._data()["letters"]
        self.assertEqual(
            {line["id"]: line["kind"] for line in letters["lines"]},
            {blocked.id: "blocked", held.id: "hold", batch.id: "other"},
        )
        self.assertEqual(letters["open"], 2)
        self.assertEqual(
            letters["open"], len([li for li in letters["lines"] if li["open"]])
        )

    def test_open_letter_older_than_the_lines(self):
        """The letters are limited to the most recent ones, but those still
        on their way are always there."""
        contract = self._sponsorship(self.sponsor, self._child("Luz", 1))
        late = self._letter(contract, False, 200, "Draft")
        self._letter(contract, True, 100, "Published to Global Partner")
        recent = self._letter(contract, True, 10, "Published to Global Partner")
        with patch(f"{RES_PARTNER}.SPONSORSHIP_LETTER_LINES", 1):
            letters = self._data()["letters"]
        self.assertEqual(
            [line["id"] for line in letters["lines"]], [recent.id, late.id]
        )
        self.assertEqual((letters["received"], letters["written"]), (2, 1))

    def test_yearly_gifts_limit(self):
        """Five yearly gifts in full, then their number only."""
        for index in range(1, 5):
            contract = self._sponsorship(self.sponsor, self._child("Luz", index))
            self._force(contract, birthday_invoice=30, christmas_invoice=20)
        gifts = self._data()["gifts"]
        self.assertEqual(len(gifts["yearly"]), 5)
        self.assertEqual(gifts["yearly_more"], 3)
        self.assertEqual(
            (gifts["yearly"][0]["child"], gifts["yearly"][0]["type"]),
            ("Luz", "Birthday gift"),
        )

    def test_gifts_of_another_office(self):
        """The yearly gifts show in the currency of their sponsorship."""
        currency = self.env["res.currency"].create({"name": "TZL", "symbol": "TZL"})
        office = self.env["res.company"].create(
            {"name": "Other office", "currency_id": currency.id}
        )
        contract = self._sponsorship(self.sponsor, self._child("Luz", 1))
        self._force(contract, birthday_invoice=30, company_id=office.id)
        sponsor = self.sponsor.with_context(
            allowed_company_ids=[self.env.company.id, office.id]
        )
        (gift,) = sponsor._sponsorship_yearly_gifts(contract.with_env(sponsor.env))
        self.assertIn("TZL", gift["amount"])

    def test_total_of_the_gifts(self):
        """The gifts of 12 months add up in the currency of the active company, with
        those without sponsorship, and without those of another office."""
        currency = self.env["res.currency"].create({"name": "TZL", "symbol": "TZL"})
        office = self.env["res.company"].create(
            {"name": "Other office", "currency_id": currency.id}
        )
        self.sds_user.company_ids |= office
        ours = self._sponsorship(self.sponsor, self._child("Luz", 1))
        theirs = self._sponsorship(self.sponsor, self._child("Ana", 2))
        self._force(theirs, company_id=office.id)
        gift_type = self.env.ref("sponsorship_compassion.gift_type_birthday")
        for contract, amount in ((ours, 50), (False, 7), (theirs, 1000)):
            gift = self.env["sponsorship.gift"].create(
                {
                    "sponsorship_id": contract and contract.id,
                    "partner_id": self.sponsor.id,
                    "gift_type_id": gift_type.id,
                }
            )
            self._force(
                gift, gift_date=self.today, amount=amount, partner_id=self.sponsor.id
            )
        sponsor = self.sponsor.with_context(
            allowed_company_ids=[self.env.company.id, office.id]
        )
        gifts = self._data(sponsor)["gifts"]
        self.assertEqual((gifts["recent"], gifts["total"]), (2, 3))
        self.assertIn("57", gifts["recent_amount"])

    def test_birthday_on_the_overview(self):
        """The birthday of a sponsored child is in the overview, not the one of a
        child whose sponsorship ended."""
        today = fields.Date.context_today(self.sponsor)
        birthdate = today + relativedelta(days=5, years=-8)
        for name, index, state in (("Zawadi", 1, "active"), ("Neema", 2, "terminated")):
            self._sponsorship(
                self.sponsor, self._child(name, index, birthdate=birthdate), state
            )
        entries = [
            entry
            for entry in self.sponsor.get_partner_context_data("overview")["attention"]
            if entry["key"].startswith("birthday-")
        ]
        self.assertEqual(len(entries), 1)
        self.assertIn("Zawadi", entries[0]["title"])
        self.assertNotIn("Neema", entries[0]["title"])

    def test_payment(self):
        """Late as in the overview: an invoice due for more than a month. The
        last month paid shows in every case, also paid in advance."""
        late = self._sponsorship(self.sponsor, self._child("Luz", 1), months=2)
        self._invoice(late, -3, paid=True)
        overdue = self._invoice(late, -2)
        self._invoice(late, 0)
        ahead = self._sponsorship(self.sponsor, self._child("Ana", 2), months=2)
        self._invoice(ahead, 5, paid=True)
        gift = self._sponsorship(self.sponsor, self._child("Eva", 3), months=2)
        self._force(self._invoice(gift, -2), invoice_category="gift")
        lines = {
            line["contract_id"]: line for line in self._data()["children"]["lines"]
        }
        self.assertEqual([a["key"] for a in lines[late.id]["alerts"]], ["late"])
        payment = lines[late.id]["payment"]
        self.assertEqual(payment["until"], self._month(-3))
        self.assertEqual(payment["late"]["months"], 1)
        self.assertEqual(payment["late"]["since"], self._month(-2))
        self.assertEqual(payment["late"]["action"]["res_id"], overdue.id)
        self.assertEqual(lines[ahead.id]["alerts"], [])
        self.assertEqual(
            lines[ahead.id]["payment"], {"until": self._month(5), "late": False}
        )
        self.assertEqual(lines[gift.id]["payment"], {"until": "", "late": False})
        self.assertEqual(lines[gift.id]["alerts"], [])

    def test_programmes(self):
        """Survival with its country, Compassion Communities with the project
        of its product, both with their payment. The sponsorship team may not read
        them: the form tells it."""
        kenya = self.env.ref("base.ke")
        office = self.env["compassion.field.office"].create(
            {"name": "Test office", "field_office_id": "ZZ", "country_id": kenya.id}
        )
        project = self.env["compassion.project"].create(
            {"fcp_id": "ZZ1234", "country_id": self.env.ref("base.ug").id}
        )
        survival = self._programme(
            "CSP", {"survival_sponsorship_field_office_id": office.id}
        )
        communities = self._programme("M2M", {"default_code": "m2m_ZZ1234_fr"})
        self._invoice(communities, -2)
        data = self._data()
        self.assertEqual(data["programmes"]["lines"], [])
        self.assertTrue(data["partial"])
        accountant = new_test_user(
            self.env,
            login="sponsorship_context_accountant",
            groups="base.group_user,child_compassion.group_sponsorship,"
            "account.group_account_invoice",
        )
        data = self._data(user=accountant)
        self.assertFalse(data["partial"])
        self.assertEqual(data["hidden"], [])
        self.assertEqual(data["children"]["lines"], [])
        late, paid = data["programmes"]["lines"]
        self.assertEqual(late["contract_id"], communities.id)
        self.assertTrue(late["communities"])
        self.assertEqual(late["project"], {"id": project.id, "code": "ZZ1234"})
        self.assertEqual([alert["key"] for alert in late["alerts"]], ["late"])
        self.assertEqual(paid["contract_id"], survival.id)
        self.assertEqual(paid["country"], kenya.name)
        overview = self.sponsor.get_partner_context_data("overview")
        self.assertEqual(overview["figures"]["communities"], 1)
        self.assertEqual(len(overview["sponsorship"]["programmes"]), 2)

    def test_old_gift(self):
        """The gifts show whatever their date, with child, type and amount."""
        contract = self._sponsorship(self.sponsor, self._child("Luz", 1))
        gift_type = self.env.ref("sponsorship_compassion.gift_type_birthday")
        gift = self.env["sponsorship.gift"].create(
            {"sponsorship_id": contract.id, "gift_type_id": gift_type.id}
        )
        self._force(gift, gift_date=self.today - relativedelta(years=3), amount=50)
        gifts = self._data()["gifts"]
        self.assertEqual((gifts["recent"], gifts["total"]), (0, 1))
        (line,) = gifts["lines"]
        self.assertEqual((line["child"], line["type"]), ("Luz", gift_type.name))
        self.assertIn("50", line["amount"])

    def test_supporter_group(self):
        """The group shows the sponsorships of its members, with who pays or
        writes; a member shows its own and a link to the group."""
        group = self._partner(False, "Berger", partner_kind="supporter_group")
        claire = self._partner("Claire", "Berger", parent_id=group.id, type="contact")
        own = self._sponsorship(group, self._child("Luz", 1), months=2)
        shared = self._sponsorship(
            group, self._child("Putri", 2), months=3, correspondent_id=claire.id
        )
        self._letter(shared, False, 10, "Printed and sent to ICP")
        data = self._data(group)
        lines = {line["contract_id"]: line for line in data["children"]["lines"]}
        self.assertEqual(set(lines), {own.id, shared.id})
        self.assertEqual(lines[own.id]["people"], [])
        self.assertEqual(lines[shared.id]["people"], [f"{claire.name} writes"])
        self.assertEqual(self._figures(data)["letters"], "1")
        overview = group.get_partner_context_data("overview")
        self.assertEqual(overview["figures"]["sponsorships"], 2)
        self.assertEqual(overview["figures"]["letters"]["written"], 1)
        data = self._data(claire)
        self.assertEqual(
            [line["contract_id"] for line in data["children"]["lines"]], [shared.id]
        )
        self.assertEqual((data["group"]["id"], data["group"]["count"]), (group.id, 1))

    def test_no_access(self):
        """Without the sponsorship group, everything is hidden, and the form tells
        what: a sponsor doesn't look like someone without a child."""
        contract = self._sponsorship(self.sponsor, self._child("Luz", 1))
        self._letter(contract, True, 320, "Published to Global Partner")
        (line,) = self._data()["children"]["lines"]
        self.assertEqual([alert["key"] for alert in line["alerts"]], ["silent"])
        data = self._data(user=self.other_user)
        self.assertTrue(data["no_access"])
        self.assertNotIn("children", data)
        self.assertIn("Sponsorships", data["hidden"])
        self.assertIn("Letters", data["hidden"])
        overview = self.sponsor.with_user(self.other_user).get_partner_context_data(
            "overview"
        )
        self.assertEqual(overview["sponsorship"], {"no_access": True})
        self.assertNotIn("sponsorships", overview["figures"])
        self.assertTrue(overview["involvement"]["partial"])

    def test_sponsorship_rights(self):
        """The sponsorship team sees the children sponsored now and before, with
        the reason of the end, which only the managers may open."""
        self._sponsorship(self.sponsor, self._child("Luz", 1))
        reason = self.env.ref("sponsorship_compassion.end_reason_depart")
        self._sponsorship(
            self.sponsor,
            self._child("Putri", 2),
            state="terminated",
            end_reason_id=reason.id,
            end_date=self.now,
        )
        data = self._data(user=self.sds_user)
        self.assertEqual(len(data["children"]["lines"]), 1)
        ((link,),) = (series["links"] for series in data["former"]["series"])
        self.assertEqual(link["reason"], reason.name)
        self.assertTrue(link["by_child"])
        self.assertEqual(
            data["hidden"], ["Survival sponsorships and regular donations"]
        )
