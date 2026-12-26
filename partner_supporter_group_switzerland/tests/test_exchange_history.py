#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from dateutil.relativedelta import relativedelta
from markupsafe import Markup

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

RECENT_CALL = "The sponsor called about the letter of the child"
OLD_VISIT = "The sponsor came to the office"


@tagged("post_install", "-at_install")
class TestExchangeHistory(TransactionCase):
    """Exchange history panel of the partner form by context."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(
            context=dict(cls.env.context, lang="en_US", tracking_disable=True)
        )
        cls.thomas = cls.env["res.partner"].create(
            {
                "firstname": "Thomas",
                "lastname": "Zingg",
                "email": "thomas.zingg.history@example.org",
            }
        )
        now = fields.Datetime.now()
        interaction_obj = cls.env["partner.log.other.interaction"]
        cls.recent_call = interaction_obj.create(
            {
                "partner_id": cls.thomas.id,
                "subject": RECENT_CALL,
                "communication_type": "Phone",
                "direction": "in",
                "date": now - relativedelta(days=10),
            }
        )
        cls.old_visit = interaction_obj.create(
            {
                "partner_id": cls.thomas.id,
                "subject": OLD_VISIT,
                "communication_type": "Other",
                "other_type": "Visit at the office",
                "direction": "in",
                "date": now - relativedelta(years=3),
            }
        )
        cls.user = new_test_user(
            cls.env, login="exchange_history_user", groups="base.group_user"
        )

    def _line(self, lines, subject):
        found = [line for line in lines if line["subject"] == subject]
        self.assertEqual(len(found), 1, f"{subject} should be listed once")
        return found[0]

    def test_form_replaces_chatter(self):
        """The form keeps its chatter node, rendered by its own view."""
        arch = self.env["res.partner"].get_view(
            self.env.ref(
                "partner_supporter_group_switzerland.view_partner_form_context"
            ).id,
            "form",
        )["arch"]
        self.assertIn('js_class="partner_context_form"', arch)
        self.assertIn("<chatter", arch)
        usual = self.env["res.partner"].get_view(
            self.env.ref("base.view_partner_form").id, "form"
        )["arch"]
        self.assertNotIn("partner_context_form", usual)

    def test_first_page_reads_the_cache(self):
        """The form opens on the cache as it is, then asks for a refresh."""
        self.thomas.reset_interactions()
        history = self.thomas.get_exchange_history()
        self.assertTrue(history["stale"])
        self.assertEqual(
            [item["key"] for item in history["filters"]],
            ["all", "sponsorship", "donations", "followup", "involvement"],
        )
        self.assertFalse(
            [line for line in history["lines"] if line.get("resume_id")],
            "Reading the first page must not fetch the interactions",
        )

        history = self.thomas.with_user(self.user).refresh_exchange_history()
        self.assertFalse(history["stale"])
        line = self._line(history["lines"], RECENT_CALL)
        self.assertEqual(line["kind"], "in")
        self.assertEqual(line["type"], "Phone")
        self.assertEqual(line["contexts"], ["followup"])
        self.assertTrue(line["resume_id"])
        self.assertNotIn(OLD_VISIT, [line["subject"] for line in history["lines"]])

    def test_older_page(self):
        """An older page is fetched into the cache when it is asked for."""
        self.thomas.reset_interactions()
        self.thomas.refresh_exchange_history()
        history = self.thomas.get_exchange_history(page=1)
        self.assertEqual(history["page"], 1)
        line = self._line(history["lines"], OLD_VISIT)
        self.assertEqual(line["other_type"], "Visit at the office")
        self.assertEqual(self.thomas.last_interaction_fetch_page, 1)
        self.assertNotIn("filters", history)
        self.thomas.refresh_exchange_history()
        self.assertEqual(self.thomas.last_interaction_fetch_page, 1)

    def test_older_than_the_partner(self):
        """The older exchanges of a partner recorded after them (import, merge)
        can be reached, and nothing is offered once they are all shown."""
        self.assertTrue(self.thomas.refresh_exchange_history()["has_older"])
        self.assertFalse(self.thomas.get_exchange_history(page=1)["has_older"])
        self.old_visit.unlink()
        self.assertFalse(self.thomas.refresh_exchange_history()["has_older"])
        note = self.thomas.message_post(
            body="Met at a concert",
            subtype_xmlid="mail.mt_note",
            message_type="comment",
        )
        note.date = fields.Datetime.now() - relativedelta(years=3)
        self.assertTrue(self.thomas.get_exchange_history()["has_older"])

    def test_notes_and_messages(self):
        """Notes and messages posted on the partner are in every context."""
        self.thomas.message_post(
            body=Markup("<p>Interested in a sponsor trip in 2027</p><p>Call back</p>"),
            subtype_xmlid="mail.mt_note",
            message_type="comment",
        )
        self.thomas.message_post(
            body=Markup("<p>Thank you for the news</p>"),
            subject="News of Kofi",
            author_id=self.thomas.id,
            subtype_xmlid="mail.mt_comment",
            message_type="comment",
        )
        lines = self.thomas.get_exchange_history()["lines"]
        note = self._line(lines, "Interested in a sponsor trip in 2027")
        self.assertEqual(note["kind"], "note")
        self.assertEqual(note["contexts"], ["all"])
        self.assertIn("Call back", note["body"])
        message = self._line(lines, "News of Kofi")
        self.assertEqual(message["kind"], "in")
        self.assertEqual(message["type"], "Message")

    def test_log_call(self):
        """The Log call button of the panel opens the call form of
        crm_compassion, done, for the partner."""
        action = self.thomas.log_call()
        self.assertEqual(action["res_model"], "crm.phonecall")
        self.assertEqual(action["target"], "new")
        self.assertEqual(action["context"]["default_partner_id"], self.thomas.id)
        self.assertEqual(action["context"]["default_state"], "done")

    def test_activities(self):
        self.thomas.activity_schedule(
            "mail.mail_activity_data_todo",
            summary="Call back about the trip",
            user_id=self.user.id,
        )
        activities = self.thomas.get_exchange_history()["activities"]
        self.assertEqual(
            [activity["name"] for activity in activities], ["Call back about the trip"]
        )
        self.assertEqual(activities[0]["user"], self.user.name)

    def test_communication_contexts(self):
        """The context of a communication comes from the model of its rule."""
        config_obj = self.env["partner.communication.config"]
        model_obj = self.env["ir.model"]
        expected = {
            "recurring.contract": "sponsorship",
            "account.move.line": "donations",
            "event.registration": "involvement",
            "res.partner": "followup",
        }
        for model, context in expected.items():
            config = config_obj.new({"model_id": model_obj._get_id(model)})
            self.assertEqual(
                self.thomas._history_communication_context(config), context, model
            )
        config = config_obj.new({"model_id": model_obj._get_id("res.partner")})
        self.assertEqual(
            self.thomas._history_communication_context(config, config), "donations"
        )

    def _create_group(self):
        """A supporter group of two spouses sharing a mailbox, and their son."""
        partner_obj = self.env["res.partner"]
        group = partner_obj.create(
            {
                "lastname": "Keller",
                "partner_kind": "supporter_group",
                "email": "keller.history@example.org",
            }
        )
        anna, peter, luca = partner_obj.create(
            [
                {
                    "firstname": firstname,
                    "lastname": "Keller",
                    "parent_id": group.id,
                    "type": "contact",
                    "email": email,
                }
                for firstname, email in (
                    ("Anna", "keller.history@example.org"),
                    ("Peter", "keller.history@example.org"),
                    ("Luca", "luca.history@example.org"),
                )
            ]
        )
        interaction_obj = self.env["partner.log.other.interaction"]
        for partner in (group, anna, peter, luca):
            interaction_obj.create(
                {
                    "partner_id": partner.id,
                    "subject": f"Call of {partner.firstname or 'the group'}",
                    "communication_type": "Phone",
                    "direction": "in",
                    "date": fields.Datetime.now() - relativedelta(days=5),
                }
            )
        return group, anna, peter, luca

    def test_group_shows_members(self):
        """A supporter group shows the exchanges of its members once each, with
        the person they concern, even when they share a mailbox."""
        group, anna, peter, luca = self._create_group()
        luca.message_post(
            body="Wants to write himself",
            subtype_xmlid="mail.mt_note",
            message_type="comment",
        )
        luca.activity_schedule(
            "mail.mail_activity_data_todo", summary="Call Luca", user_id=self.user.id
        )
        history = group.with_user(self.user).refresh_exchange_history()
        self.assertFalse(history["stale"])
        self.assertEqual(
            [(contact["id"], contact["name"]) for contact in history["contacts"]],
            [
                (group.id, group.name),
                *[(m.id, m.firstname) for m in group.child_ids],
            ],
        )
        for partner, subject in (
            (group, "Call of the group"),
            (anna, "Call of Anna"),
            (peter, "Call of Peter"),
            (luca, "Call of Luca"),
            (luca, "Wants to write himself"),
        ):
            line = self._line(history["lines"], subject)
            self.assertEqual(line["contact_id"], partner.id, subject)
        self.assertEqual(
            [(a["name"], a["contact_id"]) for a in history["activities"]],
            [("Call Luca", luca.id)],
        )

    def test_group_is_stale_with_a_member(self):
        """A member whose resume is old makes the history of the group old."""
        group, anna, *_others = self._create_group()
        self.assertFalse(group.refresh_exchange_history()["stale"])
        anna.reset_interactions()
        self.assertTrue(group.get_exchange_history()["stale"])

    def test_group_older_page(self):
        """The older pages of the members are fetched with the group's."""
        group, _anna, _peter, luca = self._create_group()
        self.env["partner.log.other.interaction"].create(
            {
                "partner_id": luca.id,
                "subject": OLD_VISIT,
                "communication_type": "Phone",
                "direction": "in",
                "date": fields.Datetime.now() - relativedelta(years=3),
            }
        )
        group.refresh_exchange_history()
        line = self._line(group.get_exchange_history(page=1)["lines"], OLD_VISIT)
        self.assertEqual(line["contact_id"], luca.id)

    def test_member_shows_its_group(self):
        """A member shows the exchanges of its supporter group, not the ones of
        the other members, even through the mailbox of the group."""
        group, _anna, _peter, luca = self._create_group()
        history = luca.refresh_exchange_history()
        self.assertEqual(
            [contact["id"] for contact in history["contacts"]], [luca.id, group.id]
        )
        self.assertCountEqual(
            [line["subject"] for line in history["lines"] if line.get("resume_id")],
            ["Call of Luca", "Call of the group"],
        )

    def test_member_sharing_a_mailbox(self):
        """A member doesn't show the exchanges of the other member who shares
        its mailbox."""
        _group, anna, _peter, _luca = self._create_group()
        history = anna.refresh_exchange_history()
        self.assertCountEqual(
            [line["subject"] for line in history["lines"] if line.get("resume_id")],
            ["Call of Anna", "Call of the group"],
        )

    def test_request_without_partner(self):
        """An exchange linked to no partner, received from the shared mailbox,
        is shown once, for the supporter group."""
        group, *_members = self._create_group()
        claim = self.env["crm.claim"].create(
            {
                "name": "Question about the magazine",
                "email_from": group.email,
                "date": fields.Datetime.now() - relativedelta(days=2),
            }
        )
        claim.partner_id = False
        lines = group.refresh_exchange_history()["lines"]
        found = [line for line in lines if "about the magazine" in line["subject"]]
        self.assertEqual([line["contact_id"] for line in found], [group.id])

    def test_mailing_to_a_mailing_contact(self):
        """A mailing sent to the mailing contact of a member is the one of this
        member, not of the other who shares its mailbox."""
        group, anna, peter, _luca = self._create_group()
        contact = self.env["mailing.contact"].create(
            {"name": peter.name, "email": peter.email, "partner_id": peter.id}
        )
        mailing = self.env["mailing.mailing"].create(
            {
                "subject": "News of December",
                "mailing_model_id": self.env["ir.model"]._get_id("mailing.contact"),
            }
        )
        trace = self.env["mailing.trace"].create(
            {
                "mass_mailing_id": mailing.id,
                "model": "mailing.contact",
                "res_id": contact.id,
                "email": peter.email,
                "sent_datetime": fields.Datetime.now() - relativedelta(days=1),
                "trace_status": "sent",
            }
        )
        self.assertEqual(trace.partner_id, peter)
        line = self._line(group.refresh_exchange_history()["lines"], mailing.subject)
        self.assertEqual(line["contact_id"], peter.id)
        self.assertNotIn(
            mailing.subject,
            [line["subject"] for line in anna.refresh_exchange_history()["lines"]],
        )

    def test_member_of_an_unreadable_group(self):
        """A member keeps its own history when the user can't read its group."""
        group, _anna, _peter, luca = self._create_group()
        self._hide(group)
        history = luca.with_user(self.user).refresh_exchange_history()
        self.assertEqual(history["contacts"], [])
        self._line(history["lines"], "Call of Luca")

    def _hide(self, partner):
        self.env["ir.rule"].create(
            {
                "name": "Hide one partner",
                "model_id": self.env["ir.model"]._get_id("res.partner"),
                "domain_force": [("id", "!=", partner.id)],
            }
        )
        self.env.invalidate_all()

    def _calls(self, history):
        return {
            line["subject"]: line["contact_id"]
            for line in history["lines"]
            if line.get("resume_id")
        }

    def test_shared_mailbox_of_an_unreadable_group(self):
        """Without the right to read the group, the exchanges of the others who
        share the mailbox don't show under the name of the member."""
        group, anna, _peter, _luca = self._create_group()
        self._hide(group)
        history = anna.with_user(self.user).refresh_exchange_history()
        self.assertEqual(self._calls(history), {"Call of Anna": anna.id})

    def test_shared_mailbox_of_an_unreadable_member(self):
        """The exchanges of a member the user can't read don't show under the name
        of its group."""
        group, anna, peter, luca = self._create_group()
        self._hide(peter)
        history = group.with_user(self.user).refresh_exchange_history()
        self.assertEqual(
            self._calls(history),
            {
                "Call of the group": group.id,
                "Call of Anna": anna.id,
                "Call of Luca": luca.id,
            },
        )

    def test_shared_mailbox_of_an_archived_member(self):
        """The exchanges of an archived member don't show under the name of the
        other member who shares its mailbox."""
        _group, anna, peter, _luca = self._create_group()
        peter.active = False
        history = anna.refresh_exchange_history()
        self.assertEqual(
            {subject for subject in self._calls(history)},
            {"Call of Anna", "Call of the group"},
        )

    def test_unreadable_group_is_not_named(self):
        """The contexts of a member leave out a supporter group that the user may not
        read, and still show the rest."""
        group, anna, _peter, _luca = self._create_group()
        self._hide(group)
        member = anna.with_user(self.user)
        self.assertTrue(member._is_supporter_group_member())
        overview = member.get_partner_context_data("overview")
        self.assertFalse(overview["involvement"]["group"])
        self.assertFalse(member._donation_group())
        self.assertNotIn(group, member._donation_linked_partners())

    def test_portal_own_partner(self):
        """A portal user can read its own partner, but not what the form shows
        to the staff about it."""
        portal = new_test_user(
            self.env, login="context_portal_own", groups="base.group_portal"
        )
        partner = portal.partner_id.with_user(portal)
        partner.check_access("read")
        for method, args in (
            ("get_partner_context_data", ["overview"]),
            ("get_partner_context_data", ["donations"]),
            ("get_partner_donations", [2026]),
            ("get_exchange_history", []),
            ("refresh_exchange_history", []),
            ("get_partner_members", []),
        ):
            with self.subTest(method=method, args=args), self.assertRaises(AccessError):
                getattr(partner, method)(*args)
        self.assertEqual(partner.get_partner_membership(partner.id), {})

    def test_person_alone(self):
        """Nothing to filter by for a partner without a supporter group."""
        self.assertEqual(self.thomas.refresh_exchange_history()["contacts"], [])

    def test_access(self):
        """A user who can't read the partner can't read its history."""
        portal = new_test_user(
            self.env, login="exchange_history_portal", groups="base.group_portal"
        )
        with self.assertRaises(AccessError):
            self.thomas.with_user(portal).get_exchange_history()
        with self.assertRaises(AccessError):
            self.thomas.with_user(portal).refresh_exchange_history()
