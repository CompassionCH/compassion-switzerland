#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from dateutil.relativedelta import relativedelta

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

DELIVERY = "global_communication_delivery_preference"


@tagged("post_install", "-at_install")
class TestFollowupContext(TransactionCase):
    """Preferences and follow-up context of the partner form."""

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
        cls.now = fields.Datetime.now()
        cls.paul = cls.env["res.partner"].create(
            {
                "firstname": "Paul",
                "lastname": "Rochat",
                "email": "paul.rochat@example.com",
            }
        )
        cls.config = cls.env["partner.communication.config"].create(
            {
                "name": "Follow-up test",
                "model_id": cls.env.ref("base.model_res_partner").id,
                "send_mode": "physical",
                "forbid_merging": True,
            }
        )
        cls.plain_user = new_test_user(
            cls.env, login="followup_context_plain", groups="base.group_user"
        )

    @classmethod
    def _force(cls, record, **vals):
        """Write columns directly: the state and the dates of a record are set
        by its workflow."""
        assignments = ", ".join(f'"{name}" = %s' for name in vals)
        cls.env.flush_all()
        cls.env.cr.execute(
            f'UPDATE "{record._table}" SET {assignments} WHERE id = %s',
            [*vals.values(), record.id],
        )
        cls.env.invalidate_all()

    @classmethod
    def _request(cls, name, months=0, closed=False):
        request = cls.env["crm.claim"].create(
            {
                "name": name,
                "partner_id": cls.paul.id,
                "date": cls.now - relativedelta(months=months),
            }
        )
        stage = "crm_claim.stage_claim2" if closed else "crm_claim.stage_claim1"
        cls._force(request, stage_id=cls.env.ref(stage).id)
        return request

    @classmethod
    def _communication(cls, state, months=0, send_mode="physical"):
        job = (
            cls.env["partner.communication.job"]
            .with_context(default_auto_send=False)
            .create(
                {
                    "config_id": cls.config.id,
                    "partner_id": cls.paul.id,
                    "object_ids": str(cls.paul.id),
                    "auto_send": False,
                }
            )
        )
        moment = cls.now - relativedelta(months=months)
        cls._force(job, state=state, send_mode=send_mode, date=moment, sent_date=moment)
        return job

    @classmethod
    def _mailing(cls, status, days):
        mailing = cls.env["mailing.mailing"].create(
            {
                "subject": f"Newsletter {status}",
                "mailing_model_id": cls.env.ref("base.model_res_partner").id,
            }
        )
        trace = cls.env["mailing.trace"].create(
            {
                "mass_mailing_id": mailing.id,
                "model": "res.partner",
                "res_id": cls.paul.id,
                "email": cls.paul.email,
            }
        )
        moment = cls.now - relativedelta(days=days)
        cls._force(
            trace,
            trace_status=status,
            create_date=moment,
            sent_datetime=moment,
            open_datetime=moment if status == "open" else None,
        )
        return trace

    @classmethod
    def _survey_answer(cls, survey, state="done"):
        return cls.env["survey.user_input"].create(
            {"survey_id": survey.id, "partner_id": cls.paul.id, "state": state}
        )

    @classmethod
    def _subscription(cls, **vals):
        mailing_list = cls.env["mailing.list"].create({"name": "Test newsletter"})
        contact = cls.env["mailing.contact"].create(
            {
                "name": "Paul Rochat",
                "email": cls.paul.email,
                "partner_id": cls.paul.id,
                "subscription_ids": [Command.create({"list_id": mailing_list.id})],
            }
        )
        contact.subscription_ids.write(vals)
        return contact.subscription_ids

    def _data(self, partner=None, user=None):
        partner = partner or self.paul
        if user:
            partner = partner.with_user(user)
        return partner.get_partner_context_data("followup")

    def _figures(self, **kwargs):
        return {
            figure["key"]: (figure["value"], figure["detail"])
            for figure in self._data(**kwargs)["figures"]
        }

    def test_nothing(self):
        data = self._data()
        self.assertEqual(data["requests"], [])
        self.assertEqual(data["communications"], {"lines": [], "more": 0})
        self.assertEqual(data["figures"], [])
        self.assertFalse(data["unsubscribed"])
        self.assertEqual(data["members"], [])

    def test_defaults(self):
        """The form marks what differs from the defaults of a new partner."""
        defaults = self._data()["defaults"]
        self.assertEqual(defaults[DELIVERY], "auto_digital")
        self.assertEqual(defaults["photo_delivery_preference"], "both")
        self.assertEqual(defaults["tax_certificate"], "default")
        self.assertTrue(defaults["birthday_reminder"])

    def test_requests(self):
        """An open request shows whatever its date, a closed one for 12
        months, and all of them open from the list."""
        opened = self._request("Old and open", months=20)
        closed = self._request("Closed", months=2, closed=True)
        self._request("Closed long ago", months=20, closed=True)
        data = self._data()
        self.assertEqual([r["id"] for r in data["requests"]], [opened.id])
        self.assertEqual(
            [r["id"] for r in data["closed_requests"]["lines"]], [closed.id]
        )
        self.assertEqual(data["closed_requests"]["total"], 3)
        self.assertEqual(self._figures()["requests"], ("1", "1 open"))

    def test_communications(self):
        """To check: every pending one, the failed ones for 12 months only."""
        pending = self._communication("pending", months=20)
        failed = self._communication("failure", months=1)
        self._communication("failure", months=20)
        self._communication("done", months=1)
        self._communication("done", months=1, send_mode="digital")
        self._communication("done", months=20)
        data = self._data()
        self.assertEqual(
            [(job["id"], job["failed"]) for job in data["communications"]["lines"]],
            [(failed.id, True), (pending.id, False)],
        )
        self.assertEqual(
            self._figures()["communications"], ("2", "1 by e-mail · 1 on paper")
        )

    def test_mailings(self):
        opened = self._mailing("open", days=40)
        sent = self._mailing("sent", days=10)
        self._mailing("outgoing", days=1)
        mailings = self._data()["mailings"]
        self.assertEqual(
            [(line["id"], line["status"]) for line in mailings["lines"]],
            [(sent.id, "sent"), (opened.id, "opened")],
        )
        self.assertEqual(mailings["total"], 2)
        self.assertTrue(mailings["last_opened"])
        self.assertEqual(self._figures()["mailings"], ("2", "1 opened"))

    def test_surveys(self):
        """Only the answered surveys show, never the medical ones."""
        survey_obj = self.env["survey.survey"]
        feedback = survey_obj.create({"title": "Feedback"})
        medical = survey_obj.create({"title": "Medical"})
        self.env["ir.model.data"].search(
            [
                ("module", "=", "website_switzerland"),
                ("name", "=", "group_visit_medical_survey"),
            ]
        ).unlink()
        self.env["ir.model.data"].create(
            {
                "module": "website_switzerland",
                "name": "group_visit_medical_survey",
                "model": "survey.survey",
                "res_id": medical.id,
            }
        )
        answer = self._survey_answer(feedback)
        self._survey_answer(feedback, state="new")
        self._survey_answer(medical)
        surveys = self._data()["surveys"]
        self.assertEqual([line["id"] for line in surveys["lines"]], [answer.id])
        self.assertEqual(self._figures()["surveys"][0], "1")
        overview = self.paul.get_partner_context_data("overview")
        self.assertEqual(overview["followup"]["surveys"], 1)

    def test_unsubscribed(self):
        """A partner who left a list is shown as unsubscribed, in the overview
        too, until it is subscribed again."""
        subscription = self._subscription(opt_out=True)
        self.assertFalse(self.paul.opt_out)
        self.assertEqual(self._data()["unsubscribed"]["list"], "Test newsletter")
        overview = self.paul.get_partner_context_data("overview")
        self.assertTrue(overview["followup"]["unsubscribed"])
        self.paul.action_resubscribe()
        overview = self.paul.get_partner_context_data("overview")
        self.assertIs(overview["followup"]["unsubscribed"], False)
        self.assertFalse(subscription.opt_out)
        self.assertFalse(self._data()["unsubscribed"])

    def test_plain_user(self):
        """Without the rights on the requests, the mailings and the surveys, they
        are hidden and named in the note."""
        self._request("Secret")
        self._mailing("sent", days=10)
        self._survey_answer(self.env["survey.survey"].create({"title": "Feedback"}))
        self._subscription(opt_out=True)
        data = self._data(user=self.plain_user)
        for part in (
            "requests",
            "closed_requests",
            "mailings",
            "surveys",
            "unsubscribed",
        ):
            self.assertEqual(data[part], {"no_access": True}, part)
        self.assertEqual(
            data["hidden"],
            ["Requests", "Mailings", "Newsletter subscriptions", "Surveys"],
        )
        self.assertEqual(data["figures"], [])
        overview = self.paul.with_user(self.plain_user).get_partner_context_data(
            "overview"
        )
        self.assertIsNone(overview["followup"]["unsubscribed"])
        with self.assertRaises(AccessError):
            self.paul.with_user(self.plain_user).action_resubscribe()

    def test_nothing_hidden(self):
        """No note for a user who may read everything."""
        user = new_test_user(
            self.env,
            login="followup_context_reader",
            groups="base.group_user,sales_team.group_sale_salesman,"
            "mass_mailing.group_mass_mailing_user,survey.group_survey_user",
        )
        self._mailing("sent", days=10)
        self._subscription(opt_out=True)
        data = self._data(user=user)
        self.assertEqual(data["hidden"], [])
        self.assertEqual(len(data["mailings"]["lines"]), 1)
        self.assertTrue(data["unsubscribed"]["list"])

    def test_members_of_a_plain_user(self):
        """The members show without what the user may not read, never as "yes"
        nor as no request."""
        group = self.env["res.partner"].create(
            {"name": "Rochat", "partner_kind": "supporter_group"}
        )
        self.paul.parent_id = group
        self._subscription(opt_out=True)
        (member,) = self._data(partner=group, user=self.plain_user)["members"]
        self.assertEqual(member["newsletter"], "hidden")
        self.assertIs(member["requests"], False)

    def test_supporter_group(self):
        """A supporter group shows the settings of its members."""
        group = self.env["res.partner"].create(
            {"name": "Rochat", "partner_kind": "supporter_group"}
        )
        self.paul.write({"parent_id": group.id, DELIVERY: "physical", "opt_out": True})
        self._request("Of the member")
        data = self._data(partner=group)
        self.assertEqual(data["requests"], [])
        (member,) = data["members"]
        self.assertEqual(member["id"], self.paul.id)
        self.assertEqual(member["communications"], "physical")
        self.assertEqual(member["newsletter"], "no")
        self.assertEqual(member["requests"], 1)

    def test_lists(self):
        """Each figure opens a list of what it counts."""
        self._request("Open")
        self._communication("done", months=1)
        self._mailing("sent", days=10)
        for figure in self._data()["figures"]:
            action = getattr(self.paul, figure["action"])()
            count = self.env[action["res_model"]].search_count(action["domain"])
            self.assertEqual(count, 1, figure["key"])
