#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from unittest.mock import patch

from dateutil.relativedelta import relativedelta

from odoo import Command, fields
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestInvolvement(TransactionCase):
    """Involvement and network context of the partner form."""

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
        cls.member = partner_obj.create(
            {
                "firstname": "Julie",
                "lastname": "Bonvin",
                "church_id": cls.church.id,
            }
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
        cls.user = new_test_user(
            cls.env, login="involvement_user", groups="base.group_user"
        )

    def _event(self, **vals):
        now = fields.Datetime.now()
        return self.env["crm.event.compassion"].create(
            {
                "name": "Christmas concert",
                "type": "concert",
                "start_date": now - relativedelta(days=10),
                "end_date": now - relativedelta(days=10, hours=-2),
                "hold_start_date": (now - relativedelta(days=20)).date(),
                "user_id": self.env.uid,
                **vals,
            }
        )

    def test_person(self):
        data = self.thomas.get_partner_context_data("involvement")
        self.assertEqual(data["kind"], "person")
        self.assertEqual(data["figures"], [])
        self.assertFalse(data["advocate"]["id"])
        self.assertFalse(data["translator"])
        self.assertFalse(data["protection"])
        self.assertEqual(data["activities"]["lines"], [])
        self.assertFalse(data["zoom"])
        self.assertFalse(data["origins"])
        self.assertEqual(data["relationship"], {"count": 0})
        network = data["network"]
        self.assertFalse(network["church"])
        self.assertEqual(len(network["strong"]), 1)
        self.assertEqual(network["strong"][0]["other_id"], self.church.id)
        self.assertEqual(network["weak"], [])
        self.assertFalse(data["people"])
        self.assertFalse(data["members"])

    def test_church(self):
        self.env["res.partner"].create(
            {
                "name": "Julie Bonvin",
                "type": "email_alias",
                "email": "julie.bonvin@example.com",
                "parent_id": self.member.id,
                "church_id": self.church.id,
            }
        )
        self.assertEqual(self.church.church_member_count, 1)
        data = self.church.get_partner_context_data("involvement")
        self.assertTrue(data["is_company"])
        figures = {figure["key"]: figure for figure in data["figures"]}
        self.assertEqual(figures["members"]["value"], "1")
        self.assertEqual(figures["members"]["action"], "action_view_church_members")
        self.assertEqual(
            [person["id"] for person in data["people"]["leaders"]], [self.thomas.id]
        )
        members = data["members"]
        self.assertEqual(members["total"], 1)
        self.assertEqual(members["sponsors"], 0)
        self.assertEqual(members["others"], 1)
        overview = self.church.get_partner_context_data("overview")
        self.assertEqual(overview["involvement"]["church_members"], 1)
        self.env["advocate.details"].create(
            {"partner_id": self.member.id, "state": "active"}
        )
        data = self.church.get_partner_context_data("involvement")
        self.assertEqual(
            [person["id"] for person in data["people"]["engaged"]], [self.member.id]
        )

    def test_church_supporter_groups(self):
        """A supporter group without members counts as one member. A group
        with members does not count: its members do, and they give through
        the group."""
        partner_obj = self.env["res.partner"]
        alone = partner_obj.create(
            {
                "name": "Family Rey",
                "partner_kind": "supporter_group",
                "church_id": self.church.id,
            }
        )
        self.assertIn(alone, self.church._get_counted_church_members())
        self.assertEqual(self.church.church_member_count, 2)
        family = partner_obj.create(
            {
                "name": "Family Monnet",
                "partner_kind": "supporter_group",
                "church_id": self.church.id,
            }
        )
        self.assertEqual(self.church.church_member_count, 3)
        paul = partner_obj.create(
            {
                "firstname": "Paul",
                "lastname": "Monnet",
                "parent_id": family.id,
                "type": "contact",
                "church_id": self.church.id,
            }
        )
        self.assertEqual(self.church.church_member_count, 3)
        self.assertNotIn(family, self.church._get_counted_church_members())
        self.assertIn(paul, self.church._get_counted_church_members())
        group = self.env["recurring.contract.group"].create({"partner_id": family.id})
        contract = self.env["recurring.contract"].create(
            {"partner_id": family.id, "group_id": group.id, "type": "S"}
        )
        contract.write({"state": "active"})
        members = self.church.get_partner_context_data("involvement")["members"]
        self.assertEqual(members["total"], 3)
        self.assertEqual(members["sponsors"], 1)
        self.assertEqual(members["others"], 2)

    def test_contact_lists_hide_aliases(self):
        """The lists of contacts open with the "Main contacts" filter."""
        for method in (
            "action_view_church_members",
            "action_view_members",
            "action_open_company_group_members",
        ):
            action = getattr(self.church, method)()
            self.assertEqual(
                action["context"].get("search_default_main_contacts"), 1, method
            )
        self.assertEqual(
            self.church.action_view_church_members()["context"]["default_church_id"],
            self.church.id,
        )
        self.assertIn(
            ("type", "=", "contact"), self.church.action_view_church_members()["domain"]
        )

    def test_events(self):
        """Events at the partner's place, as staff, and the action that
        lists them all."""
        hosted = self._event(
            partner_id=self.church.id, staff_ids=[Command.link(self.thomas.id)]
        )
        coming = self._event(
            name="Compassion Sunday",
            start_date=fields.Datetime.now() + relativedelta(days=30),
            end_date=fields.Datetime.now() + relativedelta(days=30, hours=2),
            staff_ids=[Command.link(self.thomas.id)],
        )
        lines = self.thomas.get_partner_context_data("involvement")["activities"][
            "lines"
        ]
        keys = [line["key"] for line in lines]
        self.assertEqual(
            keys[:2],
            [f"compassion-event-{coming.id}", f"compassion-event-{hosted.id}"],
        )
        self.assertTrue(lines[0]["upcoming"])
        self.assertEqual(lines[0]["role_kind"], "staff")
        church_lines = self.church.get_partner_context_data("involvement")[
            "activities"
        ]["lines"]
        self.assertEqual(church_lines[0]["role_kind"], "host")
        figures = {
            figure["key"]: figure
            for figure in self.church.get_partner_context_data("involvement")["figures"]
        }
        self.assertEqual(figures["hosted"]["value"], "1")
        for partner, event in ((self.thomas, coming), (self.church, hosted)):
            action = partner.action_view_involvement_events()
            found = self.env["crm.event.compassion"].search(action["domain"])
            self.assertIn(event, found)
        self.assertNotIn(
            hosted,
            self.env["crm.event.compassion"].search(
                self.member.action_view_involvement_events()["domain"]
            ),
        )

    def test_income_of_another_office(self):
        """The income of the events adds up for the active company only; each event
        shows its own currency."""
        currency = self.env["res.currency"].create({"name": "TZL", "symbol": "TZL"})
        office = self.env["res.company"].create(
            {"name": "Other office", "currency_id": currency.id}
        )
        ours = self._event(partner_id=self.church.id)
        theirs = self._event(name="Easter concert", partner_id=self.church.id)
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE crm_event_compassion SET total_income = 50 WHERE id = %s",
            [ours.id],
        )
        self.env.cr.execute(
            "UPDATE crm_event_compassion SET total_income = 700, company_id = %s "
            "WHERE id = %s",
            [office.id, theirs.id],
        )
        self.env.invalidate_all()
        church = self.church.with_context(
            allowed_company_ids=[self.env.company.id, office.id]
        )
        data = church.get_partner_context_data("involvement")
        figures = {figure["key"]: figure["value"] for figure in data["figures"]}
        self.assertEqual(figures["hosted"], "2")
        self.assertIn("50", figures["income"])
        self.assertNotIn("750", figures["income"])
        results = {line["key"]: line["result"] for line in data["activities"]["lines"]}
        self.assertIn("TZL", results[f"compassion-event-{theirs.id}"])
        self.assertNotIn("TZL", results[f"compassion-event-{ours.id}"])

    def test_events_without_the_website_events(self):
        """The Events app without website_event_compassion: no link between the
        two kinds of events, but the list opens."""
        event_class = type(self.env["event.event"])
        event_fields = {
            name: field
            for name, field in event_class._fields.items()
            if name != "compassion_event_id"
        }
        hosted = self._event(partner_id=self.thomas.id)
        with patch.object(event_class, "_fields", event_fields):
            action = self.thomas.action_view_involvement_events()
        found = self.env["crm.event.compassion"].search(action["domain"])
        self.assertEqual(found, hosted)

    def test_raised_as_ambassador(self):
        """Paid lines with the partner as ambassador and no contract, its
        own gifts included."""
        income = self.env["account.account"].search(
            [
                ("account_type", "=", "income"),
                ("company_ids", "in", self.env.company.id),
            ],
            limit=1,
        )
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.thomas.id,
                "invoice_date": fields.Date.today(),
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Gift at the concert",
                            "price_unit": 80.0,
                            "quantity": 1,
                            "account_id": income.id,
                            "user_id": self.thomas.id,
                        }
                    )
                ],
            }
        )
        invoice.action_post()
        keys = [
            figure["key"]
            for figure in self.thomas.get_partner_context_data("involvement")["figures"]
        ]
        self.assertNotIn("raised", keys)
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=invoice.ids
        ).create({})._create_payments()
        figures = {
            figure["key"]: figure
            for figure in self.thomas.get_partner_context_data("involvement")["figures"]
        }
        self.assertIn("80", figures["raised"]["value"])
        lines = self.env["account.move.line"].search(
            self.thomas.action_view_raised_as_ambassador()["domain"]
        )
        self.assertEqual(lines.move_id, invoice)
        self.assertIn(
            ("contract_id", "=", False), self.thomas._raised_as_ambassador_domain()
        )

    def test_child_protection(self):
        """Advocates see whether their documents are there; the criminal
        record is due 36 months after its date."""
        self.assertFalse(self.thomas._involvement_protection())
        self.env["advocate.details"].create(
            {"partner_id": self.thomas.id, "state": "active"}
        )
        protection = self.thomas._involvement_protection()
        self.assertFalse(protection["record"])
        self.assertTrue(protection["record_due"])
        self.assertFalse(protection["charter"])
        today = fields.Date.today()
        self.thomas.criminal_record_date = today - relativedelta(months=35)
        self.assertFalse(self.thomas._involvement_protection()["record_due"])
        self.thomas.criminal_record_date = today - relativedelta(months=37)
        self.assertTrue(self.thomas._involvement_protection()["record_due"])
        overview = self.thomas.get_partner_context_data("overview")
        self.assertTrue(overview["involvement"]["protection_due"])
        status = self.thomas.with_user(self.user)._involvement_protection()
        self.assertTrue(status["record_due"])
        self.assertFalse(status["can_manage"])
        action = self.thomas.action_child_protection()
        self.assertEqual(action["target"], "new")

    def test_child_protection_persons_only(self):
        """No child protection for a company, nor for a supporter group with
        members: only a group without members signs for itself."""
        advocate_obj = self.env["advocate.details"]
        advocate_obj.create({"partner_id": self.church.id, "state": "active"})
        self.assertFalse(self.church._involvement_protection())
        group = self.env["res.partner"].create(
            {"name": "Family Rey", "partner_kind": "supporter_group"}
        )
        advocate_obj.create({"partner_id": group.id, "state": "active"})
        self.assertTrue(group._involvement_protection())
        self.env["res.partner"].create(
            {"firstname": "Anne", "lastname": "Rey", "parent_id": group.id}
        )
        self.assertFalse(group._involvement_protection())

    def test_relationship(self):
        """The open opportunity that changed last, with its next steps:
        activities and scheduled calls."""
        lead = self.env["crm.lead"].create(
            {
                "name": "Compassion Sunday 2027",
                "type": "opportunity",
                "partner_id": self.church.id,
            }
        )
        lead.activity_schedule(
            "mail.mail_activity_data_todo",
            summary="Confirm the date with the pastor",
            user_id=self.user.id,
        )
        data = self.church.get_partner_context_data("involvement")
        relationship = data["relationship"]
        self.assertEqual(relationship["count"], 1)
        self.assertEqual(relationship["id"], lead.id)
        self.assertEqual(
            [step["name"] for step in relationship["next"]],
            ["Confirm the date with the pastor"],
        )
        overview = self.church.get_partner_context_data("overview")
        self.assertEqual(overview["involvement"]["opportunity"]["id"], lead.id)

    def test_history_planned_activities(self):
        """The history panel lists the activities of the partner's open
        opportunities and the scheduled calls of the last 12 months."""
        lead = self.env["crm.lead"].create(
            {"name": "Visit", "type": "opportunity", "partner_id": self.church.id}
        )
        lead.activity_schedule(
            "mail.mail_activity_data_todo",
            date_deadline=fields.Date.today() + relativedelta(days=1),
            summary="Prepare the presentation",
            user_id=self.user.id,
        )
        now = fields.Datetime.now()
        call_obj = self.env["crm.phonecall"]
        call_obj.create(
            {
                "name": "Call the pastor",
                "opportunity_id": lead.id,
                "partner_id": self.thomas.id,
                "date": now + relativedelta(days=3),
                "state": "open",
            }
        )
        call_obj.create(
            {
                "name": "Call the secretary",
                "partner_id": self.church.id,
                "date": now - relativedelta(days=2),
                "state": "open",
            }
        )
        call_obj.create(
            {
                "name": "Forgotten call",
                "partner_id": self.church.id,
                "date": now - relativedelta(months=13),
                "state": "open",
            }
        )
        call_obj.create(
            {
                "name": "Call held",
                "partner_id": self.church.id,
                "date": now - relativedelta(days=1),
                "state": "done",
            }
        )
        activities = self.church.get_exchange_history()["activities"]
        self.assertEqual(
            [activity["name"] for activity in activities],
            ["Call the secretary", "Prepare the presentation", "Call the pastor"],
        )
        call = next(a for a in activities if a["name"] == "Call the secretary")
        self.assertEqual(call["res_model"], "crm.phonecall")
        self.assertEqual(call["state"], "overdue")
        lead_activity = next(
            a for a in activities if a["name"] == "Prepare the presentation"
        )
        self.assertEqual(lead_activity["record"], "Visit")

    def test_activities_without_the_event_rights(self):
        """The registrations show to a user who may read neither their stage nor
        their tasks; the note names the tasks."""
        user = new_test_user(
            self.env,
            login="involvement_sponsorship",
            groups="base.group_user,child_compassion.group_sponsorship",
        )
        now = fields.Datetime.now()
        event = self.env["event.event"].create(
            {
                "name": "Concert",
                "date_begin": now + relativedelta(days=5),
                "date_end": now + relativedelta(days=6),
            }
        )
        registration = self.env["event.registration"].create(
            {"event_id": event.id, "partner_id": self.thomas.id}
        )
        registration.state = "open"
        data = self.thomas.with_user(user).get_partner_context_data("involvement")
        self.assertEqual(
            [line["name"] for line in data["activities"]["lines"]], ["Concert"]
        )
        self.assertIn("Event tasks", data["hidden"])
        self.assertNotIn("Activities", data["hidden"])
