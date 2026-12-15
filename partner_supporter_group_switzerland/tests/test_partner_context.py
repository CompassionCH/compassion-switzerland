#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from dateutil.relativedelta import relativedelta

from odoo import Command, fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPartnerContext(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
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
        # Sponsor letters: for sponsors only
        self.assertFalse(figures["letters"])
        self.assertFalse(figures["since"])
        self.assertEqual(overview["sponsorship"]["children"], [])
        self.assertEqual(overview["donations"]["parts"], [])
        self.assertEqual(overview["involvement"]["relations"], 1)
        # A person: no church members; a church: its members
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
        # date_closed is never set: a resolved request is closed by its stage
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

        # Overdue: due for more than a month only
        invoice = post_invoice(45)
        post_invoice(10)
        expected = [("invoices", "danger"), (f"request-{request.id}", "warning")]
        # Events are optional (the event module is not a dependency)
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
            # Compassion modules may create it cancelled: confirm it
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
        self.assertEqual(figures["given_amount"], 100.0)
        self.assertEqual(figures["since"], invoice.date.year)
        self.assertEqual(overview["followup"]["requests"], 1)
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
        # Three entries stay as they are
        self.assertEqual(self.thomas._overview_group_entries(entries[:3]), entries[:3])

    def test_involvement(self):
        data = self.thomas.get_partner_context_data("involvement")
        self.assertFalse(data["advocate"])
        self.assertEqual(len(data["relations"]), 1)
        relation = data["relations"][0]
        self.assertEqual(relation["other"], self.church.display_name)
        self.assertEqual(relation["influence"], "strong")
        church_data = self.church.get_partner_context_data("involvement")
        self.assertEqual(len(church_data["relations"]), 1)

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
        # A work contact of a church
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
        # The first name is enough when the last name is the one of the group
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
        # Adding a member: same defaults as the contacts tab of the usual form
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
        # A contact of a company starts empty and receives no communication
        context = self.church.action_add_member()["context"]
        self.assertEqual(context["default_type"], "contact")
        self.assertFalse(context["default_lastname"])
        self.assertTrue(context["default_opt_out"])
        # An e-mail alias of a person copies the name of the person
        context = self.thomas.action_add_member()["context"]
        self.assertEqual(context["default_type"], "email_alias")
        self.assertEqual(context["default_firstname"], "Thomas")
        self.assertEqual(context["default_name"], self.thomas.name)
        self.assertEqual(
            group.action_view_members()["domain"], [("parent_id", "=", group.id)]
        )
        self.assertEqual(
            self.church.action_view_church_members()["domain"],
            [("church_id", "=", self.church.id)],
        )
