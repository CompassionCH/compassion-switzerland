#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from dateutil.relativedelta import relativedelta

from odoo import _, fields, models
from odoo.exceptions import AccessError
from odoo.tools import format_date

FOLLOWUP_MONTHS = 12
FOLLOWUP_LINES = 5
FOLLOWUP_COMMUNICATION_LINES = 10
FOLLOWUP_SETTINGS = (
    "global_communication_delivery_preference",
    "letter_delivery_preference",
    "photo_delivery_preference",
    "thankyou_preference",
    "tax_certificate",
    "birthday_reminder",
    "sponsorship_anniversary_card",
)
FOLLOWUP_MAILING_SENT = ("sent", "open", "reply", "bounce")
FOLLOWUP_MAILING_OPENED = ("open", "reply")
FOLLOWUP_MEDICAL_SURVEYS = (
    "muskathlon.muskathlon_form",
    "website_switzerland.group_visit_medical_survey",
)


class ResPartner(models.Model):
    """Preferences and follow-up context of the partner form (roadmap D8.10):
    how to reach the partner, what it wants to receive, and what we are still
    handling for it."""

    _inherit = "res.partner"  # pylint: disable=consider-merging-classes-inherited

    def _context_followup(self):
        """Data of the context. The settings are fields of the form: only
        their default values come from here. Each part is read on its own, so
        that a part the user may not read doesn't hide the others."""
        data = {
            "defaults": self.default_get(FOLLOWUP_SETTINGS),
            "unsubscribed": self._followup_unsubscribed(),
            "segment": self.primary_segment_id.name or "",
        }
        for name, method in (
            ("requests", self._followup_open_requests),
            ("closed_requests", self._followup_closed_requests),
            ("communications", self._followup_communications),
            ("mailings", self._followup_mailings),
            ("surveys", self._followup_surveys),
            ("members", self._followup_members),
            ("figures", self._followup_figures),
        ):
            try:
                data[name] = method()
            except AccessError:
                data[name] = {"no_access": True}
        return data

    def _followup_since(self):
        return fields.Datetime.now() - relativedelta(months=FOLLOWUP_MONTHS)

    def _followup_date(self, moment):
        """Day of a datetime, in the time zone of the user."""
        if not moment:
            return ""
        return format_date(
            self.env, fields.Datetime.context_timestamp(self, moment).date()
        )

    def _followup_unsubscribed(self):
        """The last mailing list the partner unsubscribed from, or False. Such
        a partner gets no newsletter, even when it is not marked as opted out.
        Read as superuser: only the users of the mailings may read the
        subscriptions, and everyone needs the warning."""
        subscriptions = (
            self.env["mailing.subscription"]
            .sudo()
            .search(
                [
                    ("contact_id.partner_id", "=", self.id),
                    ("opt_out", "=", True),
                    ("list_id.active", "=", True),
                ]
            )
        )
        if not subscriptions:
            return False
        last = subscriptions.sorted(
            lambda s: s.opt_out_datetime or fields.Datetime.from_string("1970-01-01")
        )[-1]
        return {
            "list": last.list_id.name,
            "date": self._followup_date(last.opt_out_datetime),
        }

    def action_resubscribe(self):
        """Subscribe the partner again to its mailing lists. The value is
        written even when the partner is not marked as opted out: the write of
        partner_compassion carries it over to the subscriptions."""
        self.ensure_one()
        return self.write({"opt_out": False})

    def _followup_request_domain(self):
        return [("partner_id", "=", self.id)]

    def _followup_request_line(self, request):
        return {
            "id": request.id,
            "name": request.name or "",
            "category": request.categ_id.name or "",
            "date": self._followup_date(request.date),
            "stage": request.stage_id.name or "",
            "user": request.user_id.name or "",
        }

    def _followup_open_requests(self):
        return [self._followup_request_line(r) for r in self._open_requests()]

    def _followup_closed_requests(self):
        """The last requests closed, among those of the last 12 months."""
        requests = self.env["crm.claim"].search(
            self._followup_request_domain()
            + [
                ("date", ">=", self._followup_since()),
                ("id", "not in", [r.id for r in self._open_requests()]),
            ],
            order="date desc, id desc",
            limit=FOLLOWUP_LINES,
        )
        return {
            "lines": [self._followup_request_line(request) for request in requests],
            "total": self.env["crm.claim"].search_count(
                self._followup_request_domain()
            ),
            "can_create": self.env["crm.claim"].has_access("create"),
        }

    def _followup_communication_domain(self):
        """Communications waiting for us: the pending ones, and the ones that
        failed in the last 12 months."""
        return [
            ("partner_id", "=", self.id),
            "|",
            ("state", "=", "pending"),
            "&",
            ("state", "=", "failure"),
            ("date", ">=", self._followup_since()),
        ]

    def _followup_communications(self):
        job_obj = self.env["partner.communication.job"]
        domain = self._followup_communication_domain()
        jobs = job_obj.search(
            domain, order="date desc, id desc", limit=FOLLOWUP_COMMUNICATION_LINES
        )
        return {
            "lines": [
                {
                    "id": job.id,
                    "name": job.config_id.name or job.subject or "",
                    "date": self._followup_date(job.date),
                    "send_mode": job.send_mode or "",
                    "failed": job.state == "failure",
                    "user": job.user_id.name or "",
                }
                for job in jobs
            ],
            "more": job_obj.search_count(domain) - len(jobs),
        }

    def _followup_mailing_domain(self):
        return [
            ("partner_id", "=", self.id),
            ("trace_status", "in", FOLLOWUP_MAILING_SENT),
        ]

    def _followup_mailings(self):
        """The last mailings. Read as superuser: the history panel already
        shows them to everyone, only their list needs the mailing rights."""
        trace_obj = self.env["mailing.trace"].sudo()
        domain = self._followup_mailing_domain()
        traces = trace_obj.search(
            domain, order="create_date desc, id desc", limit=FOLLOWUP_LINES
        )
        last_opened = trace_obj.search(
            domain + [("open_datetime", "!=", False)],
            order="open_datetime desc",
            limit=1,
        )
        return {
            "lines": [
                {
                    "id": trace.id,
                    "name": trace.mass_mailing_id.subject or "",
                    "date": self._followup_date(
                        trace.sent_datetime or trace.create_date
                    ),
                    "status": "opened"
                    if trace.trace_status in FOLLOWUP_MAILING_OPENED
                    else trace.trace_status,
                }
                for trace in traces
            ],
            "total": trace_obj.search_count(domain),
            "last_opened": self._followup_date(last_opened.open_datetime),
            "can_open": self.env["mailing.trace"].has_access("read"),
        }

    def _followup_survey_domain(self):
        """Answered surveys, without the medical ones."""
        medical = [
            survey.id
            for survey in (
                self.env.ref(xmlid, raise_if_not_found=False)
                for xmlid in FOLLOWUP_MEDICAL_SURVEYS
            )
            if survey
        ]
        return [
            ("partner_id", "=", self.id),
            ("state", "=", "done"),
            ("test_entry", "=", False),
            ("survey_id", "not in", medical),
        ]

    def _followup_survey_count(self):
        return (
            self.env["survey.user_input"]
            .sudo()
            .search_count(self._followup_survey_domain())
        )

    def _followup_surveys(self):
        """The surveys answered: everyone sees which ones, the answers open
        only for the users who may read them."""
        answers = (
            self.env["survey.user_input"]
            .sudo()
            .search(
                self._followup_survey_domain(),
                order="create_date desc, id desc",
                limit=FOLLOWUP_LINES,
            )
        )
        return {
            "lines": [
                {
                    "id": answer.id,
                    "name": answer.survey_id.title or "",
                    "date": self._followup_date(
                        answer.end_datetime or answer.create_date
                    ),
                }
                for answer in answers
            ],
            "total": self._followup_survey_count(),
            "can_open": self.env["survey.user_input"].has_access("read"),
        }

    def _followup_members(self):
        """Settings of each member of a supporter group, as they are: which
        one wins over the group is open (roadmap D5.4)."""
        if self.partner_kind != "supporter_group":
            return []
        members = self.child_ids.filtered(
            lambda child: child._is_supporter_group_member()
        )
        requests_shown = self.env["crm.claim"].has_access("read")
        return [
            {
                "id": member.id,
                "name": member.firstname or member.name or "",
                "email": member.email or "",
                "communications": member.global_communication_delivery_preference,
                "letters": member.letter_delivery_preference,
                "opted_out": bool(member.opt_out or member._followup_unsubscribed()),
                "requests": len(member._open_requests()) if requests_shown else 0,
            }
            for member in members
        ]

    def _followup_figures(self):
        """Key figures of the last 12 months, shown only when not 0."""
        figures = [self._followup_communication_figure()]
        figures.append(self._followup_mailing_figure())
        if self.env["crm.claim"].has_access("read"):
            figures.append(self._followup_request_figure())
        surveys = self._followup_survey_count()
        if surveys:
            figures.append(
                self._involvement_figure(
                    "surveys",
                    _("Surveys answered"),
                    surveys,
                    "",
                    self.env["survey.user_input"].has_access("read")
                    and "action_view_followup_surveys",
                )
            )
        return [figure for figure in figures if figure]

    def _followup_sent_communication_domain(self):
        return [
            ("partner_id", "=", self.id),
            ("state", "=", "done"),
            ("sent_date", ">=", self._followup_since()),
        ]

    def _followup_communication_figure(self):
        groups = dict(
            self.env["partner.communication.job"]._read_group(
                self._followup_sent_communication_domain(), ["send_mode"], ["__count"]
            )
        )
        total = sum(groups.values())
        if not total:
            return False
        both = groups.get("both", 0)
        emails = groups.get("digital", 0) + both
        papers = groups.get("physical", 0) + both
        messages = groups.get("sms", 0)
        details = []
        if emails:
            details.append(_("%s by e-mail", emails))
        if papers:
            details.append(_("%s on paper", papers))
        if messages:
            details.append(_("%s by SMS", messages))
        return self._involvement_figure(
            "communications",
            _("Communications, 12 months"),
            total,
            " · ".join(details),
            "action_view_followup_communications",
        )

    def _followup_mailing_figure(self):
        groups = dict(
            self.env["mailing.trace"]
            .sudo()
            ._read_group(
                self._followup_mailing_domain()
                + [("create_date", ">=", self._followup_since())],
                ["trace_status"],
                ["__count"],
            )
        )
        total = sum(groups.values())
        if not total:
            return False
        opened = sum(groups.get(status, 0) for status in FOLLOWUP_MAILING_OPENED)
        return self._involvement_figure(
            "mailings",
            _("Mailings, 12 months"),
            total,
            _("%s opened", opened) if opened else _("none opened"),
            self.env["mailing.trace"].has_access("read")
            and "action_view_followup_mailings",
        )

    def _followup_request_figure(self):
        total = self.env["crm.claim"].search_count(
            self._followup_request_domain() + [("date", ">=", self._followup_since())]
        )
        waiting = len(self._open_requests())
        if not total and not waiting:
            return False
        return self._involvement_figure(
            "requests",
            _("Requests, 12 months"),
            total,
            _("%s open", waiting) if waiting else _("none open"),
            "action_view_followup_requests",
        )

    def action_view_followup_communications(self):
        return self._sponsorship_action(
            _("Communications of %s", self.name),
            "partner.communication.job",
            self._followup_sent_communication_domain(),
        )

    def action_view_pending_communications(self):
        return self._sponsorship_action(
            _("Communications to check"),
            "partner.communication.job",
            self._followup_communication_domain(),
        )

    def action_view_followup_mailings(self):
        return self._sponsorship_action(
            _("Mailings of %s", self.name),
            "mailing.trace",
            self._followup_mailing_domain(),
        )

    def action_view_followup_requests(self):
        return self._sponsorship_action(
            _("Requests of %s", self.name),
            "crm.claim",
            self._followup_request_domain(),
            default_partner_id=self.id,
        )

    def action_view_followup_surveys(self):
        return self._sponsorship_action(
            _("Surveys of %s", self.name),
            "survey.user_input",
            self._followup_survey_domain(),
        )
