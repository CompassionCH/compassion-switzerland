#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from textwrap import shorten

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import format_amount, format_date, html2plaintext

PARTNER_KINDS = [
    ("person", "Person"),
    ("supporter_group", "Supporter group"),
    ("organisation", "Organisation"),
    ("foundation", "Foundation"),
    ("association", "Association"),
    ("church", "Church"),
]
# The kinds that are companies in Odoo (is_company is set)
COMPANY_KINDS = ("organisation", "foundation", "association", "church")
# Partner form by context (roadmap section 8)
ACTIVE_SPONSORSHIP_STATES = ("waiting", "active", "mandate")
SPONSORSHIP_TYPES = ("S", "SC", "SWP", "CSP")
B2S = "Beneficiary To Supporter"
LIST_LIMIT = 5
DONATION_YEARS = 5
MEMBERS_SHOWN = 6

# Exchange history panel of the partner form (roadmap D8.3)
# Years in one page of the history: the pages of fetch_interactions
# (interaction_resume) cover two years each.
HISTORY_YEARS_PER_PAGE = 2
# The cache of the interaction resume is refreshed in the background when the
# form opens, unless it was fetched less than this many minutes ago.
HISTORY_REFRESH_MINUTES = 5
HISTORY_SUBJECT_LENGTH = 90
# Context of each entry, for the filters of the history. An entry shown in
# every context has the context "all".
# - Sources of the interaction resume other than the communications.
HISTORY_CONTEXT_OF_SOURCE = {
    "crm.claim": "followup",
    "crm.phonecall": "followup",
    "sms.sms": "followup",
    "mailing.trace": "followup",
    "partner.log.other.interaction": "followup",
}
# - Communications (partner.communication.job), by the model of their rule.
HISTORY_CONTEXT_OF_COMMUNICATION_MODEL = {
    "recurring.contract": "sponsorship",
    "correspondence": "sponsorship",
    "compassion.child": "sponsorship",
    "compassion.hold": "sponsorship",
    "sponsorship.gift": "sponsorship",
    "account.move": "donations",
    "account.move.line": "donations",
    "event.registration": "involvement",
    "crowdfunding.project": "involvement",
    "crowdfunding.participant": "involvement",
    "res.partner.zoom.session": "involvement",
    "res.partner.zoom.attendee": "involvement",
    "advocate.details": "involvement",
}
# - Communication rules on the partner that are about donations.
HISTORY_DONATION_COMMUNICATIONS = (
    "partner_communication_switzerland.tax_receipt_config",
    "partner_communication_switzerland.cc_tax_receipt_rule",
)
# - Everything else: communications on the partner (address change, account,
#   mailings...) are about preferences and follow-up.
HISTORY_DEFAULT_CONTEXT = "followup"
# Tracking states worth showing on a line of the history
HISTORY_PROBLEM_STATES = (
    "error",
    "deferred",
    "rejected",
    "spam",
    "unsub",
    "bounced",
    "soft-bounced",
    "canceled",
    "exception",
)
HISTORY_GOOD_STATES = ("opened", "replied")


class ResPartner(models.Model):
    _inherit = "res.partner"

    partner_kind = fields.Selection(
        PARTNER_KINDS,
        string="Partner kind",
        required=True,
        default="person",
        index=True,
        tracking=True,
        help="Person, supporter group (a couple or a family, parent of one "
        "contact per member), or one of the kinds of companies.",
    )

    @api.model
    def _kind_from_company_flag(self, is_company, kind=None):
        """Kind matching a change of is_company made without a kind."""
        if is_company and kind not in COMPANY_KINDS:
            return "organisation"
        if not is_company and kind in COMPANY_KINDS:
            return "person"
        return kind

    @api.model
    def _sync_kind_vals(self, vals, kind=None):
        """Keep partner_kind and is_company consistent in create/write values.

        The kind wins when given; otherwise a change of is_company (or of the
        company_type switch of the interface) moves the kind along.
        """
        vals = dict(vals)
        if vals.get("partner_kind"):
            vals["is_company"] = vals["partner_kind"] in COMPANY_KINDS
            vals.pop("company_type", None)
        else:
            if "is_company" in vals:
                is_company = vals["is_company"]
            elif "company_type" in vals:
                is_company = vals["company_type"] == "company"
            else:
                return vals
            new_kind = self._kind_from_company_flag(is_company, kind)
            if new_kind and new_kind != kind:
                vals["partner_kind"] = new_kind
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._sync_kind_vals(vals) for vals in vals_list])

    def write(self, vals):
        if "partner_kind" in vals or not ({"is_company", "company_type"} & set(vals)):
            return super().write(self._sync_kind_vals(vals))
        # A change of is_company alone: the new kind depends on each record
        for partner in self:
            super(ResPartner, partner).write(
                self._sync_kind_vals(vals, partner.partner_kind)
            )
        return True

    @api.onchange("partner_kind")
    def _onchange_partner_kind(self):
        self.is_company = self.partner_kind in COMPANY_KINDS

    @api.constrains("partner_kind", "parent_id")
    def _check_supporter_group(self):
        for partner in self:
            if partner.partner_kind == "supporter_group" and partner.parent_id:
                raise ValidationError(
                    _("A supporter group can't be attached to another partner.")
                )

    def _is_supporter_group_member(self):
        self.ensure_one()
        return self.parent_id.partner_kind == "supporter_group" and (
            self.type == "contact"
        )

    @api.depends("parent_id.partner_kind", "type")
    def _compute_commercial_partner(self):
        # A member of a supporter group keeps its own accounting: invoices,
        # tax receipts, thank-you letters, mandates and payment slips stay
        # on the member, as Odoo does for a company whose parent is a company.
        members = self.filtered(
            lambda p: not p.is_company and p._is_supporter_group_member()
        )
        for member in members:
            member.commercial_partner_id = member
        return super(ResPartner, self - members)._compute_commercial_partner()

    @api.depends("parent_id.partner_kind", "parent_id.lastname", "firstname", "lang")
    def _compute_complete_name(self):
        return super()._compute_complete_name()

    def _get_complete_name(self):
        self.ensure_one()
        if not self._is_supporter_group_member():
            return super()._get_complete_name()
        # "Family Zingg, Sandra": the label is the one of the partner title
        # Family, in the language of the user, else of the member.
        lang = self.env.context.get("lang") or self.lang
        family = self.env.ref(
            "partner_compassion.res_partner_title_family", raise_if_not_found=False
        )
        label = family.with_context(lang=lang).name if family else _("Family")
        group = self.sudo().parent_id
        group_name = group.lastname or group.name or ""
        name = self.firstname or self.name or ""
        return f"{label} {group_name}, {name}".strip()

    @api.depends("partner_kind", "member_ids")
    def _compute_is_church(self):
        # is_church follows the kind, so that its usages don't change
        for partner in self:
            partner.is_church = partner.partner_kind == "church"
            partner.church_member_count = len(partner.member_ids)

    def get_mailing_unit(self):
        """The partner that receives the mailings sent once per supporter
        group: the supporter group of a member, otherwise the partner itself.
        """
        units = self.browse()
        for partner in self:
            units |= (
                partner.parent_id if partner._is_supporter_group_member() else partner
            )
        return units

    ##########################################################################
    #                     PARTNER FORM BY CONTEXT                          #
    ##########################################################################
    # Each context of the form asks the server for a small summary, read
    # with the rights of the user. A context the user may not read returns
    # {"no_access": True}.

    def action_open_full_form(self):
        """Open the partner in the usual form, with all its fields and tabs."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.display_name,
            "res_model": "res.partner",
            "res_id": self.id,
            "view_mode": "form",
            "views": [(self.env.ref("base.view_partner_form").id, "form")],
            "target": "current",
        }

    @api.model
    def get_partner_membership(self, parent_id):
        """Foyer or company of a person, for the membership band of the header.

        The parent may be a value not saved yet, so it is given by id. Returns
        an empty dict when the parent is gone or the user cannot read it: the
        form then shows the usual field.
        """
        parent = self.browse(parent_id).exists()
        if not parent:
            return {}
        try:
            parent.check_access("read")
            return parent._membership_data([("type", "=", "contact")])
        except AccessError:
            return {}

    def get_partner_members(self):
        """Members, contacts and other addresses of a supporter group or a
        company, for the members band of its header."""
        self.ensure_one()
        self.check_access("read")
        return self._membership_data([])

    def _membership_data(self, domain):
        members = self.search(
            [("parent_id", "=", self.id), *domain],
            order="type, firstname, lastname, id",
        )
        return {
            "id": self.id,
            "kind": self.partner_kind,
            "name": self.display_name,
            "members": [
                {
                    "id": member.id,
                    "name": member.firstname
                    if member.firstname and member.lastname == self.lastname
                    else member.name,
                    "type": member.type,
                }
                for member in members[:MEMBERS_SHOWN]
            ],
            "count": len(members),
            "more": max(len(members) - MEMBERS_SHOWN, 0),
            "view_id": self.env.ref(
                "partner_supporter_group_switzerland.view_partner_form_context"
            ).id,
        }

    def action_add_member(self):
        """New member of a supporter group, contact of a company or e-mail
        alias of a person, in a form like the one of the contacts tab of the
        usual form. An e-mail alias copies the name of the person; only the
        members of a supporter group receive the communications."""
        self.ensure_one()
        group = self.partner_kind == "supporter_group"
        alias = self.partner_kind == "person"
        defaults = {
            "parent_id": self.id,
            "street": self.street,
            "street2": self.street2,
            "city": self.city,
            "state_id": self.state_id.id,
            "zip": self.zip,
            "country_id": self.country_id.id,
            "lang": self.lang,
            "user_id": self.user_id.id,
            "type": "email_alias" if alias else "contact",
            "partner_kind": "person",
            "title": self.title.id if alias else False,
            "firstname": self.firstname if alias else False,
            "lastname": self.lastname if alias or group else False,
            "name": self.name if alias else self.lastname if group else False,
            "email": False,
            "phone": False,
            "mobile": False,
            "opt_out": not group,
            "birthday_reminder": group,
            "global_communication_delivery_preference": "auto_digital"
            if group
            else "none",
            "photo_delivery_preference": "both" if group else "none",
            "letter_delivery_preference": "auto_digital" if group else "none",
            "tax_certificate": "default" if group else "no",
            "thankyou_preference": "auto_digital" if group else "none",
        }
        return {
            "type": "ir.actions.act_window",
            "name": _("New member")
            if group
            else _("New e-mail alias")
            if alias
            else _("New contact"),
            "res_model": "res.partner",
            "view_mode": "form",
            "views": [
                (
                    self.env.ref(
                        "partner_supporter_group_switzerland.view_partner_member_form"
                    ).id,
                    "form",
                )
            ],
            "target": "new",
            "context": {f"default_{key}": value for key, value in defaults.items()},
        }

    def action_view_members(self):
        """All members, contacts and other addresses of the partner."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.display_name,
            "res_model": "res.partner",
            "view_mode": "list,form",
            "domain": [("parent_id", "=", self.id)],
            "context": {"default_parent_id": self.id},
            "target": "current",
        }

    def action_view_church_members(self):
        """Members of the church: the partners whose church it is."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Church members"),
            "res_model": "res.partner",
            "view_mode": "list,form",
            "domain": [("church_id", "=", self.id)],
            "context": {"default_church_id": self.id},
            "target": "current",
        }

    def get_partner_context_data(self, context_name):
        """Summary shown by one context of the partner form."""
        self.ensure_one()
        self.check_access("read")
        method = {
            "overview": self._context_overview,
            "sponsorship": self._context_sponsorship,
            "donations": self._context_donations,
            "followup": self._context_followup,
            "involvement": self._context_involvement,
        }.get(context_name)
        if not method:
            return {}
        try:
            return method()
        except AccessError:
            return {"no_access": True}

    def _context_overview(self):
        """One short summary per context. Each part is read on its own so that
        a context the user may not read doesn't hide the others."""
        overview = {}
        for name, method in (
            ("sponsorship", self._context_sponsorship),
            ("donations", self._context_donations),
            ("followup", self._context_followup),
            ("involvement", self._context_involvement),
        ):
            try:
                overview[name] = method()
            except AccessError:
                overview[name] = {"no_access": True}
        return overview

    # Sponsorship
    def _context_sponsorship(self):
        contracts = (
            self.env["recurring.contract"]
            .search(
                [
                    "|",
                    ("partner_id", "=", self.id),
                    ("correspondent_id", "=", self.id),
                    ("state", "in", ACTIVE_SPONSORSHIP_STATES),
                    ("type", "in", SPONSORSHIP_TYPES),
                    ("child_id", "!=", False),
                ],
                order="start_date desc, id desc",
            )
            .sudo()
        )
        type_labels = dict(
            self.env["recurring.contract"]
            ._fields["type"]
            ._description_selection(self.env)
        )
        today = fields.Date.context_today(self)
        children = []
        for contract in contracts:
            child = contract.child_id
            if contract.partner_id == self and contract.correspondent_id == self:
                role = _("Payer and correspondent")
            elif contract.partner_id == self:
                role = _("Payer, %s writes", contract.correspondent_id.name)
            else:
                role = _("Correspondent, %s pays", contract.partner_id.name)
            children.append(
                {
                    "contract_id": contract.id,
                    "name": child.preferred_name or child.firstname or child.name,
                    "code": child.local_id,
                    "country": child.project_id.country_id.name or "",
                    "type": type_labels.get(contract.type, ""),
                    "since": format_date(self.env, contract.start_date)
                    if contract.start_date
                    else "",
                    "role": role,
                    "birthday": self._next_birthday(child.birthdate, today),
                }
            )
        letter_obj = self.env["correspondence"]
        received = [("partner_id", "=", self.id), ("direction", "=", B2S)]
        sent = [("partner_id", "=", self.id), ("direction", "!=", B2S)]
        last_year = [
            ("create_date", ">=", fields.Datetime.now() - relativedelta(years=1))
        ]
        return {
            "children": children,
            "letters_received_year": letter_obj.search_count(received + last_year),
            "letters_sent_year": letter_obj.search_count(sent + last_year),
            "last_received": self._letter_summary(
                letter_obj.search(received, order="create_date desc", limit=1)
            ),
            "last_sent": self._letter_summary(
                letter_obj.search(sent, order="create_date desc", limit=1)
            ),
        }

    def _next_birthday(self, birthdate, today):
        if not birthdate:
            return ""
        try:
            birthday = birthdate.replace(year=today.year)
        except ValueError:  # 29 February
            birthday = birthdate.replace(year=today.year, day=28)
        if birthday < today:
            birthday = birthday.replace(year=today.year + 1)
        return format_date(self.env, birthday)

    def _letter_summary(self, letter):
        if not letter:
            return False
        return {
            "id": letter.id,
            "date": format_date(self.env, letter.create_date),
            "child": letter.child_id.preferred_name or letter.child_id.name or "",
        }

    # Donations
    def _donation_domain(self):
        """Same lines as the Donations button of sponsorship_compassion."""
        return [
            ("partner_id", "=", self.id),
            ("account_id.account_type", "=", "income"),
            ("parent_state", "=", "posted"),
        ]

    def _context_donations(self):
        line_obj = self.env["account.move.line"]
        currency = self.env.company.currency_id
        first_year = fields.Date.context_today(self).year - DONATION_YEARS + 1
        groups = line_obj._read_group(
            self._donation_domain() + [("date", ">=", f"{first_year}-01-01")],
            groupby=["date:year"],
            aggregates=["balance:sum"],
        )
        totals = {year.year: -balance for year, balance in groups}
        years = [
            {
                "year": year,
                "amount": totals.get(year, 0.0),
                "label": format_amount(self.env, totals.get(year, 0.0), currency),
            }
            for year in range(first_year, first_year + DONATION_YEARS)
        ]
        # Sorted by day, not by date: sorted by date with a limit, PostgreSQL
        # walks the date index of all the accounting lines, which takes
        # seconds when the partner has many lines but few or no income lines.
        last_lines = line_obj._read_group(
            self._donation_domain(),
            groupby=["date:day", "id"],
            order="date:day desc, id desc",
            limit=LIST_LIMIT,
        )
        lines = line_obj.union(*(line for _day, line in last_lines))
        open_invoices = self.env["account.move"].search(
            [
                ("partner_id", "=", self.id),
                ("move_type", "=", "out_invoice"),
                ("state", "=", "posted"),
                ("payment_state", "in", ("not_paid", "partial")),
            ]
        )
        return {
            "years": years,
            "last_donations": [
                {
                    "id": line.move_id.id,
                    "date": format_date(self.env, line.date),
                    "label": line.product_id.display_name or line.name or "",
                    "amount": format_amount(self.env, -line.balance, currency),
                }
                for line in lines
            ],
            "open_invoices": len(open_invoices),
            "open_amount": format_amount(
                self.env, sum(open_invoices.mapped("amount_residual")), currency
            ),
        }

    # Preferences and follow-up
    def _context_followup(self):
        if "crm.claim" not in self.env:
            return {"requests": []}
        requests = self.env["crm.claim"].search(
            [("partner_id", "=", self.id), ("date_closed", "=", False)],
            order="date desc, id desc",
        )
        return {
            "requests": [
                {
                    "id": request.id,
                    "name": request.name or "",
                    "date": format_date(self.env, request.date) if request.date else "",
                    "stage": request.stage_id.name or "",
                    "user": request.user_id.name or "",
                }
                for request in requests
            ]
        }

    # Involvement and network
    def _context_involvement(self):
        advocate = self.advocate_details_id
        relations = self.relation_all_ids
        registrations = (
            self.env["event.registration"].search(
                [("partner_id", "=", self.id)], order="id desc", limit=LIST_LIMIT
            )
            if "event.registration" in self.env
            else []
        )
        influence_labels = dict(
            self.env["res.partner.relation.all"]
            ._fields["influence"]
            ._description_selection(self.env)
        )
        return {
            "advocate": {
                "id": advocate.id,
                "state": dict(
                    advocate._fields["state"]._description_selection(self.env)
                ).get(advocate.state, ""),
                "engagements": ", ".join(advocate.engagement_ids.mapped("name")),
            }
            if advocate
            else False,
            "church": self.church_id.display_name or "",
            "church_members": self.church_member_count if self.is_church else 0,
            "relations": [
                {
                    "id": relation.id,
                    "type": relation.type_selection_id.display_name or "",
                    "other": relation.other_partner_id.display_name or "",
                    "influence": relation.influence or "",
                    "influence_label": influence_labels.get(relation.influence, ""),
                }
                for relation in relations
            ],
            "events": [
                {
                    "id": registration.id,
                    "name": registration.event_id.name or "",
                    "date": format_date(self.env, registration.event_begin_date)
                    if registration.event_begin_date
                    else "",
                }
                for registration in registrations
            ],
        }

    ##########################################################################
    #                          EXCHANGE HISTORY                            #
    ##########################################################################
    # The panel that replaces the chatter in the partner form by context
    # (roadmap D8.3): the interaction resume of the partner, with the notes and
    # messages posted on the partner, by pages of two years. The resume is a
    # cache: the form shows what it holds and refreshes it in the background.

    def get_exchange_history(self, page=0):
        """One page of the exchange history, the most recent first.

        The first page reads the cache of the interaction resume as it is, to
        open the form fast; "stale" tells the panel to call
        refresh_exchange_history next. An older page is fetched first if the
        cache doesn't hold it yet.
        """
        self.ensure_one()
        self.check_access("read")
        page = max(int(page or 0), 0)
        if page and (
            not self.last_interaction_fetch_date
            or page > self.last_interaction_fetch_page
        ):
            self._fetch_history_page(page)
        since, until = self._history_window(page)
        result = {
            "page": page,
            "lines": self._history_lines(page, since, until),
            "has_older": since > self.create_date,
        }
        if not page:
            last_fetch = self.last_interaction_fetch_date
            result.update(
                {
                    "filters": self._history_filters(),
                    "stale": not last_fetch
                    or last_fetch
                    < fields.Datetime.now()
                    - relativedelta(minutes=HISTORY_REFRESH_MINUTES),
                    "activities": self._history_activities(),
                    "attachment_count": self.message_attachment_count,
                }
            )
        return result

    def refresh_exchange_history(self):
        """Refresh the cache of the last two years, then return the first page.

        Called in the background when the form opens on a stale cache, and
        after a message, a note or an activity was written from the panel.
        """
        self.ensure_one()
        self.check_access("read")
        self._fetch_history_page(0)
        return self.get_exchange_history(0)

    def _fetch_history_page(self, page):
        """Fetch one page of the interaction resume into its cache.

        The resume is a technical cache that any user reading the partner may
        fill, whatever their rights on its sources: interaction_resume already
        reads the sources as superuser. fetch_interactions sets the last page
        loaded to the page fetched: keep the older pages already loaded, so
        that refresh_interactions still refreshes them.
        """
        partner = self.sudo()
        loaded = (
            partner.last_interaction_fetch_page
            if partner.last_interaction_fetch_date
            else 0
        )
        partner.fetch_interactions(page=page)
        if loaded > page:
            partner.last_interaction_fetch_page = loaded

    def _history_window(self, page):
        """Dates covered by a page, as in fetch_interactions."""
        until = fields.Datetime.now() - relativedelta(
            years=page * HISTORY_YEARS_PER_PAGE
        )
        return until - relativedelta(years=HISTORY_YEARS_PER_PAGE), until

    @api.model
    def _history_filters(self):
        return [
            {"key": "all", "label": _("All")},
            {"key": "sponsorship", "label": _("Sponsorship")},
            {"key": "donations", "label": _("Donations")},
            {"key": "followup", "label": _("Pref. & follow-up")},
            {"key": "involvement", "label": _("Involvement")},
        ]

    def _history_lines(self, page, since, until):
        if page:
            date_domain = [("date", ">=", since), ("date", "<", until)]
        else:
            # The first page also holds what is dated in the future or not
            # dated at all, so that nothing is lost.
            date_domain = ["|", ("date", ">=", since), ("date", "=", False)]
        resumes = self.env["interaction.resume"].search(
            [("partner_id", "=", self.id), *date_domain]
        )
        lines = self._history_resume_lines(resumes)
        lines += self._history_message_lines(date_domain)
        return sorted(lines, key=lambda line: line["date"], reverse=True)

    def _history_resume_contexts(self, resumes):
        """Context of each entry of the resume: {resume id: context}."""
        jobs = resumes.filtered(lambda r: r.res_model == "partner.communication.job")
        job_context = {}
        if jobs:
            donation_rules = self.env["partner.communication.config"]
            for xmlid in HISTORY_DONATION_COMMUNICATIONS:
                rule = self.env.ref(xmlid, raise_if_not_found=False)
                if rule:
                    donation_rules |= rule
            for job in (
                self.env["partner.communication.job"]
                .sudo()
                .browse(jobs.mapped("res_id"))
                .exists()
            ):
                job_context[job.id] = self._history_communication_context(
                    job.config_id, donation_rules
                )
        return {
            resume.id: job_context.get(resume.res_id, HISTORY_DEFAULT_CONTEXT)
            if resume.res_model == "partner.communication.job"
            else HISTORY_CONTEXT_OF_SOURCE.get(
                resume.res_model, HISTORY_DEFAULT_CONTEXT
            )
            for resume in resumes
        }

    @api.model
    def _history_communication_context(self, config, donation_rules=None):
        """Context of a communication, from its rule."""
        if donation_rules and config in donation_rules:
            return "donations"
        return HISTORY_CONTEXT_OF_COMMUNICATION_MODEL.get(
            config.model_id.model, HISTORY_DEFAULT_CONTEXT
        )

    def _history_resume_lines(self, resumes):
        resume_obj = self.env["interaction.resume"]
        type_labels = dict(
            resume_obj._fields["communication_type"]._description_selection(self.env)
        )
        direction_labels = dict(
            resume_obj._fields["direction"]._description_selection(self.env)
        )
        status_labels = dict(
            resume_obj._fields["tracking_status"]._description_selection(self.env)
        )
        contexts = self._history_resume_contexts(resumes)
        lines = []
        for resume in resumes:
            mass = resume.communication_type == "Mass"
            type_label = type_labels.get(resume.communication_type, "")
            direction = direction_labels.get(resume.direction, "")
            subject = resume.subject or ""
            if resume.res_model == "sms.sms" and resume.body:
                subject = resume.body
            status = resume.tracking_status
            if status in HISTORY_PROBLEM_STATES:
                status_level = "danger"
            elif status in HISTORY_GOOD_STATES:
                status_level = "success"
            else:
                status = status_level = False
            lines.append(
                {
                    "key": f"resume-{resume.id}",
                    "resume_id": resume.id,
                    "date": fields.Datetime.to_string(resume.date) or "",
                    "subject": self._history_shorten(subject) or type_label,
                    "type": resume.communication_type or "Other",
                    "kind": "mass"
                    if mass
                    else ("in" if resume.direction == "in" else "out"),
                    "direction": direction,
                    "info": self._history_info(
                        type_label,
                        "" if mass else direction,
                        resume.date,
                        resume.user_id.name,
                    ),
                    "status": status_labels.get(status, "") if status else "",
                    "status_level": status_level or "",
                    "other_type": resume.other_type or "",
                    "has_attachment": resume.has_attachment,
                    "contexts": [contexts[resume.id]],
                    "body": "",
                }
            )
        return lines

    def _history_message_lines(self, date_domain):
        """Notes, messages and activities done on the partner (and on its
        e-mail aliases).

        They are not in the interaction resume, but they are what the buttons
        of the panel write. They show in every context.
        """
        note = self.env.ref("mail.mt_note")
        comment = self.env.ref("mail.mt_comment")
        activity_done = self.env.ref("mail.mt_activities")
        partners = self | self._get_email_aliases()
        messages = self.env["mail.message"].search(
            [
                ("model", "=", self._name),
                ("res_id", "in", partners.ids),
                "|",
                "&",
                ("message_type", "in", ("comment", "email", "email_outgoing")),
                ("subtype_id", "in", (note | comment).ids),
                "&",
                ("message_type", "=", "notification"),
                ("subtype_id", "=", activity_done.id),
                *date_domain,
            ]
        )
        lines = []
        for message in messages:
            if message.subtype_id == comment:
                incoming = message.author_id in partners
                kind = "in" if incoming else "out"
                message_type = "Message"
                type_label = _("Message")
                direction = _("Incoming") if incoming else _("Outgoing")
            else:
                incoming = False
                kind = "note"
                if message.subtype_id == note:
                    message_type, type_label = "Note", _("Note")
                else:
                    message_type, type_label = "Activity", _("Activity done")
                direction = ""
            body = html2plaintext(message.body or "").strip()
            lines.append(
                {
                    "key": f"message-{message.id}",
                    "message_id": message.id,
                    "date": fields.Datetime.to_string(message.date) or "",
                    "subject": message.subject
                    or self._history_shorten(body.split("\n", 1)[0])
                    or type_label,
                    "type": message_type,
                    "kind": kind,
                    "direction": direction,
                    "info": self._history_info(
                        type_label,
                        direction,
                        message.date,
                        "" if incoming else message.author_id.name,
                    ),
                    "status": "",
                    "status_level": "",
                    "other_type": "",
                    "has_attachment": bool(message.attachment_ids),
                    "contexts": ["all"],
                    "body": body,
                }
            )
        return lines

    def _history_info(self, type_label, direction, date, author):
        """Second line of an entry: type, direction, date and author."""
        parts = [type_label, direction, format_date(self.env, date), author]
        return " · ".join(part for part in parts if part)

    @api.model
    def _history_shorten(self, text):
        text = " ".join((text or "").split())
        return shorten(text, HISTORY_SUBJECT_LENGTH, placeholder="…") if text else ""

    def _history_activities(self):
        """Planned activities, shown above the history."""
        return [
            {
                "id": activity.id,
                "name": activity.summary or activity.activity_type_id.name or "",
                "icon": activity.icon or "fa-tasks",
                "deadline": format_date(self.env, activity.date_deadline),
                "state": activity.state,
                "user": activity.user_id.name or "",
            }
            for activity in self.activity_ids
        ]
