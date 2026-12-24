#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from types import SimpleNamespace
from unittest.mock import patch

from dateutil.relativedelta import relativedelta

from odoo import Command, fields
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestPartnerContext(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(
            context=dict(cls.env.context, lang="en_US", tracking_disable=True)
        )
        partner_obj = cls.env["res.partner"]
        cls.thomas = partner_obj.create({"firstname": "Thomas", "lastname": "Zingg"})
        cls.church = partner_obj.create(
            {"name": "Evangelical Church of Bochud", "partner_kind": "church"}
        )
        cls.env["res.partner.relation"].create(
            {
                "left_partner_id": cls.thomas.id,
                "right_partner_id": cls.church.id,
                "type_id": cls.env.ref(
                    "partner_supporter_group_switzerland.relation_type_board_member"
                ).id,
            }
        )
        cls.form_view = cls.env.ref(
            "partner_supporter_group_switzerland.view_partner_form_context"
        )

    def test_context_form_is_default(self):
        """The form by context is the default partner form; the usual form
        stays available for the Full form button."""
        partner_obj = self.env["res.partner"]
        self.assertEqual(
            partner_obj.get_view(view_type="form")["id"], self.form_view.id
        )
        usual_form = self.env.ref("base.view_partner_form")
        self.assertLess(self.form_view.priority, usual_form.priority)
        arch = partner_obj.get_view(self.form_view.id, "form")["arch"]
        self.assertIn("ctx_overview", arch)

    def test_form_opens_without_other_rights(self):
        """Every employee opens a partner, also without the sponsorship rights."""
        user = new_test_user(
            self.env, login="partner_context_plain", groups="base.group_user"
        )
        form = Form(self.thomas.with_user(user), view=self.form_view)
        self.assertEqual(form.firstname, "Thomas")

    def test_only_the_last_name_is_required(self):
        """A contact without title nor first name can be changed; without a last
        name it can't. The groups and the companies have one name."""
        form = Form(self.env["res.partner"], view=self.form_view)
        form.lastname = "Zingg"
        contact = form.save()
        self.assertEqual((contact.partner_kind, contact.name), ("person", "Zingg"))
        form = Form(self.env["res.partner"], view=self.form_view)
        form.firstname = "Thomas"
        with self.assertRaises(AssertionError):
            form.save()
        group = self.env["res.partner"].create(
            {"lastname": "Zingg", "partner_kind": "supporter_group"}
        )
        for partner in (group, self.church):
            with self.subTest(kind=partner.partner_kind):
                with Form(partner, view=self.form_view) as form:
                    form.phone = "+41 79 123 45 67"
                self.assertTrue(partner.phone)

    def test_address_without_personal_name(self):
        """An invoice address or an e-mail alias can be changed without a title nor
        a first name."""
        for address_type in ("invoice", "delivery", "other", "email_alias"):
            with self.subTest(type=address_type):
                address = self.env["res.partner"].create(
                    {
                        "lastname": "Billing",
                        "type": address_type,
                        "parent_id": self.thomas.id,
                    }
                )
                with Form(address, view=self.form_view) as form:
                    form.lastname = "Billing office"
                self.assertEqual(address.name, "Billing office")

    def test_refused_part_is_named(self):
        """A part refused by a record rule is named too, once."""
        refused = {"no_access": True}
        data = self.thomas._context_with_hidden(
            "involvement", {"activities": refused, "origins": refused, "zoom": False}
        )
        self.assertEqual(data["hidden"], ["Activities", "Sponsorships"])

    def test_full_form(self):
        action = self.thomas.action_open_full_form()
        self.assertEqual(action["res_id"], self.thomas.id)
        self.assertEqual(
            action["views"], [(self.env.ref("base.view_partner_form").id, "form")]
        )

    def test_overview(self):
        overview = self.thomas.get_partner_context_data("overview")
        self.assertEqual(
            set(overview),
            {
                "hidden",
                "attention",
                "figures",
                "sponsorship",
                "donations",
                "followup",
                "involvement",
            },
        )
        self.assertEqual(overview["attention"], [])
        figures = overview["figures"]
        self.assertEqual(figures["sponsorships"], 0)
        self.assertFalse(figures["letters"])
        self.assertFalse(figures["since"])
        self.assertEqual(overview["sponsorship"]["children"], [])
        self.assertEqual(overview["donations"]["parts"], [])
        self.assertEqual(overview["involvement"]["relations"], 1)
        self.assertIs(overview["involvement"]["church_members"], False)
        self.thomas.church_id = self.church
        church = self.church.get_partner_context_data("overview")
        self.assertEqual(church["involvement"]["church_members"], 1)

    def test_overview_attention(self):
        """To deal with: open requests (by stage), overdue invoices and
        events to come, the most urgent first."""
        today = fields.Date.today()
        claim_obj = self.env["crm.claim"]
        request = claim_obj.create(
            {"name": "Change of address", "partner_id": self.thomas.id}
        )
        claim_obj.create(
            {
                "name": "Old question",
                "partner_id": self.thomas.id,
                "stage_id": self.env.ref("crm_claim.stage_claim2").id,
            }
        )
        income = self.env["account.account"].search(
            [
                ("account_type", "=", "income"),
                ("company_ids", "in", self.env.company.id),
            ],
            limit=1,
        )

        def post_invoice(due_days):
            invoice = self.env["account.move"].create(
                {
                    "move_type": "out_invoice",
                    "partner_id": self.thomas.id,
                    "invoice_date": today - relativedelta(days=due_days),
                    "invoice_date_due": today - relativedelta(days=due_days),
                    "invoice_line_ids": [
                        Command.create(
                            {
                                "name": "Donation",
                                "price_unit": 50.0,
                                "quantity": 1,
                                "account_id": income.id,
                                "tax_ids": [],
                            }
                        )
                    ],
                }
            )
            invoice.action_post()
            return invoice

        invoice = post_invoice(45)
        post_invoice(10)
        expected = [("invoices", "danger"), (f"request-{request.id}", "warning")]
        has_events = "event.registration" in self.env
        if has_events:
            event = self.env["event.event"].create(
                {
                    "name": "Compassion Sunday",
                    "date_begin": fields.Datetime.now() + relativedelta(days=10),
                    "date_end": fields.Datetime.now() + relativedelta(days=10, hours=2),
                }
            )
            registration = self.env["event.registration"].create(
                {"event_id": event.id, "partner_id": self.thomas.id}
            )
            registration.state = "open"
            expected.append((f"event-{registration.id}", "upcoming"))
        overview = self.thomas.get_partner_context_data("overview")
        self.assertEqual(
            [(entry["key"], entry["level"]) for entry in overview["attention"]],
            expected,
        )
        self.assertEqual(
            overview["attention"][0]["action"],
            {"res_model": "account.move", "res_id": invoice.id},
        )
        figures = overview["figures"]
        self.assertEqual(figures["given_amount"], 0.0)
        self.assertFalse(figures["since"])
        self.assertEqual(overview["involvement"]["events"], int(has_events))
        self.assertEqual(
            [
                r["id"]
                for r in self.thomas.get_partner_context_data("followup")["requests"]
            ],
            [request.id],
        )

    def test_overview_grouped_entries(self):
        """More than 3 entries of the same kind become one entry that opens
        their list (a company with hundreds of sponsorships)."""
        entries = [
            self.thomas._overview_entry(
                f"birthday-{contract_id}",
                "upcoming",
                "fa-birthday-cake",
                f"Child {contract_id}",
                action={"res_model": "recurring.contract", "res_id": contract_id},
                name=f"Child {contract_id}",
            )
            for contract_id in (1, 2, 3, 4)
        ]
        grouped = self.thomas._overview_group_entries(entries)
        self.assertEqual(len(grouped), 1)
        self.assertEqual(grouped[0]["key"], "birthday")
        self.assertEqual(grouped[0]["action"]["domain"], [("id", "in", [1, 2, 3, 4])])
        self.assertEqual(grouped[0]["detail"], "Child 1, Child 2, Child 3 ...")
        self.assertEqual(self.thomas._overview_group_entries(entries[:3]), entries[:3])

    def test_overview_sub_terminated(self):
        """The SUB state stays on the sponsorship of the child who left, which
        is terminated: it is listed all the same."""
        group = self.env["recurring.contract.group"].create(
            {"partner_id": self.thomas.id}
        )
        ended = self.env["recurring.contract"].create(
            {"partner_id": self.thomas.id, "group_id": group.id, "type": "S"}
        )
        ended.write({"state": "terminated", "sds_state": "sub_waiting"})
        entries = [
            entry
            for entry in self.thomas.get_partner_context_data("overview")["attention"]
            if entry["key"].startswith("sub")
        ]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["level"], "danger")
        sub_form = self.env.ref(
            "sponsorship_sub_management.view_follow_contract_form_compassion"
        )
        self.assertEqual(
            entries[0]["action"],
            {
                "res_model": "recurring.contract",
                "res_id": ended.id,
                "views": [[sub_form.id, "form"]],
            },
        )
        ended.sds_state = "sub_accept"
        self.assertFalse(self.thomas._overview_sub_sponsorships())

    def test_overview_birthdays_same_date(self):
        """Children born on the same day (often the 1st of January): one
        entry, that opens them both."""
        today = fields.Date.context_today(self.thomas)
        birthdate = today + relativedelta(days=10, years=-8)
        children = self.env["compassion.child"].create(
            [
                {
                    "local_id": f"TZ000{index}TEST",
                    "global_id": f"9999000{index}",
                    "firstname": name,
                    "preferred_name": name,
                    "gender": "F",
                    "birthdate": birthdate,
                }
                for index, name in enumerate(("Zawadi", "Neema"))
            ]
        )
        contracts = [SimpleNamespace(child_id=child) for child in children]
        with patch.object(
            type(self.thomas),
            "_overview_child_sponsorships",
            lambda partner, sponsorships: contracts,
        ):
            entries = self.thomas._attention_birthdays(None)
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertIn("Zawadi", entry["title"])
        self.assertIn("Neema", entry["title"])
        self.assertIn("8, 8", entry["detail"])
        self.assertEqual(entry["action"]["domain"], [("id", "in", children.ids)])
        others = [
            self.thomas._overview_entry(
                f"birthday-{day}",
                "upcoming",
                "fa-birthday-cake",
                day,
                action={"res_model": "compassion.child", "res_id": 1000 + day},
                name=f"Child {day}",
            )
            for day in range(3)
        ]
        grouped = self.thomas._overview_group_entries([entry] + others)
        self.assertEqual(len(grouped), 1)
        self.assertEqual(len(grouped[0]["action"]["domain"][0][2]), 5)
        self.assertTrue(grouped[0]["detail"].startswith("Zawadi, Neema, Child 0"))

    def test_overview_many_birthdays_same_date(self):
        """Many children born on the same day (a company with hundreds of
        sponsorships): the count, and only the first names."""
        today = fields.Date.context_today(self.thomas)
        birthdate = today + relativedelta(days=5, years=-10)
        children = self.env["compassion.child"].create(
            [
                {
                    "local_id": f"TZ001{index}TEST",
                    "global_id": f"9999100{index}",
                    "firstname": f"Child{index}",
                    "preferred_name": f"Child{index}",
                    "gender": "M",
                    "birthdate": birthdate,
                }
                for index in range(5)
            ]
        )
        contracts = [SimpleNamespace(child_id=child) for child in children]
        with patch.object(
            type(self.thomas),
            "_overview_child_sponsorships",
            lambda partner, sponsorships: contracts,
        ):
            entries = self.thomas._attention_birthdays(None)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "5 birthdays in 5 days")
        self.assertTrue(entries[0]["detail"].endswith("Child0, Child1, Child2 ..."))
        self.assertNotIn("Child3", entries[0]["detail"])
        self.assertEqual(len(entries[0]["action"]["domain"][0][2]), 5)

    def test_followup_and_unknown_context(self):
        self.assertEqual(
            self.thomas.get_partner_context_data("followup")["requests"], []
        )
        self.assertEqual(self.thomas.get_partner_context_data("unknown"), {})

    def test_membership(self):
        """The header band shows the foyer or company and its members."""
        partner_obj = self.env["res.partner"]
        group = partner_obj.create(
            {"name": "Family Zingg", "partner_kind": "supporter_group"}
        )
        sandra = partner_obj.create(
            {"firstname": "Sandra", "lastname": "Zingg", "parent_id": group.id}
        )
        self.thomas.parent_id = group
        membership = partner_obj.get_partner_membership(group.id)
        self.assertEqual(membership["kind"], "supporter_group")
        self.assertEqual(
            [member["id"] for member in membership["members"]],
            [sandra.id, self.thomas.id],
        )
        self.assertEqual(membership["members"][0]["name"], "Sandra")
        self.assertEqual(membership["more"], 0)
        self.assertEqual(membership["view_id"], self.form_view.id)
        self.assertEqual(
            partner_obj.get_partner_membership(self.church.id)["kind"], "church"
        )
        self.assertEqual(partner_obj.get_partner_membership(0), {})

    def test_members_band(self):
        """A supporter group or a company lists its members in its header."""
        partner_obj = self.env["res.partner"]
        group = partner_obj.create(
            {"lastname": "Zingg", "partner_kind": "supporter_group"}
        )
        sandra = partner_obj.create(
            {"firstname": "Sandra", "lastname": "Zingg", "parent_id": group.id}
        )
        alias = partner_obj.create(
            {"name": "Zingg", "parent_id": group.id, "type": "email_alias"}
        )
        marc = partner_obj.create(
            {"firstname": "Marc", "lastname": "Rochat", "parent_id": group.id}
        )
        members = group.get_partner_members()
        self.assertEqual(members["kind"], "supporter_group")
        self.assertEqual(members["count"], 3)
        self.assertEqual(
            {
                (member["id"], member["type"], member["name"])
                for member in members["members"]
            },
            {
                (sandra.id, "contact", "Sandra"),
                (alias.id, "email_alias", "Zingg"),
                (marc.id, "contact", marc.name),
            },
        )
        action = group.action_add_member()
        self.assertEqual(
            action["views"],
            [
                (
                    self.env.ref(
                        "partner_supporter_group_switzerland.view_partner_member_form"
                    ).id,
                    "form",
                )
            ],
        )
        context = action["context"]
        self.assertEqual(context["default_parent_id"], group.id)
        self.assertEqual(context["default_type"], "contact")
        self.assertFalse(context["default_opt_out"])
        context = self.church.action_add_member()["context"]
        self.assertEqual(context["default_type"], "contact")
        self.assertFalse(context["default_lastname"])
        self.assertTrue(context["default_opt_out"])
        context = self.thomas.action_add_member()["context"]
        self.assertEqual(context["default_type"], "email_alias")
        self.assertEqual(context["default_firstname"], "Thomas")
        self.assertEqual(context["default_name"], self.thomas.name)
        self.assertEqual(
            group.action_view_members()["domain"], [("parent_id", "=", group.id)]
        )
        self.assertEqual(
            self.church.action_view_church_members()["domain"],
            [("church_id", "=", self.church.id), ("type", "=", "contact")],
        )
