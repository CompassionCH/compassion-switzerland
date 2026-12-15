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
    """Exchange history panel of the partner form by context (D8.3)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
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
        # The usual partner form keeps the standard chatter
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
        # The partner was created today: nothing older to load
        self.assertFalse(history["has_older"])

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
        # Refreshing the first page keeps the older page loaded
        self.thomas.refresh_exchange_history()
        self.assertEqual(self.thomas.last_interaction_fetch_page, 1)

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
        # A rule on the partner about donations
        config = config_obj.new({"model_id": model_obj._get_id("res.partner")})
        self.assertEqual(
            self.thomas._history_communication_context(config, config), "donations"
        )

    def test_access(self):
        """A user who can't read the partner can't read its history."""
        portal = new_test_user(
            self.env, login="exchange_history_portal", groups="base.group_portal"
        )
        with self.assertRaises(AccessError):
            self.thomas.with_user(portal).get_exchange_history()
        with self.assertRaises(AccessError):
            self.thomas.with_user(portal).refresh_exchange_history()
