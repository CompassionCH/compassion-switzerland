#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import re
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

# Overview context of the partner form (roadmap D8.5, T3788): a "To deal
# with" box, the key figures, then one card per context.
OVERVIEW_SPONSORSHIP_TYPES = ("S", "SC", "SWP")
OVERVIEW_SURVIVAL_TYPE = "CSP"
OVERVIEW_COMMUNITIES_TYPE = "M2M"
# Sponsorships in the SUB procedure (the child left, a new one is proposed)
OVERVIEW_SUB_STATES = ("sub_waiting", "sub")
# Letters waiting for a translation in our translation platform; the other
# translation states are outside of Odoo
OVERVIEW_TRANSLATION_STATE = "Global Partner translation queue"
# Views of the translation platform (sbc_translation, not a dependency)
OVERVIEW_TRANSLATION_VIEWS = {
    "list": "sbc_translation.view_correspondence_translation_tree",
    "form": "sbc_translation.correspondence_simple_translation_form",
}
# Overdue invoices: due for more than this
OVERVIEW_OVERDUE_MONTHS = 1
# Stages of the requests that are closed: date_closed is never set
OVERVIEW_CLOSED_REQUEST_STAGES = (
    "crm_claim.stage_claim2",  # Resolved
    "crm_claim.stage_claim3",  # Rejected
)
OVERVIEW_BIRTHDAY_DAYS = 30
# Form of the SUB procedure (sponsorship_sub_management)
OVERVIEW_SUB_VIEW = "sponsorship_sub_management.view_follow_contract_form_compassion"
# Disaster alerts older than this are no longer news
OVERVIEW_DISASTER_MONTHS = 3
# Above this number, the entries of the same kind are grouped in one
OVERVIEW_SAME_ENTRIES = 3
# Children shown as tiles in the sponsorship card
OVERVIEW_CHILD_TILES = 5
OVERVIEW_LETTER_MONTHS = 6
OVERVIEW_LETTER_DOTS = 6
# Order of the entries of "To deal with": the most urgent first
OVERVIEW_LEVELS = ("danger", "warning", "info", "upcoming")
# Kinds of donations of the donations card, by product category
OVERVIEW_GIVING_KINDS = (
    ("gifts", "sponsorship_compassion.product_category_gift"),
    ("sponsorships", "sponsorship_compassion.product_category_sponsorship"),
    ("funds", "sponsorship_compassion.product_category_fund"),
)

# Involvement and network context of the partner form (roadmap D8.2 item 4,
# D8.5, T3797): key figures, role cards, one list of activities, then the
# relationship (opportunities) and the network.
#
# Records read from each source of the activity list
INVOLVEMENT_ACTIVITY_LIMIT = 30
# People and origins shown before "more"
INVOLVEMENT_PEOPLE_SHOWN = 6
INVOLVEMENT_ORIGINS_SHOWN = 4
# A criminal record is valid this long from its date
CRIMINAL_RECORD_MONTHS = 36
# A trip or an event as staff within this many months asks for the child
# protection documents, as does being an advocate or a translator
CHILD_PROTECTION_MONTHS = 36
# Advocates in these states count as engaged
ENGAGED_ADVOCATE_STATES = ("new", "active", "on_break")
# Scheduled calls (crm.phonecall) shown with the planned activities of the
# history panel: the open calls dated in the last months or in the future.
# Older open calls were never closed and mean nothing any more.
HISTORY_CALL_MONTHS = 12
# Kinds of the activity list, in the order of its filters
INVOLVEMENT_ACTIVITY_KINDS = ("event", "trip", "crowdfunding", "training")

SPONSORSHIP_LINES = 5
SPONSORSHIP_PAST_MONTHS = 12
SPONSORSHIP_COMING_MONTHS = 3
SPONSORSHIP_SILENCE_MONTHS = 9
SPONSORSHIP_LETTER_LINES = 50
SPONSORSHIP_GIFT_LINES = 50
SPONSORSHIP_YEARLY_GIFTS = 5
SPONSORSHIP_UNPAID_TYPES = ("SC", "SWP")
LETTER_PUBLISHED_STATE = "Published to Global Partner"
LETTER_DELIVERED_STATE = "Printed and sent to ICP"
LETTER_TRANSLATION_STATES = (
    OVERVIEW_TRANSLATION_STATE,
    "Global Partner translation process",
)
LETTER_OFFICE_STATES = (
    "Draft",
    "Received in the system",
    "Quality check queue",
    "Quality check process",
    "Translation and quality check complete",
)
LETTER_REFUSED_STATES = (
    "Exception",
    "Quality check unsuccessful",
    "Translation check unsuccessful",
)
LETTER_OPEN_KINDS = ("way", "hold", "blocked")
LETTER_COMPASSION_SOURCE = "compassion"
COMMUNITIES_PRODUCT_CODE = re.compile(r"^m2m_([A-Z]{2}\d+)_")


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
    # Hierarchy of the companies (partner_company_group): mother company and
    # subsidiaries, denomination, regional groups and churches
    company_group_id = fields.Many2one(tracking=True)
    company_group_member_count = fields.Integer(
        "Member companies", compute="_compute_company_group_member_count"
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

    @api.constrains("company_group_id")
    def _check_company_group(self):
        if self._has_cycle("company_group_id"):
            raise ValidationError(
                _("A company can't be part of itself or of one of its members.")
            )

    def _compute_company_group_member_count(self):
        counts = dict(
            self.env["res.partner"]._read_group(
                [("company_group_id", "in", self.ids), ("is_company", "=", True)],
                ["company_group_id"],
                ["__count"],
            )
        )
        for partner in self:
            partner.company_group_member_count = counts.get(partner, 0)

    @api.model
    def _contact_list_context(self, **defaults):
        """Context of a list of contacts opened from the partner form: the
        "Main contacts" filter of partner_compassion is on, so that the
        e-mail aliases stay hidden until the user removes it."""
        return {"search_default_main_contacts": 1, **defaults}

    def action_open_company_group_members(self):
        """The companies directly part of this one."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Member companies of %s", self.name),
            "res_model": "res.partner",
            "view_mode": "list,form",
            "domain": [("company_group_id", "=", self.id), ("is_company", "=", True)],
            "context": self._contact_list_context(
                default_company_group_id=self.id, default_is_company=True
            ),
        }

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

    @api.depends("partner_kind")
    def _compute_is_church(self):
        # is_church follows the kind, so that its usages don't change. The
        # member count has its own compute in sponsorship_compassion.
        for partner in self:
            partner.is_church = partner.partner_kind == "church"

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

    def _dedup_merge(self, duplicate_ids):
        """Job of the cleanup of the duplicates (roadmap D6.7): merge the
        duplicates in this partner, one at a time, then set its kind again.
        Another e-mail of a duplicate stays as an e-mail alias of this partner,
        as the merge wizard of partner_compassion does."""
        self.ensure_one()
        for duplicate in self.browse(duplicate_ids).exists():
            if (
                self.email_normalized
                and duplicate.email_normalized
                and duplicate.email_normalized != self.email_normalized
                and duplicate.email_normalized
                not in self.child_ids.mapped("email_normalized")
            ):
                self.with_context(tracking_disable=True).copy(
                    {
                        "name": self.name,
                        "firstname": self.firstname,
                        "lastname": self.lastname,
                        "parent_id": self.id,
                        "email": duplicate.email,
                        "type": "email_alias",
                    }
                )
            self._merge_duplicates(duplicate.ids)
        # Imported here: the install hook imports this module
        from ..hooks import _set_partner_kinds

        _set_partner_kinds(self.env, partner_ids=self.ids)
        return True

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
            "context": self._contact_list_context(default_parent_id=self.id),
            "target": "current",
        }

    def action_view_church_members(self):
        """Members of the church: the contacts whose church it is, as
        church_member_count counts them (not the other addresses)."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Church members"),
            "res_model": "res.partner",
            "view_mode": "list,form",
            "domain": [("church_id", "=", self.id), ("type", "=", "contact")],
            "context": self._contact_list_context(default_church_id=self.id),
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

    # Sponsorship
    def _context_sponsorship(self):
        """Data of the sponsorship context (roadmap D8.9): the sponsored
        children, their letters and gifts, and the children sponsored before.
        Each part is read on its own, so that a part the user may not read
        doesn't hide the others."""
        sponsorships = self._overview_sponsorships()
        ended = self._sponsorship_ended(sponsorships)
        data = {
            "can_create": self.env["recurring.contract"].has_access("create"),
            "sub_view_id": self.env.ref(OVERVIEW_SUB_VIEW).id,
        }
        for name, method in (
            ("children", self._sponsorship_children),
            ("leaving", self._sponsorship_leaving),
            ("letters", self._sponsorship_letters),
            ("gifts", self._sponsorship_gifts),
            ("programmes", self._sponsorship_programmes),
            ("former", self._sponsorship_former),
            ("group", self._sponsorship_group),
        ):
            try:
                data[name] = method(sponsorships, ended)
            except AccessError:
                data[name] = {"no_access": True}
        data["figures"] = self._sponsorship_figures(sponsorships, ended, data)
        return data

    def _sponsorship_partners(self):
        """Partners whose sponsorships the form shows: the partner and, for a
        supporter group, its members. A member only shows its own."""
        self.ensure_one()
        if self.partner_kind != "supporter_group":
            return self
        return self | self.child_ids.filtered(
            lambda child: child._is_supporter_group_member()
        )

    def _sponsorship_partner_domain(self):
        """Sponsorships the partners pay or write for."""
        partners = self._sponsorship_partners()
        return [
            "|",
            ("partner_id", "in", partners.ids),
            ("correspondent_id", "in", partners.ids),
        ]

    def _sponsorship_domain(self):
        """Running sponsorships: of a child, for survival or of Compassion
        Communities."""
        return self._sponsorship_partner_domain() + [
            ("state", "in", ACTIVE_SPONSORSHIP_STATES),
            (
                "type",
                "in",
                (
                    *OVERVIEW_SPONSORSHIP_TYPES,
                    OVERVIEW_SURVIVAL_TYPE,
                    OVERVIEW_COMMUNITIES_TYPE,
                ),
            ),
        ]

    def _sponsorship_ended_domain(self):
        """Ended sponsorships of a child, without those ended as a mistake of
        our staff: no child was sponsored."""
        return self._sponsorship_partner_domain() + [
            ("state", "=", "terminated"),
            ("type", "in", OVERVIEW_SPONSORSHIP_TYPES),
            ("child_id", "!=", False),
            (
                "end_reason_id",
                "!=",
                self.env.ref("sponsorship_compassion.end_reason_mistake").id,
            ),
        ]

    def _sponsorship_letter_domain(self):
        return [("partner_id", "in", self._sponsorship_partners().ids)]

    def _sponsorship_gift_domain(self):
        """Gifts to the children the partners sponsor or sponsored. The
        partner of a gift is the correspondent: the gifts of a sponsorship
        the partner only pays are found by the sponsorship."""
        sponsorships = (
            self.env["recurring.contract"]
            .sudo()
            .search(self._sponsorship_partner_domain())
        )
        return [
            "|",
            ("partner_id", "in", self._sponsorship_partners().ids),
            ("sponsorship_id", "in", sponsorships.ids),
        ]

    def _sponsorship_year_ago(self):
        return fields.Date.context_today(self) - relativedelta(
            months=SPONSORSHIP_PAST_MONTHS
        )

    def _sponsorship_ended(self, sponsorships):
        """Ended sponsorships, read as superuser as the running ones are. A
        child sponsored again by the partner is not a former child."""
        children = self._overview_child_sponsorships(sponsorships).child_id
        return (
            self.env["recurring.contract"]
            .sudo()
            .search(self._sponsorship_ended_domain(), order="end_date desc, id desc")
            .filtered(lambda contract: contract.child_id not in children)
        )

    def _sponsorship_month(self, date):
        return format_date(self.env, date, date_format="MMMM yyyy") if date else ""

    def _sponsorship_child_card(self, contract):
        """Who the child is, for a running or an ended sponsorship."""
        child = contract.child_id
        country = child.project_id.country_id
        name = self._overview_child_name(child)
        return {
            "contract_id": contract.id,
            "child_id": child.id,
            "name": name,
            "initial": (name or "?")[0].upper(),
            "country": country.name or "",
            "flag": country.image_url or "",
        }

    def _sponsorship_figures(self, sponsorships, ended, data):
        """Key figures of a partner who sponsors now. The letters and the
        gifts are left out for a user who may not read them."""
        if not sponsorships:
            return []
        children = self._overview_child_sponsorships(sponsorships)
        survival = self._sponsorships_of_type(sponsorships, OVERVIEW_SURVIVAL_TYPE)
        communities = self._sponsorships_of_type(
            sponsorships, OVERVIEW_COMMUNITIES_TYPE
        )
        waiting = sponsorships.filtered(lambda contract: contract.state == "waiting")
        details = []
        if survival:
            details.append(_("+ %s survival", len(survival)))
        if communities:
            details.append(_("+ %s Compassion Communities", len(communities)))
        if waiting:
            details.append(_("%s waiting for the first payment", len(waiting)))
        figures = [
            self._involvement_figure(
                "sponsorships",
                _("Sponsorships"),
                len(children),
                " · ".join(details),
                "action_view_sponsorships",
            )
        ]
        letters = data["letters"]
        if not letters.get("no_access"):
            figures.append(
                self._involvement_figure(
                    "letters",
                    _("Sponsor letters, 12 months"),
                    letters["received"] + letters["written"],
                    _(
                        "%(received)s received · %(written)s written",
                        received=letters["received"],
                        written=letters["written"],
                    ),
                    "action_view_sponsor_letters",
                )
            )
        gifts = data["gifts"]
        if not gifts.get("no_access"):
            figures.append(
                self._involvement_figure(
                    "gifts",
                    _("Gifts to children, 12 months"),
                    gifts["recent"],
                    gifts["recent_amount"],
                    "action_view_sponsor_gifts",
                )
            )
        every = children | ended
        starts = [contract.start_date for contract in every if contract.start_date]
        if starts:
            figures.append(
                self._involvement_figure(
                    "since",
                    _("Sponsor since"),
                    min(starts).year,
                    _("%s child(ren) since then", len(every.child_id)),
                    False,
                )
            )
        return figures

    def _sponsorship_children(self, sponsorships, ended):
        """The sponsored children: those with an alert first, then the most
        recent sponsorships."""
        contracts = self._overview_child_sponsorships(sponsorships)
        silences = self._sponsorship_silences(contracts)
        overdue = self._sponsorship_overdue(contracts)
        alerts = {
            contract: self._sponsorship_alerts(
                contract, silences.get(contract), overdue.get(contract)
            )
            for contract in contracts
        }
        shown = self._sponsorship_shown(contracts, alerts)
        payments = self._sponsorship_payments(shown, overdue)
        return {
            "lines": [
                self._sponsorship_child_line(
                    contract, alerts[contract], payments.get(contract, False)
                )
                for contract in shown
            ],
            "more": len(contracts) - len(shown),
        }

    def _sponsorship_shown(self, contracts, alerts):
        """The sponsorships shown as lines: those with an alert first, then
        the most recent ones."""

        def order(contract):
            urgent = [
                rank
                for rank, level in enumerate(("danger", "warning"))
                if any(alert["level"] == level for alert in alerts[contract])
            ]
            start = contract.start_date or contract.create_date
            return min(urgent, default=2), -start.timestamp(), -contract.id

        return contracts.sorted(order)[:SPONSORSHIP_LINES]

    def _overdue_invoice_domain(self, prefix=""):
        """Invoices due for more than a month: a sponsor is late. The prefix
        is the path to the invoice from another model."""
        limit = fields.Date.context_today(self) - relativedelta(
            months=OVERVIEW_OVERDUE_MONTHS
        )
        return [
            (f"{prefix}move_type", "=", "out_invoice"),
            (f"{prefix}state", "=", "posted"),
            (f"{prefix}payment_state", "in", ("not_paid", "partial")),
            (f"{prefix}invoice_date_due", "<", limit),
        ]

    def _sponsorship_overdue(self, contracts):
        """What is late for each sponsorship, gifts left out: {contract:
        {months, amount, since, action}}. Unknown to a user who may not read
        the invoices."""
        line_obj = self.env["account.move.line"]
        if not contracts or not line_obj.has_access("read"):
            return {}
        lines = line_obj.search(
            [
                ("contract_id", "in", contracts.ids),
                ("move_id.invoice_category", "!=", "gift"),
            ]
            + self._overdue_invoice_domain("move_id.")
        )
        overdue = {}
        for contract, late in lines.grouped("contract_id").items():
            invoices = late.move_id.sorted("invoice_date_due")
            months = {
                (m.invoice_date_due.year, m.invoice_date_due.month) for m in invoices
            }
            amount = sum(
                line.price_total
                * line.move_id.amount_residual
                / (line.move_id.amount_total or 1)
                for line in late
            )
            overdue[contract] = {
                "months": len(months),
                "amount": format_amount(self.env, amount, invoices[0].currency_id),
                "since": self._sponsorship_month(invoices[0].invoice_date_due),
                "action": self._overview_open(
                    "account.move", invoices.ids, _("Overdue invoices")
                ),
            }
        return overdue

    def _sponsorship_payments(self, contracts, overdue):
        """The last month paid for each sponsorship, gifts left out, with what
        is late: {contract: {until, late}}. A sponsorship that may be free of
        charge (correspondence, Write&Pray) has none without a paid invoice.
        The payment state is read on the invoice: with the one of the lines,
        PostgreSQL may scan the index of all the paid lines."""
        line_obj = self.env["account.move.line"]
        if not contracts or not line_obj.has_access("read"):
            return {}
        paid = {
            contract.id: until
            for contract, until in line_obj._read_group(
                [
                    ("contract_id", "in", contracts.ids),
                    ("move_id.move_type", "=", "out_invoice"),
                    ("move_id.state", "=", "posted"),
                    ("move_id.payment_state", "=", "paid"),
                    ("move_id.invoice_category", "!=", "gift"),
                ],
                groupby=["contract_id"],
                aggregates=["due_date:max"],
            )
        }
        return {
            contract: {
                "until": self._sponsorship_month(paid.get(contract.id)),
                "late": overdue.get(contract, False),
            }
            for contract in contracts
            if paid.get(contract.id)
            or contract in overdue
            or contract.type not in SPONSORSHIP_UNPAID_TYPES
        }

    def _sponsorship_silences(self, contracts):
        """Months without a letter from the child, for the active
        sponsorships where they are too many: {contract: months}. They count
        from the last letter that reached the sponsor, or from the start of
        the sponsorship when none did. Unknown to a user who may not read the
        letters."""
        active = contracts.filtered(
            lambda contract: contract.state == "active" and contract.start_date
        )
        if not active or not self.env["correspondence"].has_access("read"):
            return {}
        last_letters = dict(
            self.env["correspondence"]._read_group(
                [
                    ("sponsorship_id", "in", active.ids),
                    ("direction", "=", B2S),
                    ("state", "=", LETTER_PUBLISHED_STATE),
                ],
                groupby=["sponsorship_id"],
                aggregates=["status_date:max"],
            )
        )
        now = fields.Datetime.now()
        silences = {}
        for contract in active:
            silence = relativedelta(
                now, last_letters.get(contract) or contract.start_date
            )
            months = 12 * silence.years + silence.months
            if months >= SPONSORSHIP_SILENCE_MONTHS:
                silences[contract] = months
        return silences

    def _sponsorship_sub(self, contract):
        """The sponsorship that holds the SUB procedure of a child: its own,
        or the ended one it replaces."""
        return (contract | contract.parent_id).filtered(
            lambda c: c.sds_state in OVERVIEW_SUB_STATES
        )[:1]

    def _sponsorship_payment_alerts(self, contract, overdue):
        """Late in payment, or waiting for the first payment."""
        alerts = []
        if overdue:
            alerts.append(
                {
                    "key": "late",
                    "level": "danger",
                    "icon": "fa-money",
                    "label": _("Late in payment: %s month(s)", overdue["months"]),
                    "detail": "",
                }
            )
        waiting = {
            "waiting": _("Waiting for the first payment"),
            "mandate": _("Waiting for the mandate"),
        }.get(contract.state)
        if waiting:
            alerts.append(
                {
                    "key": "waiting",
                    "level": "warning",
                    "icon": "fa-hourglass-half",
                    "label": waiting,
                    "detail": "",
                }
            )
        return alerts

    def _sponsorship_alerts(self, contract, silence, overdue):
        """What to know about one sponsored child, the most urgent first."""
        child = contract.child_id
        alerts = []
        sub = self._sponsorship_sub(contract)
        if sub:
            alerts.append(
                {
                    "key": "sub",
                    "level": "danger",
                    "icon": "fa-exchange",
                    "label": _(
                        "SUB since %s", format_date(self.env, sub.sds_state_date)
                    )
                    if sub.sds_state_date
                    else _("SUB"),
                    "detail": _("replaces %s", self._overview_child_name(sub.child_id))
                    if sub != contract
                    else "",
                }
            )
        project = child.project_id
        if project.suspension:
            holds = [
                label
                for held, label in (
                    (project.hold_gifts, _("gifts on hold")),
                    (project.hold_s2b_letters, _("letters to the child on hold")),
                    (project.hold_b2s_letters, _("letters from the child on hold")),
                )
                if held
            ]
            since = project.last_lifecycle_id.date
            alerts.append(
                {
                    "key": "suspended",
                    "level": "danger",
                    "icon": "fa-pause",
                    "label": _(
                        "Project suspended since %s", format_date(self.env, since)
                    )
                    if since
                    else _("Project suspended"),
                    "detail": " · ".join(holds),
                }
            )
        alerts += self._sponsorship_payment_alerts(contract, overdue)
        if silence:
            alerts.append(
                {
                    "key": "silent",
                    "level": "warning",
                    "icon": "fa-envelope-o",
                    "label": _("No letter for %s months", silence),
                    "detail": "",
                }
            )
        today = fields.Date.context_today(self)
        leaves = child.completion_date
        if leaves and today <= leaves <= today + relativedelta(years=1):
            alerts.append(
                {
                    "key": "leaves",
                    "level": "info",
                    "icon": "fa-graduation-cap",
                    "label": _("Leaves in %s", self._sponsorship_month(leaves)),
                    "detail": "",
                }
            )
        return alerts

    def _sponsorship_people(self, contract):
        """Who pays or writes, when it isn't the partner of the form."""
        payer, writer = contract.partner_id, contract.correspondent_id
        if payer == writer:
            return [] if payer == self else [_("%s pays and writes", payer.name)]
        people = []
        if payer != self:
            people.append(_("%s pays", payer.name))
        if writer != self:
            people.append(_("%s writes", writer.name))
        return people

    def _sponsorship_child_line(self, contract, alerts, payment):
        child = contract.child_id.with_context(bin_size=True)
        today = fields.Date.context_today(self)
        project = child.project_id
        types = dict(contract._fields["type"]._description_selection(self.env))
        birthday = child.birthdate and self._overview_next_birthday(
            child.birthdate, today
        )
        return {
            **self._sponsorship_child_card(contract),
            "age": self._overview_age(child.birthdate, today),
            "portrait": bool(child.portrait),
            "code": child.local_id or "",
            "global_id": child.global_id or "",
            "payment": payment,
            "type": types.get(contract.type, ""),
            "usual": contract.type == "S",
            "since": self._sponsorship_month(contract.start_date),
            "alerts": alerts,
            "people": self._sponsorship_people(contract),
            "sub": self._sponsorship_sub(contract).id,
            "birthday": {
                "date": format_date(self.env, birthday),
                "age": relativedelta(birthday, child.birthdate).years,
                "days": (birthday - today).days,
                "soon": birthday
                <= today + relativedelta(months=SPONSORSHIP_COMING_MONTHS),
            }
            if birthday
            else False,
            "project": {
                "id": project.id,
                "code": project.fcp_id or project.name or "",
                "suspended": bool(project.suspension),
            }
            if project
            else False,
            "leaves": self._sponsorship_month(child.completion_date),
            "payer": {"id": contract.partner_id.id, "name": contract.partner_id.name},
            "correspondent": {
                "id": contract.correspondent_id.id,
                "name": contract.correspondent_id.name,
            },
            "language": contract.reading_language.name or "",
            "origin": contract.origin_id.name or "",
        }

    def _sponsorship_letter_day(self, letter):
        """The day a letter counts for: a letter from the child, when it
        reached the sponsor; any other letter, when it was recorded."""
        moment = letter.create_date
        if letter.state == LETTER_PUBLISHED_STATE and letter.status_date:
            moment = letter.status_date
        return fields.Datetime.context_timestamp(self, moment).date()

    def _sponsorship_leaving(self, sponsorships, ended):
        """Children who left, whose SUB procedure has no new sponsorship yet:
        with one, the procedure shows on the new child."""
        waiting = (
            self._overview_sub_sponsorships() - sponsorships - sponsorships.parent_id
        )
        states = dict(waiting._fields["sds_state"]._description_selection(self.env))
        return [
            {
                **self._sponsorship_child_card(contract),
                "state": states.get(contract.sds_state, ""),
                "since": format_date(self.env, contract.sds_state_date)
                if contract.sds_state_date
                else "",
                "follower": contract.sds_uid.name or "",
            }
            for contract in waiting
        ]

    def _sponsorship_letter_state(self, letter):
        """Where a letter is, in plain words: (kind, label). The kinds are
        done, way, hold, blocked, or other for the letters generated by
        Compassion that were refused: they are ours to follow, the sponsor
        didn't write them."""
        state = letter.state
        if state == LETTER_PUBLISHED_STATE:
            return "done", _("Sent to the sponsor")
        if state == LETTER_DELIVERED_STATE:
            return "done", _("Sent to the project")
        if state in LETTER_REFUSED_STATES:
            if letter.on_hold:
                return "hold", _("On hold")
            if letter.source == LETTER_COMPASSION_SOURCE:
                labels = dict(letter._fields["state"]._description_selection(self.env))
                return "other", labels.get(state, state)
            return "blocked", _("Blocked")
        if state in LETTER_TRANSLATION_STATES:
            return "way", _("In translation, by us")
        if letter.direction != B2S and state in LETTER_OFFICE_STATES:
            return "way", _("Received by us")
        return "way", _("At the National Office")

    def _sponsorship_letters(self, sponsorships, ended):
        """The most recent letters of the last 12 months and those still on
        their way, with the numbers of all the letters of these months, the
        total and the last one of all."""
        letter_obj = self.env["correspondence"]
        domain = self._sponsorship_letter_domain()
        recent = domain + [("create_date", ">=", self._sponsorship_year_ago())]
        order = "create_date desc, id desc"
        letters = letter_obj.search(recent, order=order, limit=SPONSORSHIP_LETTER_LINES)
        letters |= letter_obj.search(
            recent + self._sponsorship_open_domain(),
            order=order,
            limit=SPONSORSHIP_LETTER_LINES,
        )
        last = letter_obj.search(domain, order=order, limit=1)
        lines = sorted(
            (self._sponsorship_letter_line(letter) for letter in letters),
            key=lambda line: (line["day"], line["id"]),
            reverse=True,
        )
        children = {line["child_id"]: line["child"] for line in lines}
        return {
            "lines": lines,
            "children": [
                {"id": child_id, "name": name}
                for child_id, name in sorted(children.items(), key=lambda c: c[1])
            ],
            "received": letter_obj.search_count(recent + [("direction", "=", B2S)]),
            "written": letter_obj.search_count(recent + [("direction", "!=", B2S)]),
            "open": letter_obj.search_count(recent + self._sponsorship_open_domain()),
            "total": letter_obj.search_count(domain),
            "last": format_date(self.env, self._sponsorship_letter_day(last))
            if last
            else "",
        }

    def _sponsorship_open_domain(self):
        """Letters that didn't arrive yet, as _sponsorship_letter_state sees
        them."""
        return [
            ("state", "not in", (LETTER_PUBLISHED_STATE, LETTER_DELIVERED_STATE)),
            "|",
            "|",
            ("state", "not in", LETTER_REFUSED_STATES),
            ("on_hold", "=", True),
            ("source", "!=", LETTER_COMPASSION_SOURCE),
        ]

    def _sponsorship_letter_line(self, letter):
        received = letter.direction == B2S
        kind, label = self._sponsorship_letter_state(letter)
        child = letter.child_id
        day = self._sponsorship_letter_day(letter)
        if received:
            letter_type = letter.communication_type_ids[:1].name or ""
        else:
            sources = dict(letter._fields["source"]._description_selection(self.env))
            letter_type = sources.get(letter.source, "")
        reading = ""
        if received and kind == "done":
            if letter.email_read:
                reading = _("read on %s", format_date(self.env, letter.email_read))
            elif letter.communication_id.sudo().send_mode == "digital":
                reading = _("not opened")
        in_translation = letter.state in LETTER_TRANSLATION_STATES
        return {
            "id": letter.id,
            "day": day.isoformat(),
            "date": format_date(self.env, day),
            "received": received,
            "child_id": child.id,
            "child": self._overview_child_name(child),
            "type": letter_type,
            "kind": kind,
            "open": kind in LETTER_OPEN_KINDS,
            "state": label,
            "reading": reading,
            "read": bool(letter.email_read),
            "action": self._overview_open(
                "correspondence",
                letter.ids,
                letter.display_name,
                self._overview_translation_views() if in_translation else None,
            ),
        }

    def _sponsorship_gifts(self, sponsorships, ended):
        """The last gifts to the children, of any date, with their number and
        amount over the last 12 months, and the gifts invoiced each year."""
        gift_obj = self.env["sponsorship.gift"]
        currency = self.env.company.currency_id
        yearly = self._sponsorship_yearly_gifts(sponsorships)
        domain = self._sponsorship_gift_domain()
        recent = domain + [("gift_date", ">=", self._sponsorship_year_ago())]
        ((count, amount),) = gift_obj._read_group(
            recent, aggregates=["__count", "amount:sum"]
        )
        gifts = gift_obj.search(
            domain,
            order="gift_date desc nulls last, id desc",
            limit=SPONSORSHIP_GIFT_LINES,
        )
        children = {
            gift.child_id.id: self._overview_child_name(gift.child_id) for gift in gifts
        }
        return {
            "lines": [self._sponsorship_gift_line(gift) for gift in gifts],
            "children": [
                {"id": child_id, "name": name}
                for child_id, name in sorted(children.items(), key=lambda c: c[1])
            ],
            "recent": count,
            "recent_amount": format_amount(self.env, amount, currency) if count else "",
            "total": gift_obj.search_count(domain),
            "yearly": yearly[:SPONSORSHIP_YEARLY_GIFTS],
            "yearly_more": max(len(yearly) - SPONSORSHIP_YEARLY_GIFTS, 0),
        }

    def _sponsorship_gift_line(self, gift):
        states = {
            "suspended": ("hold", _("on hold")),
            "In Progress": ("way", _("on its way")),
            "Delivered": ("done", _("delivered")),
            "Undeliverable": ("blocked", _("not delivered")),
        }
        kind, label = states.get(gift.state, ("way", _("not sent yet")))
        reasons = dict(
            gift._fields["undeliverable_reason"]._description_selection(self.env)
        )
        return {
            "id": gift.id,
            "date": format_date(self.env, gift.gift_date) if gift.gift_date else "",
            "type": gift.gift_type_id.name or "",
            "child_id": gift.child_id.id,
            "child": self._overview_child_name(gift.child_id),
            "instructions": gift.instructions or "",
            "amount": format_amount(self.env, gift.amount, gift.currency_id),
            "kind": kind,
            "state": label,
            "reason": reasons.get(gift.undeliverable_reason, "")
            if kind == "blocked"
            else "",
        }

    def _sponsorship_yearly_gifts(self, sponsorships):
        """Gifts invoiced each year for the running sponsorships."""
        currency = self.env.company.currency_id
        yearly = []
        for contract in self._overview_child_sponsorships(sponsorships):
            name = self._overview_child_name(contract.child_id)
            for amount, label in (
                (contract.birthday_invoice, _("Birthday gift")),
                (contract.christmas_invoice, _("Christmas gift")),
            ):
                if amount:
                    yearly.append(
                        {
                            "contract_id": contract.id,
                            "child": name,
                            "type": label,
                            "amount": format_amount(self.env, amount, currency),
                        }
                    )
        return yearly

    @staticmethod
    def _sponsorships_of_type(sponsorships, contract_type):
        return sponsorships.filtered(lambda contract: contract.type == contract_type)

    def _sponsorship_programme(self, contract):
        """What a sponsorship without a child supports: the country of the
        survival programme, or the project of Compassion Communities (its code
        is in the reference of the product)."""
        products = contract.contract_line_ids.product_id
        country = products.survival_sponsorship_field_office_id.country_id[:1]
        project = self.env["compassion.project"].sudo()
        if contract.type == OVERVIEW_COMMUNITIES_TYPE:
            codes = [
                match[1]
                for match in map(
                    COMMUNITIES_PRODUCT_CODE.match,
                    products.filtered("default_code").mapped("default_code"),
                )
                if match
            ]
            project = project.search([("fcp_id", "in", codes)], limit=1)
            country = project.country_id
        return {
            "contract_id": contract.id,
            "communities": contract.type == OVERVIEW_COMMUNITIES_TYPE,
            "country": country.name or contract.csp_country or "",
            "flag": country.image_url or "",
            "project": {"id": project.id, "code": project.fcp_id} if project else False,
        }

    def _sponsorship_programmes(self, sponsorships, ended):
        """Sponsorships without a child: survival and Compassion
        Communities."""
        contracts = sponsorships - self._overview_child_sponsorships(sponsorships)
        overdue = self._sponsorship_overdue(contracts)
        alerts = {
            contract: self._sponsorship_payment_alerts(contract, overdue.get(contract))
            for contract in contracts
        }
        shown = self._sponsorship_shown(contracts, alerts)
        payments = self._sponsorship_payments(shown, overdue)
        return {
            "lines": [
                {
                    **self._sponsorship_programme(contract),
                    "since": self._sponsorship_month(contract.start_date),
                    "ends": self._sponsorship_month(contract.end_date),
                    "alerts": alerts[contract],
                    "payment": payments.get(contract, False),
                    "people": self._sponsorship_people(contract),
                }
                for contract in shown
            ],
            "more": len(contracts) - len(shown),
        }

    def _sponsorship_former(self, sponsorships, ended):
        """Children sponsored before, one line per series of replacements,
        the last ended first. A series goes back from the last sponsorship to
        the ones it replaced. Some sponsorships replace each other in a loop
        (or themselves): each one shows only once."""
        running = self._overview_child_sponsorships(sponsorships)
        known = ended | running
        replaced = self.env["recurring.contract"].sudo()
        for contract in known:
            if contract.parent_id != contract:
                replaced |= contract.parent_id
        seen = set()
        series = []
        for last in (known - replaced) | known:
            chain = []
            link = last
            while link in known and link.id not in seen:
                seen.add(link.id)
                chain.insert(0, link)
                link = link.parent_id
            if any(contract in ended for contract in chain):
                series.append(chain)

        def last_end(chain):
            return max(
                (link.end_date for link in chain if link in ended and link.end_date),
                default=fields.Datetime.to_datetime("1900-01-01"),
            )

        series.sort(key=last_end, reverse=True)
        return {
            "series": [
                {
                    "key": chain[-1].id,
                    "links": [
                        self._sponsorship_former_link(link, link in running)
                        for link in chain
                    ],
                }
                for chain in series[:SPONSORSHIP_LINES]
            ],
            "more": max(len(series) - SPONSORSHIP_LINES, 0),
            "last_end": format_date(self.env, last_end(series[0])) if series else "",
        }

    def _sponsorship_former_link(self, contract, running):
        """One sponsorship of a series, with the reason of its end. The end is
        "by_child" when the child left, not the sponsor."""
        reason = contract.end_reason_id
        return {
            **self._sponsorship_child_card(contract),
            "running": running,
            "start": contract.start_date.year if contract.start_date else "",
            "end": contract.end_date.year if contract.end_date and not running else "",
            "reason": reason.name or "" if not running else "",
            "by_child": reason
            == self.env.ref("sponsorship_compassion.end_reason_depart").sudo(),
        }

    def _sponsorship_group(self, sponsorships, ended):
        """For a member of a supporter group: the group, when it has other
        sponsorships."""
        if not self._is_supporter_group_member():
            return False
        group = self.parent_id
        others = (
            self.env["recurring.contract"]
            .sudo()
            .search_count(
                group._sponsorship_domain() + [("id", "not in", sponsorships.ids)]
            )
        )
        if not others:
            return False
        return {"id": group.id, "name": group.display_name, "count": others}

    def _sponsorship_action(self, name, model, domain, **context):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": name,
            "res_model": model,
            "view_mode": "list,form",
            "domain": domain,
            "context": context,
            "target": "current",
        }

    def action_view_sponsorships(self):
        """Running sponsorships of the partner or of the supporter group."""
        return self._sponsorship_action(
            _("Sponsorships of %s", self.name),
            "recurring.contract",
            self._sponsorship_domain(),
            default_partner_id=self.id,
            default_type="S",
        )

    def action_view_ended_sponsorships(self):
        return self._sponsorship_action(
            _("Ended sponsorships of %s", self.name),
            "recurring.contract",
            self._sponsorship_ended_domain(),
        )

    def action_view_sponsor_letters(self):
        return self._sponsorship_action(
            _("Letters of %s", self.name),
            "correspondence",
            self._sponsorship_letter_domain(),
        )

    def action_view_sponsor_gifts(self):
        return self._sponsorship_action(
            _("Gifts to children of %s", self.name),
            "sponsorship.gift",
            self._sponsorship_gift_domain(),
        )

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
        # Open requests: by their stage, date_closed is never set
        requests = self._open_requests()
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

    # Involvement and network: see INVOLVEMENT AND NETWORK below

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
        """Planned activities, shown above the history: those of the
        partner, those of its open opportunities, and the scheduled phone
        calls of both (crm_phonecall), the soonest first."""
        entries = [
            self._history_activity_entry(activity) for activity in self.activity_ids
        ]
        leads = self._involvement_open_leads()
        if leads:
            entries += [
                self._history_activity_entry(activity, activity.res_name)
                for activity in leads.activity_ids
            ]
        for call in self._history_scheduled_calls():
            entries.append(
                {
                    "key": f"call-{call.id}",
                    "id": call.id,
                    "res_model": "crm.phonecall",
                    "name": call.name or _("Call"),
                    "icon": "fa-phone",
                    "deadline": format_date(self.env, call.date),
                    "sort": fields.Datetime.to_string(call.date),
                    "state": self._history_call_state(call),
                    "user": call.user_id.name or "",
                    "record": call.opportunity_id.name or "",
                }
            )
        return sorted(entries, key=lambda entry: entry["sort"])

    def _history_activity_entry(self, activity, record=""):
        return {
            "key": f"activity-{activity.id}",
            "id": activity.id,
            "res_model": "mail.activity",
            "name": activity.summary or activity.activity_type_id.name or "",
            "icon": activity.icon or "fa-tasks",
            "deadline": format_date(self.env, activity.date_deadline),
            "sort": fields.Date.to_string(activity.date_deadline),
            "state": activity.state,
            "user": activity.user_id.name or "",
            "record": record or "",
        }

    ##########################################################################
    #                                OVERVIEW                                #
    ##########################################################################
    # Overview context of the partner form (roadmap D8.5, T3788): a "To deal
    # with" box, the key figures, then one card per context.

    def _context_overview(self):
        """Data of the overview. Each part is read on its own, so that a part
        the user may not read doesn't hide the others."""
        sponsorships = self._overview_sponsorships()
        overview = {}
        for name, method in (
            ("attention", self._overview_attention),
            ("figures", self._overview_figures),
            ("sponsorship", self._overview_sponsorship_card),
            ("donations", self._overview_donations_card),
            ("followup", self._overview_followup_card),
            ("involvement", self._overview_involvement_card),
        ):
            try:
                overview[name] = method(sponsorships)
            except AccessError:
                overview[name] = {"no_access": True}
        return overview

    ##########################################################################
    #                               HELPERS                                  #
    ##########################################################################

    def _overview_sponsorships(self):
        """Active sponsorships (of a child, for survival or of Compassion
        Communities) of the partner, or of a supporter group and its members,
        as payer or correspondent. Read as superuser: the user only sees what
        this returns."""
        return (
            self.env["recurring.contract"]
            .sudo()
            .search(self._sponsorship_domain(), order="start_date, id")
        )

    def _overview_sub_sponsorships(self):
        """Sponsorships in the SUB procedure. The SUB state stays on the
        sponsorship of the child who left, which is terminated: the
        replacement is a new sponsorship (its parent_id)."""
        return (
            self.env["recurring.contract"]
            .sudo()
            .search(
                self._sponsorship_partner_domain()
                + [("sds_state", "in", OVERVIEW_SUB_STATES)],
                order="sds_state_date, id",
            )
        )

    @staticmethod
    def _overview_child_sponsorships(sponsorships):
        return sponsorships.filtered(
            lambda c: c.type in OVERVIEW_SPONSORSHIP_TYPES and c.child_id
        )

    @staticmethod
    def _overview_child_name(child):
        return child.preferred_name or child.firstname or child.name or ""

    @staticmethod
    def _overview_age(birthdate, today):
        if not birthdate:
            return False
        return relativedelta(today, birthdate).years

    def _overview_entry(self, key, level, icon, title, detail="", action=None, name=""):
        """One entry of "To deal with". The action opens what the entry is
        about: {res_model, res_id} or {res_model, domain, name}. The name (a
        child, a request...) is listed when entries of the same kind are
        grouped."""
        return {
            "key": key,
            "level": level,
            "icon": icon,
            "title": title,
            "detail": detail,
            "action": action or False,
            "name": name,
        }

    @staticmethod
    def _overview_open(model, record_ids, name, views=None):
        """Action of an entry: the record, or the list of the records. Views:
        {"list": view id, "form": view id}, the default views otherwise."""
        views = views or {}
        if len(record_ids) == 1:
            action = {"res_model": model, "res_id": record_ids[0]}
            if views.get("form"):
                action["views"] = [[views["form"], "form"]]
            return action
        action = {
            "res_model": model,
            "domain": [("id", "in", list(record_ids))],
            "name": name,
        }
        if views:
            action["views"] = [
                [views.get("list") or False, "list"],
                [views.get("form") or False, "form"],
            ]
        return action

    def _overview_donation_groups(self, since=None, until=None, groupby=()):
        domain = self._donation_domain()
        if since:
            domain += [("date", ">=", since)]
        if until:
            domain += [("date", "<", until)]
        return self.env["account.move.line"]._read_group(
            domain,
            groupby=list(groupby),
            aggregates=["balance:sum", "date:min"],
        )

    def _open_requests(self):
        if "crm.claim" not in self.env:
            return []
        closed = [
            stage.id
            for stage in (
                self.env.ref(xmlid, raise_if_not_found=False)
                for xmlid in OVERVIEW_CLOSED_REQUEST_STAGES
            )
            if stage
        ]
        return self.env["crm.claim"].search(
            [("partner_id", "=", self.id), ("stage_id", "not in", closed)],
            order="date desc, id desc",
        )

    ##########################################################################
    #                              TO DEAL WITH                              #
    ##########################################################################

    def _overview_attention(self, sponsorships):
        entries = []
        for method in (
            self._attention_sponsorships,
            self._attention_invoices,
            self._attention_requests,
            self._attention_communications,
            self._attention_letters,
            self._attention_silent_children,
            self._attention_birthdays,
            self._attention_involvement,
        ):
            try:
                entries += method(sponsorships)
            except AccessError:
                continue
        entries = self._overview_group_entries(entries)
        return sorted(entries, key=lambda e: OVERVIEW_LEVELS.index(e["level"]))

    def _overview_group_entries(self, entries):
        """More than a few entries of the same kind (a company with hundreds
        of sponsorships): one entry for them all, that opens their list."""
        titles = {
            "sub": _("%s sponsorships in SUB procedure"),
            "suspended": _("%s children in suspended projects"),
            "waiting": _("%s sponsorships waiting for the first payment"),
            "disaster": _("%s disaster alerts"),
            "group": _("%s payment groups with suspended invoices"),
            "request": _("%s open requests"),
            "silent": _("%s children without a recent letter to their sponsor"),
            "birthday": _("%s birthdays in the next 30 days"),
            "event": _("%s events to come"),
            "crowdfunding": _("%s crowdfundings running"),
        }
        kinds = {}
        for entry in entries:
            kinds.setdefault(entry["key"].split("-")[0], []).append(entry)
        grouped = []
        for kind, same in kinds.items():
            if len(same) <= OVERVIEW_SAME_ENTRIES or kind not in titles:
                grouped += same
                continue
            first = same[0]
            model = first["action"]["res_model"]
            # The list keeps the form of the entries (the SUB form...)
            views = first["action"].get("views")
            views = {"form": views[0][0]} if views else None
            record_ids = list(
                dict.fromkeys(
                    record_id
                    for e in same
                    if e["action"]["res_model"] == model
                    for record_id in self._overview_action_ids(e["action"])
                )
            )
            title = titles[kind] % len(record_ids)
            names = list(
                dict.fromkeys(
                    name for e in same for name in e["name"].split(", ") if name
                )
            )
            grouped.append(
                self._overview_entry(
                    kind,
                    first["level"],
                    first["icon"],
                    title,
                    ", ".join(names[:OVERVIEW_SAME_ENTRIES])
                    + (" ..." if len(names) > OVERVIEW_SAME_ENTRIES else ""),
                    self._overview_open(model, record_ids, title, views),
                )
            )
        return grouped

    @staticmethod
    def _overview_action_ids(action):
        """Records an entry opens: its record, or the records of its list."""
        if action.get("res_id"):
            return [action["res_id"]]
        return next(
            (
                list(value)
                for field, operator, value in action.get("domain", [])
                if field == "id" and operator == "in"
            ),
            [],
        )

    def _attention_sponsorships(self, sponsorships):
        """SUB procedure, project suspended, disaster alert, waiting for the
        first payment and invoices suspended."""
        entries = []
        children = self._overview_child_sponsorships(sponsorships)
        sds_labels = dict(
            sponsorships._fields["sds_state"]._description_selection(self.env)
        )
        suspension_labels = dict(
            self.env["compassion.project"]
            ._fields["suspension"]
            ._description_selection(self.env)
        )
        today = fields.Date.context_today(self)
        for contract in self._overview_sub_sponsorships():
            name = self._overview_child_name(contract.child_id)
            details = [sds_labels.get(contract.sds_state, "")]
            if contract.sds_state_date:
                details.append(
                    _("since %s", format_date(self.env, contract.sds_state_date))
                )
            replacement = (
                self.env["recurring.contract"]
                .sudo()
                .search(
                    [
                        ("parent_id", "=", contract.id),
                        ("state", "not in", ("terminated", "cancelled")),
                    ],
                    limit=1,
                )
            )
            if replacement.child_id:
                details.append(
                    _(
                        "new child: %s",
                        self._overview_child_name(replacement.child_id),
                    )
                )
            if contract.sds_uid:
                details.append(contract.sds_uid.name)
            entries.append(
                self._overview_entry(
                    f"sub-{contract.id}",
                    "danger",
                    "fa-exchange",
                    _("Sponsorship of %s in SUB procedure", name),
                    " · ".join(d for d in details if d),
                    self._overview_open(
                        "recurring.contract",
                        contract.ids,
                        name,
                        {"form": self.env.ref(OVERVIEW_SUB_VIEW).id},
                    ),
                    name,
                )
            )
        for contract in children:
            child = contract.child_id
            name = self._overview_child_name(child)
            action = {"res_model": "recurring.contract", "res_id": contract.id}
            project = child.project_id
            if project.suspension:
                entries.append(
                    self._overview_entry(
                        f"suspended-{contract.id}",
                        "danger",
                        "fa-pause",
                        _(
                            "Project %(project)s suspended (%(child)s)",
                            project=project.fcp_id or project.name,
                            child=name,
                        ),
                        suspension_labels.get(project.suspension, ""),
                        {"res_model": "compassion.project", "res_id": project.id},
                        name,
                    )
                )
            if contract.state == "waiting":
                entries.append(
                    self._overview_entry(
                        f"waiting-{contract.id}",
                        "warning",
                        "fa-hourglass-half",
                        _("Sponsorship of %s waiting for the first payment", name),
                        _("started %s", format_date(self.env, contract.start_date))
                        if contract.start_date
                        else "",
                        action,
                        name,
                    )
                )
        if "child.disaster.impact" in self.env and children:
            impacts = (
                self.env["child.disaster.impact"]
                .sudo()
                .search(
                    [
                        ("child_id", "in", children.child_id.ids),
                        ("disaster_id.state", "=", "Active"),
                        # Only the recent ones: older alerts are no longer news
                        "|",
                        (
                            "disaster_id.disaster_date",
                            ">=",
                            today - relativedelta(months=OVERVIEW_DISASTER_MONTHS),
                        ),
                        "&",
                        ("disaster_id.disaster_date", "=", False),
                        (
                            "disaster_id.create_date",
                            ">=",
                            today - relativedelta(months=OVERVIEW_DISASTER_MONTHS),
                        ),
                    ]
                )
            )
            for alert in impacts.disaster_id:
                alert_children = impacts.filtered(
                    lambda i, alert=alert: i.disaster_id == alert
                ).child_id
                details = [
                    ", ".join(self._overview_child_name(c) for c in alert_children)
                ]
                if alert.disaster_date:
                    details.append(
                        _("since %s", format_date(self.env, alert.disaster_date))
                    )
                entries.append(
                    self._overview_entry(
                        f"disaster-{alert.id}",
                        "danger",
                        "fa-bolt",
                        _("Disaster alert: %s", alert.name or alert.disaster_type),
                        " · ".join(details),
                        {"res_model": "fo.disaster.alert", "res_id": alert.id},
                        alert.name or alert.disaster_type,
                    )
                )
        for group in sponsorships.group_id.filtered(
            lambda g: g.invoice_suspended_until and g.invoice_suspended_until >= today
        ):
            entries.append(
                self._overview_entry(
                    f"group-{group.id}",
                    "warning",
                    "fa-pause-circle",
                    _(
                        "Invoices suspended until %s",
                        format_date(self.env, group.invoice_suspended_until),
                    ),
                    group.display_name,
                    {"res_model": "recurring.contract.group", "res_id": group.id},
                    group.display_name,
                )
            )
        return entries

    def _attention_invoices(self, sponsorships):
        """Invoices due for more than a month only: the open ones would be
        too many."""
        invoices = self.env["account.move"].search(
            [
                ("partner_id", "in", self._sponsorship_partners().ids),
                *self._overdue_invoice_domain(),
            ],
            order="invoice_date_due, id",
        )
        if not invoices:
            return []
        amount = format_amount(
            self.env,
            sum(invoices.mapped("amount_residual")),
            self.env.company.currency_id,
        )
        return [
            self._overview_entry(
                "invoices",
                "danger",
                "fa-money",
                _(
                    "%(count)s overdue invoice(s): %(amount)s",
                    count=len(invoices),
                    amount=amount,
                ),
                _(
                    "oldest due %s",
                    format_date(self.env, invoices[0].invoice_date_due),
                ),
                self._overview_open(
                    "account.move", invoices.ids, _("Overdue invoices")
                ),
            )
        ]

    def _attention_requests(self, sponsorships):
        requests = self._open_requests()
        return [
            self._overview_entry(
                f"request-{request.id}",
                "warning",
                "fa-life-ring",
                _("Open request: %s", request.name or ""),
                " · ".join(
                    d
                    for d in (
                        request.stage_id.name or "",
                        _("since %s", format_date(self.env, request.date))
                        if request.date
                        else "",
                    )
                    if d
                ),
                {"res_model": "crm.claim", "res_id": request.id},
                request.name or "",
            )
            for request in requests
        ]

    def _attention_communications(self, sponsorships):
        jobs = self.env["partner.communication.job"].search(
            [("partner_id", "=", self.id), ("state", "=", "pending")],
            order="date desc, id desc",
        )
        if not jobs:
            return []
        names = list(dict.fromkeys(jobs.mapped("config_id.name")))
        return [
            self._overview_entry(
                "communications",
                "info",
                "fa-envelope-o",
                _("%s communication(s) pending", len(jobs)),
                ", ".join(names[:2]) + (" ..." if len(names) > 2 else ""),
                self._overview_open(
                    "partner.communication.job", jobs.ids, _("Pending communications")
                ),
            )
        ]

    def _attention_letters(self, sponsorships):
        """Letters in our translation platform. They open in its views."""
        letters = self.env["correspondence"].search(
            [
                *self._sponsorship_letter_domain(),
                ("state", "=", OVERVIEW_TRANSLATION_STATE),
            ]
        )
        if not letters:
            return []
        details = []
        for letter in letters[:3]:
            name = self._overview_child_name(letter.child_id)
            if letter.direction == B2S:
                details.append(_("from %s", name))
            else:
                details.append(_("to %s", name))
        return [
            self._overview_entry(
                "letters",
                "info",
                "fa-language",
                _("%s letter(s) in translation", len(letters)),
                " · ".join(details) + (" ..." if len(letters) > 3 else ""),
                self._overview_open(
                    "correspondence",
                    letters.ids,
                    _("Letters in translation"),
                    self._overview_translation_views(),
                ),
            )
        ]

    def _overview_translation_views(self):
        """Views of the translation platform, when it is installed."""
        views = {}
        for view_type, xmlid in OVERVIEW_TRANSLATION_VIEWS.items():
            view = self.env.ref(xmlid, raise_if_not_found=False)
            if view:
                views[view_type] = view.id
        return views

    def _attention_silent_children(self, sponsorships):
        """Children whose sponsor hasn't received a letter for months."""
        entries = []
        silences = self._sponsorship_silences(
            self._overview_child_sponsorships(sponsorships)
        )
        for contract, months in silences.items():
            name = self._overview_child_name(contract.child_id)
            entries.append(
                self._overview_entry(
                    f"silent-{contract.id}",
                    "warning",
                    "fa-envelope-o",
                    _("No letter from %s", name),
                    _("for %s months", months),
                    {"res_model": "recurring.contract", "res_id": contract.id},
                    name,
                )
            )
        return entries

    def _attention_birthdays(self, sponsorships):
        """Birthdays of the next days, one entry per date: many children are
        born on the 1st of January (the date is often unknown)."""
        today = fields.Date.context_today(self)
        by_date = {}
        for contract in self._overview_child_sponsorships(sponsorships):
            child = contract.child_id
            if not child.birthdate:
                continue
            birthday = self._overview_next_birthday(child.birthdate, today)
            if (birthday - today).days > OVERVIEW_BIRTHDAY_DAYS:
                continue
            by_date.setdefault(birthday, self.env["compassion.child"])
            by_date[birthday] |= child
        entries = []
        for birthday, children in sorted(by_date.items()):
            days = (birthday - today).days
            names = [self._overview_child_name(c) for c in children]
            ages = [relativedelta(birthday, c.birthdate).years for c in children]
            name = ", ".join(names)
            if len(children) > OVERVIEW_SAME_ENTRIES:
                # Many children born that day (the 1st of January): the count
                title = (
                    _(
                        "%(count)s birthdays in %(days)s days",
                        count=len(children),
                        days=days,
                    )
                    if days
                    else _("%s birthdays today", len(children))
                )
                detail = _(
                    "%(date)s · %(children)s ...",
                    date=format_date(self.env, birthday),
                    children=", ".join(names[:OVERVIEW_SAME_ENTRIES]),
                )
            elif len(children) == 1:
                title = (
                    _("%(child)s's birthday in %(days)s days", child=name, days=days)
                    if days
                    else _("%s's birthday today", name)
                )
                detail = _(
                    "%(date)s · %(age)s years old",
                    date=format_date(self.env, birthday),
                    age=ages[0],
                )
            else:
                title = (
                    _(
                        "Birthdays in %(days)s days: %(children)s",
                        days=days,
                        children=name,
                    )
                    if days
                    else _("Birthdays today: %s", name)
                )
                detail = _(
                    "%(date)s · %(ages)s years old",
                    date=format_date(self.env, birthday),
                    ages=", ".join(str(age) for age in ages),
                )
            entries.append(
                self._overview_entry(
                    f"birthday-{birthday.isoformat()}",
                    "upcoming",
                    "fa-birthday-cake",
                    title,
                    detail,
                    self._overview_open("compassion.child", children.ids, title),
                    name,
                )
            )
        return entries

    @staticmethod
    def _overview_next_birthday(birthdate, today):
        try:
            birthday = birthdate.replace(year=today.year)
        except ValueError:  # 29 February
            birthday = birthdate.replace(year=today.year, day=28)
        if birthday < today:
            try:
                birthday = birthdate.replace(year=today.year + 1)
            except ValueError:
                birthday = birthdate.replace(year=today.year + 1, day=28)
        return birthday

    def _attention_involvement(self, sponsorships):
        """Events not ended yet and crowdfundings still running."""
        entries = []
        now = fields.Datetime.now()
        if "event.registration" in self.env:
            registrations = self.env["event.registration"].search(
                [
                    ("partner_id", "=", self.id),
                    ("state", "in", ("draft", "open")),
                    ("event_id.date_end", ">=", now),
                ]
            )
            for registration in registrations:
                event = registration.event_id
                entries.append(
                    self._overview_entry(
                        f"event-{registration.id}",
                        "upcoming",
                        "fa-calendar",
                        _("Registered: %s", event.name),
                        format_date(self.env, event.date_begin)
                        if event.date_begin
                        else "",
                        {"res_model": "event.registration", "res_id": registration.id},
                        event.name,
                    )
                )
        for project, role in self._overview_crowdfundings(active=True):
            entries.append(
                self._overview_entry(
                    f"crowdfunding-{project.id}",
                    "upcoming",
                    "fa-flag",
                    _("Crowdfunding: %s", project.name),
                    " · ".join(
                        d
                        for d in (
                            role,
                            _("until %s", format_date(self.env, project.deadline))
                            if project.deadline
                            else "",
                        )
                        if d
                    ),
                    {"res_model": "crowdfunding.project", "res_id": project.id},
                    project.name,
                )
            )
        return entries

    def _overview_crowdfundings(self, active=False):
        """Crowdfunding projects of the partner, as owner or participant:
        [(project, role)]."""
        if "crowdfunding.project" not in self.env:
            return []
        domain = [
            "|",
            ("project_owner_id", "=", self.id),
            ("participant_ids.partner_id", "=", self.id),
        ]
        if active:
            domain += [("state", "=", "active")]
        projects = self.env["crowdfunding.project"].search(domain)
        return [
            (
                project,
                _("owner") if project.project_owner_id == self else _("participant"),
            )
            for project in projects
        ]

    ##########################################################################
    #                              KEY FIGURES                               #
    ##########################################################################

    def _overview_figures(self, sponsorships):
        currency = self.env.company.currency_id
        children = self._overview_child_sponsorships(sponsorships)
        figures = {
            "sponsorships": len(children),
            "survival": len(
                self._sponsorships_of_type(sponsorships, OVERVIEW_SURVIVAL_TYPE)
            ),
            "communities": len(
                self._sponsorships_of_type(sponsorships, OVERVIEW_COMMUNITIES_TYPE)
            ),
            "letters": False,
        }
        if children:
            letter_obj = self.env["correspondence"]
            last_year = self._sponsorship_letter_domain() + [
                ("create_date", ">=", self._sponsorship_year_ago()),
            ]
            received = letter_obj.search_count(last_year + [("direction", "=", B2S)])
            written = letter_obj.search_count(last_year + [("direction", "!=", B2S)])
            figures["letters"] = {
                "total": received + written,
                "received": received,
                "written": written,
            }
        try:
            figures.update(self._overview_giving_figures(currency))
        except AccessError:
            figures["giving_no_access"] = True
        return figures

    def _overview_giving_figures(self, currency):
        today = fields.Date.context_today(self)
        year_ago = today - relativedelta(years=1)
        # No line at all: the sums are empty (None)
        last_year = -sum(
            balance or 0.0
            for balance, _date in self._overview_donation_groups(year_ago)
        )
        year_before = -sum(
            balance or 0.0
            for balance, _date in self._overview_donation_groups(
                year_ago - relativedelta(years=1), year_ago
            )
        )
        ((total, first_date),) = self._overview_donation_groups()
        last_year = last_year or 0.0  # not -0.0
        trend = (
            round(100 * (last_year - year_before) / year_before)
            if year_before > 0
            else False
        )
        return {
            "given": format_amount(self.env, last_year, currency),
            "given_amount": last_year,
            "trend": trend,
            "since": first_date.year if first_date else False,
            "total": format_amount(self.env, -(total or 0.0), currency)
            if first_date
            else "",
        }

    ##########################################################################
    #                                 CARDS                                  #
    ##########################################################################

    def _overview_sponsorship_card(self, sponsorships):
        all_children = self._overview_child_sponsorships(sponsorships)
        # The most recent sponsorships first
        children = all_children.sorted(
            lambda c: (c.start_date or fields.Datetime.now(), c.id), reverse=True
        )[:OVERVIEW_CHILD_TILES]
        today = fields.Date.context_today(self)
        dots = self._overview_letter_dots(children.child_id)
        tiles = []
        for contract in children:
            child = contract.child_id.with_context(bin_size=True)
            country = child.project_id.country_id
            tiles.append(
                {
                    "contract_id": contract.id,
                    "child_id": child.id,
                    "name": self._overview_child_name(child),
                    "initial": (self._overview_child_name(child) or "?")[0].upper(),
                    "age": self._overview_age(child.birthdate, today),
                    "since": contract.start_date.year if contract.start_date else "",
                    "country": country.name or "",
                    "flag": country.image_url or "",
                    "portrait": bool(child.portrait),
                    # A replacement child of the SUB procedure: the state is
                    # on the sponsorship it replaces
                    # (its id: the badge opens it in the SUB form)
                    "sub": self._sponsorship_sub(contract).id,
                    "waiting": contract.state == "waiting",
                    "dots": dots.get(child.id, []),
                }
            )
        programmes = (sponsorships - all_children).sorted("start_date", reverse=True)
        return {
            "children": tiles,
            "programmes": [
                {
                    **self._sponsorship_programme(contract),
                    "since": contract.start_date.year if contract.start_date else "",
                }
                for contract in programmes[:OVERVIEW_CHILD_TILES]
            ],
            "more": len(all_children)
            - len(children)
            + max(len(programmes) - OVERVIEW_CHILD_TILES, 0),
            # The SUB badge opens the sponsorship in this form
            "sub_view_id": self.env.ref(OVERVIEW_SUB_VIEW).id,
        }

    def _overview_letter_dots(self, children):
        """Letters of the last months with each child: "in" (received) then
        "out" (written), then empty dots: {child id: [dots]}."""
        if not children:
            return {}
        groups = self.env["correspondence"]._read_group(
            [
                *self._sponsorship_letter_domain(),
                ("child_id", "in", children.ids),
                (
                    "create_date",
                    ">=",
                    fields.Datetime.now()
                    - relativedelta(months=OVERVIEW_LETTER_MONTHS),
                ),
            ],
            groupby=["child_id", "direction"],
            aggregates=["__count"],
        )
        counts = {}
        for child, direction, count in groups:
            kind = "in" if direction == B2S else "out"
            counts.setdefault(child.id, {"in": 0, "out": 0})[kind] += count
        dots = {}
        for child in children:
            count = counts.get(child.id, {"in": 0, "out": 0})
            line = ["in"] * count["in"] + ["out"] * count["out"]
            line = line[:OVERVIEW_LETTER_DOTS]
            dots[child.id] = line + [""] * (OVERVIEW_LETTER_DOTS - len(line))
        return dots

    def _overview_donations_card(self, sponsorships):
        currency = self.env.company.currency_id
        year_ago = fields.Date.context_today(self) - relativedelta(years=1)
        kinds = [
            (key, self.env.ref(xmlid, raise_if_not_found=False))
            for key, xmlid in OVERVIEW_GIVING_KINDS
        ]
        totals = dict.fromkeys(["sponsorships", "funds", "gifts", "other"], 0.0)
        for product, balance, _date in self._overview_donation_groups(
            year_ago, groupby=["product_id"]
        ):
            category = product.categ_id
            key = next(
                (
                    key
                    for key, kind in kinds
                    if kind
                    and category
                    and (category.parent_path or "").startswith(kind.parent_path)
                ),
                "other",
            )
            totals[key] -= balance or 0.0
        labels = {
            "sponsorships": _("Sponsorships"),
            "funds": _("Funds"),
            "gifts": _("Gifts to children"),
            "other": _("Other"),
        }
        parts = [
            {
                "key": key,
                "label": labels[key],
                "amount": amount,
                "amount_label": format_amount(self.env, amount, currency),
            }
            # The largest first
            for key, amount in sorted(
                totals.items(), key=lambda item: item[1], reverse=True
            )
            if amount > 0
        ]
        total = sum(part["amount"] for part in parts)
        mandate = self.valid_mandate_id
        card = {
            "parts": parts,
            "total": total,
            "total_label": format_amount(self.env, total, currency),
            "payment_mode": self.customer_payment_mode_id.name or "",
            "mandate": bool(mandate),
        }
        return card

    def _overview_followup_card(self, sponsorships):
        """The preferences are read in the form itself: only what is not a
        field of the form."""
        return {
            "segment": self.primary_segment_id.name or "",
            "surveys": self.survey_input_count,
            "requests": len(self._open_requests()),
        }

    def _overview_involvement_card(self, sponsorships):
        """Badges of the involvement context, shown only when not empty: no
        Zoom (every new sponsor is invited), the opportunity that changed
        last instead of a count and an amount (seldom filled), and the child
        protection only when something is due."""
        advocate = self.advocate_details_id
        card = {
            "advocate": False,
            "events": 0,
            "next_event": "",
            "brought": self.env["recurring.contract"]
            .sudo()
            .search_count(self._brought_sponsorship_domain()),
            "crowdfundings": 0,
            "crowdfunding_amount": "",
            "translator": bool(self._involvement_translator_user()),
            "protection_due": False,
            "church": self.church_id.display_name or "",
            "church_id": self.church_id.id,
            # A church: its members instead of its own church
            "church_members": self.church_member_count
            if self.partner_kind == "church"
            else False,
            "opportunity": False,
            "group": False,
            "relations": len(self.relation_all_ids),
        }
        if advocate:
            card["advocate"] = {
                "id": advocate.id,
                "state": dict(
                    advocate._fields["state"]._description_selection(self.env)
                ).get(advocate.state, ""),
                "engagements": ", ".join(advocate.engagement_ids.mapped("name")),
            }
        # Registered, as staff, or at its place (a church hosts events)
        events = self._involvement_event_count()
        card["events"] = events["count"]
        card["next_event"] = events["detail"]
        crowdfundings = self._overview_crowdfundings()
        if crowdfundings:
            card["crowdfundings"] = len(crowdfundings)
            card["crowdfunding_amount"] = format_amount(
                self.env,
                sum(project.amount_reached for project, _role in crowdfundings),
                self.env.company.currency_id,
            )
        protection = self._involvement_protection()
        card["protection_due"] = bool(protection and protection["record_due"])
        leads = self._involvement_open_leads()
        if leads:
            lead = leads[0]
            card["opportunity"] = {
                "id": lead.id,
                "stage": lead.stage_id.name or "",
                "user": lead.user_id.name or "",
                "count": len(leads),
            }
        group = self.parent_id
        if group.partner_kind == "supporter_group":
            card["group"] = {
                "id": group.id,
                "name": group.name,
                "members": len(group.child_ids.filtered(lambda p: p.type == "contact")),
            }
        return card

    ##########################################################################
    #                        INVOLVEMENT AND NETWORK                         #
    ##########################################################################

    def _context_involvement(self):
        """Data of the involvement context. Each part is read on its own, so
        that a part the user may not read doesn't hide the others."""
        data = {
            "kind": self.partner_kind,
            "is_company": self.is_company,
        }
        for name, method in (
            ("figures", self._involvement_figures),
            ("advocate", self._involvement_advocate),
            ("translator", self._involvement_translator),
            ("protection", self._involvement_protection),
            ("activities", self._involvement_activities),
            ("zoom", self._involvement_zoom),
            ("origins", self._involvement_origins),
            ("relationship", self._involvement_relationship),
            ("network", self._involvement_network),
            ("people", self._involvement_people),
            ("members", self._involvement_members),
        ):
            try:
                data[name] = method()
            except AccessError:
                data[name] = {"no_access": True}
        return data

    ##########################################################################
    #                             KEY FIGURES                                #
    ##########################################################################

    def _involvement_figures(self):
        """Figures shown only when not 0, each opening its list (the method
        of the partner given as "action"). A company shows first what
        happened at its place, a person what it did."""
        figures = []
        year_ago = fields.Datetime.now() - relativedelta(years=1)
        if self.is_company:
            if self.partner_kind == "church" and self.church_member_count:
                figures.append(
                    self._involvement_figure(
                        "members",
                        _("Members"),
                        self.church_member_count,
                        "",
                        "action_view_church_members",
                    )
                )
            hosted = self._involvement_hosted_events()
            if hosted:
                recent = hosted.filtered(lambda e: e.start_date >= year_ago)
                figures.append(
                    self._involvement_figure(
                        "hosted",
                        _("Events hosted"),
                        len(hosted),
                        _("%s in the last 12 months", len(recent)),
                        "action_view_involvement_events",
                    )
                )
                won = sum(hosted.mapped("won_sponsorships"))
                if won:
                    figures.append(
                        self._involvement_figure(
                            "won",
                            _("Sponsorships from its events"),
                            won,
                            _(
                                "%s in the last 12 months",
                                sum(recent.mapped("won_sponsorships")),
                            ),
                            "action_view_involvement_events",
                        )
                    )
                income = sum(hosted.mapped("total_income"))
                if income:
                    figures.append(
                        self._involvement_figure(
                            "income",
                            _("Raised at its events"),
                            format_amount(
                                self.env, income, self.env.company.currency_id
                            ),
                            _("income of the events"),
                            "action_view_involvement_events",
                        )
                    )
        figures += self._involvement_ambassador_figures(year_ago)
        if not self.is_company:
            events = self._involvement_event_count()
            if events["count"]:
                figures.append(
                    self._involvement_figure(
                        "events",
                        _("Events"),
                        events["count"],
                        events["detail"],
                        "action_view_involvement_events",
                    )
                )
            figures += self._involvement_translator_figures()
        return figures

    def _involvement_translator_figures(self):
        """Letters translated, for a user allowed to read the translators
        (a group of sbc_translation)."""
        translator = self._involvement_translator_user()
        try:
            if not translator or not translator.nb_translated_letters:
                return []
            return [
                self._involvement_figure(
                    "translated",
                    _("Letters translated"),
                    translator.nb_translated_letters,
                    _("%s this year", translator.nb_translated_letters_this_year),
                    "action_view_translated_letters",
                )
            ]
        except AccessError:
            return []

    @staticmethod
    def _involvement_figure(key, label, value, detail, action):
        return {
            "key": key,
            "label": label,
            "value": str(value),
            "detail": detail,
            "action": action,
        }

    def _involvement_ambassador_figures(self, year_ago):
        """Sponsorships brought and money raised as ambassador."""
        figures = []
        contract_obj = self.env["recurring.contract"].sudo()
        brought = contract_obj.search_count(self._brought_sponsorship_domain())
        if brought:
            figures.append(
                self._involvement_figure(
                    "brought",
                    _("Sponsorships brought"),
                    brought,
                    _(
                        "%s in the last 12 months",
                        contract_obj.search_count(
                            self._brought_sponsorship_domain()
                            + [("create_date", ">=", year_ago)]
                        ),
                    ),
                    "action_view_brought_sponsorships",
                )
            )
        try:
            raised = self._involvement_raised(year_ago)
        except AccessError:
            raised = False
        if raised:
            figures.append(raised)
        return figures

    def _involvement_raised(self, year_ago):
        line_obj = self.env["account.move.line"]
        domain = self._raised_as_ambassador_domain()
        currency = self.env.company.currency_id
        total = -(line_obj._read_group(domain, aggregates=["balance:sum"])[0][0] or 0)
        if not total:
            return False
        recent = -(
            line_obj._read_group(
                domain + [("date", ">=", year_ago.date())],
                aggregates=["balance:sum"],
            )[0][0]
            or 0
        )
        return self._involvement_figure(
            "raised",
            _("Raised as ambassador"),
            format_amount(self.env, total, currency),
            _("%s in the last 12 months", format_amount(self.env, recent, currency)),
            "action_view_raised_as_ambassador",
        )

    def _brought_sponsorship_domain(self):
        """Sponsorships whose ambassador is the partner: the partner who
        brought them (crm_compassion)."""
        return [
            ("ambassador_id", "=", self.id),
            ("state", "!=", "cancelled"),
            ("type", "in", SPONSORSHIP_TYPES),
        ]

    def _raised_as_ambassador_domain(self):
        """Money received with the partner as ambassador, not related to a
        contract: the gifts made at its events, crowdfundings and
        collections. Its own gifts count too. The sponsorships it brought
        are counted as sponsorships, not as money.

        A line counts when its invoice is paid (or reversed by a credit note,
        which then cancels it out), or when it was booked directly from a
        bank statement line, as for the barometer of the events
        (website_event_compassion, _received_donation_domain)."""
        return [
            ("user_id", "=", self.id),
            ("contract_id", "=", False),
            ("parent_state", "=", "posted"),
            ("account_id.account_type", "in", ("income", "income_other")),
            "|",
            ("payment_state", "in", ("paid", "reversed")),
            ("move_id.statement_line_id", "!=", False),
        ]

    def _involvement_event_count(self):
        """Events of a person: registrations, as staff or as venue."""
        now = fields.Datetime.now()
        count = 0
        next_dates = []
        if "event.registration" in self.env:
            registrations = self.env["event.registration"].search(
                [("partner_id", "=", self.id), ("state", "!=", "cancel")]
            )
            count += len(registrations)
            next_dates += [
                r.event_id.date_begin
                for r in registrations
                if r.event_id.date_begin and r.event_id.date_begin >= now
            ]
        events = self._involvement_compassion_events()
        count += len(events)
        next_dates += [e.start_date for e in events if e.start_date >= now]
        staff = len(events.filtered(lambda e: self in e.staff_ids))
        details = []
        if staff:
            details.append(_("%s as staff", staff))
        if next_dates:
            details.append(_("next %s", format_date(self.env, min(next_dates))))
        return {"count": count, "detail": " · ".join(details)}

    def _involvement_compassion_events(self):
        """Compassion events where the partner works (staff) or that take
        place at its place (venue)."""
        return self.env["crm.event.compassion"].search(
            ["|", ("staff_ids", "=", self.id), ("partner_id", "=", self.id)],
            order="start_date desc, id desc",
        )

    def _involvement_hosted_events(self):
        return self.env["crm.event.compassion"].search(
            [("partner_id", "=", self.id)], order="start_date desc, id desc"
        )

    ##########################################################################
    #                               ROLES                                    #
    ##########################################################################

    def _involvement_advocate(self):
        advocate = self.advocate_details_id
        if not advocate:
            return {
                "id": False,
                "interested": self.interested_for_volunteering,
            }
        states = dict(advocate._fields["state"]._description_selection(self.env))
        sizes = dict(advocate._fields["t_shirt_size"]._description_selection(self.env))
        shirt_types = dict(
            advocate._fields["t_shirt_type"]._description_selection(self.env)
        )
        formations = advocate.formation_ids.sorted("start", reverse=True)
        return {
            "id": advocate.id,
            "state": advocate.state,
            "state_label": states.get(advocate.state, ""),
            "since": format_date(self.env, advocate.active_since)
            if advocate.active_since
            else "",
            "break_end": format_date(self.env, advocate.break_end)
            if advocate.state == "on_break" and advocate.break_end
            else "",
            "trainings": len(formations),
            "last_training": format_date(self.env, formations[0].start)
            if formations
            else "",
            "last_event": format_date(self.env, advocate.last_event)
            if advocate.last_event
            else "",
            "t_shirt": " ".join(
                label
                for label in (
                    sizes.get(advocate.t_shirt_size, ""),
                    shirt_types.get(advocate.t_shirt_type, ""),
                )
                if label
            ),
            "has_car": advocate.has_car or "",
            "engagements": advocate.engagement_ids.mapped("name"),
            "quote": (advocate.quote or "").strip(),
        }

    def _involvement_translator_user(self):
        """Translator of the translation platform (sbc_translation, not a
        dependency)."""
        if "translation_user_id" not in self._fields:
            return False
        return self.translation_user_id

    def _involvement_translator(self):
        translator = self._involvement_translator_user()
        if not translator:
            return False
        return {
            "id": translator.id,
            "active": translator.active,
            "since": format_date(self.env, translator.translator_since)
            if translator.translator_since
            else "",
            "this_year": translator.nb_translated_letters_this_year,
            "last_year": translator.nb_translated_letters_last_year,
            "skills": [
                {
                    "name": skill.competence_id.name or "",
                    "verified": skill.verified,
                }
                for skill in translator.translation_skills.sorted(
                    lambda s: (not s.verified, s.competence_id.name or "")
                )
            ],
        }

    def _involvement_protection(self):
        """Child protection documents (child_protection), for the partners
        who meet children or their letters: advocates, translators, trip
        participants and event staff.

        Everyone sees whether a document is there and when the criminal
        record is due: its date is not restricted on the field. The files are
        shown and changed in a dialog, the criminal record only for the group
        Manage Criminal Records (restricted on the field)."""
        if not self._involvement_needs_protection():
            return False
        today = fields.Date.context_today(self)
        record_date = self.criminal_record_date
        valid_until = (
            record_date + relativedelta(months=CRIMINAL_RECORD_MONTHS)
            if record_date
            else False
        )
        charter = self.date_agreed_child_protection_charter
        return {
            "charter": format_date(self.env, charter) if charter else "",
            "record": bool(record_date),
            "record_valid_until": format_date(self.env, valid_until)
            if valid_until
            else "",
            "record_due": not valid_until or valid_until < today,
            "code_of_conduct": bool(
                self.with_context(bin_size=True).code_of_conduct_file
            ),
            "can_manage": self.env.user.has_group(
                "child_protection.group_criminal_record"
            ),
        }

    def _involvement_needs_protection(self):
        # Documents of a person: not of a company, nor of a supporter group
        # whose members are there to sign them
        if self.is_company:
            return False
        if self.partner_kind == "supporter_group" and self.child_ids.filtered(
            lambda p: p.type == "contact"
        ):
            return False
        advocate = self.advocate_details_id
        if advocate and advocate.state != "inactive":
            return True
        # Whether the partner translates is not a secret: as superuser, the
        # translators are restricted to a group of sbc_translation
        translator = self._involvement_translator_user()
        if translator and translator.sudo().active:
            return True
        since = fields.Datetime.now() - relativedelta(months=CHILD_PROTECTION_MONTHS)
        if self.env["crm.event.compassion"].search_count(
            [("staff_ids", "=", self.id), ("end_date", ">=", since)], limit=1
        ):
            return True
        if "event.registration" not in self.env:
            return False
        registration_obj = self.env["event.registration"]
        return bool(
            "trip_type_id" in registration_obj._fields
            and registration_obj.search_count(
                [
                    ("partner_id", "=", self.id),
                    ("state", "!=", "cancel"),
                    ("trip_type_id", "!=", False),
                    ("event_id.date_end", ">=", since),
                ],
                limit=1,
            )
        )

    ##########################################################################
    #                             ACTIVITIES                                 #
    ##########################################################################

    def _involvement_activities(self):
        """One list of what the partner took part in: events (registered, as
        staff or at its place), trips and Muskathlons, crowdfundings and
        trainings. Coming ones first, the soonest first, then the past ones,
        the most recent first. The list filters by kind on the client."""
        now = fields.Datetime.now()
        lines = []
        lines += self._involvement_registration_lines(now)
        lines += self._involvement_event_lines(now)
        lines += self._involvement_crowdfunding_lines()
        lines += self._involvement_training_lines(now)
        upcoming = sorted(
            (line for line in lines if line["upcoming"]), key=lambda li: li["sort"]
        )
        past = sorted(
            (line for line in lines if not line["upcoming"]),
            key=lambda li: li["sort"],
            reverse=True,
        )
        lines = upcoming + past
        labels = {
            "event": _("Events"),
            "trip": _("Trips & Muskathlon"),
            "crowdfunding": _("Crowdfunding"),
            "training": _("Trainings"),
        }
        return {
            "lines": lines,
            "kinds": [
                {
                    "key": kind,
                    "label": labels[kind],
                    "count": len([li for li in lines if li["kind"] == kind]),
                }
                for kind in INVOLVEMENT_ACTIVITY_KINDS
                if any(li["kind"] == kind for li in lines)
            ],
        }

    @staticmethod
    def _involvement_line(key, kind, icon, date, name, role, role_kind, action):
        return {
            "key": key,
            "kind": kind,
            "icon": icon,
            "date": date,
            "sort": "",
            "upcoming": False,
            "name": name,
            "role": role,
            "role_kind": role_kind,
            "result": "",
            "detail": "",
            "progress": False,
            "status": "",
            "status_level": "",
            "action": action,
        }

    def _involvement_status(self, line, upcoming, label=""):
        line["upcoming"] = upcoming
        line["status"] = label or (_("Coming") if upcoming else _("Done"))
        line["status_level"] = "info" if upcoming else "muted"
        return line

    def _involvement_registration_lines(self, now):
        if "event.registration" not in self.env:
            return []
        registrations = self.env["event.registration"].search(
            [("partner_id", "=", self.id), ("state", "!=", "cancel")],
            order="event_begin_date desc, id desc",
            limit=INVOLVEMENT_ACTIVITY_LIMIT,
        )
        fields_ = registrations._fields
        currency = self.env.company.currency_id
        lines = []
        for registration in registrations:
            event = registration.event_id
            trip = "trip_type_id" in fields_ and registration.trip_type_id
            muskathlon = "is_muskathlon" in fields_ and registration.is_muskathlon
            name = event.name or ""
            if muskathlon and registration.sport_discipline_id:
                name = f"{name} · {registration.sport_discipline_id.display_name}"
            line = self._involvement_line(
                f"registration-{registration.id}",
                "trip" if trip or muskathlon else "event",
                "fa-plane" if trip else "fa-trophy" if muskathlon else "fa-calendar",
                format_date(self.env, event.date_begin) if event.date_begin else "",
                name,
                _("Runner") if muskathlon else _("Participant"),
                "participant",
                {"res_model": "event.registration", "res_id": registration.id},
            )
            line["sort"] = fields.Datetime.to_string(event.date_begin) or ""
            results = []
            if (
                "fundraising" in fields_
                and registration.fundraising
                and registration.amount_objective
            ):
                raised = registration.amount_raised
                objective = registration.amount_objective
                line["progress"] = min(100, round(100 * raised / objective))
                results.append(
                    f"{format_amount(self.env, raised, currency)}"
                    f" / {format_amount(self.env, objective, currency)}"
                )
            if (
                "incomplete_task_count" in fields_
                and registration.incomplete_task_count
            ):
                results.append(_("%s tasks to do", registration.incomplete_task_count))
            line["result"] = " · ".join(results)
            stage = (
                registration.stage_id.name
                if "stage_id" in fields_ and registration.stage_id
                else ""
            )
            upcoming = bool(event.date_end and event.date_end >= now)
            lines.append(self._involvement_status(line, upcoming, stage))
        return lines

    def _involvement_event_lines(self, now):
        """Compassion events as staff or at the partner's place (venue)."""
        events = self.env["crm.event.compassion"].search(
            ["|", ("staff_ids", "=", self.id), ("partner_id", "=", self.id)],
            order="start_date desc, id desc",
            limit=INVOLVEMENT_ACTIVITY_LIMIT,
        )
        types = dict(
            self.env["crm.event.compassion"]
            ._fields["type"]
            ._description_selection(self.env)
        )
        currency = self.env.company.currency_id
        lines = []
        for event in events:
            host = event.partner_id == self
            name = event.name or ""
            if not host and event.partner_id:
                name = f"{name} · {event.partner_id.name}"
            line = self._involvement_line(
                f"compassion-event-{event.id}",
                "event",
                "fa-calendar",
                format_date(self.env, event.start_date),
                name,
                _("Host") if host else _("Staff"),
                "host" if host else "staff",
                {"res_model": "crm.event.compassion", "res_id": event.id},
            )
            line["sort"] = fields.Datetime.to_string(event.start_date)
            upcoming = event.end_date >= now
            results = []
            if upcoming and event.planned_sponsorships:
                results.append(_("%s sponsorships planned", event.planned_sponsorships))
            elif event.won_sponsorships:
                results.append(_("%s sponsorships", event.won_sponsorships))
            if host and event.total_income:
                results.append(format_amount(self.env, event.total_income, currency))
            line["result"] = " · ".join(results)
            # The type, and for its host who worked at the event
            details = [types.get(event.type, "")]
            if host:
                details.append(", ".join(event.staff_ids[:3].mapped("name")))
            line["detail"] = " · ".join(d for d in details if d)
            lines.append(self._involvement_status(line, upcoming))
        return lines

    def _involvement_crowdfunding_lines(self):
        projects = self._overview_crowdfundings()
        if not projects:
            return []
        states = dict(
            self.env["crowdfunding.project"]
            ._fields["state"]
            ._description_selection(self.env)
        )
        currency = self.env.company.currency_id
        lines = []
        for project, role in projects[:INVOLVEMENT_ACTIVITY_LIMIT]:
            owner = project.project_owner_id == self
            line = self._involvement_line(
                f"crowdfunding-{project.id}",
                "crowdfunding",
                "fa-flag",
                _("until %s", format_date(self.env, project.deadline))
                if project.deadline
                else "",
                project.name or "",
                role.capitalize(),
                "owner" if owner else "participant",
                {"res_model": "crowdfunding.project", "res_id": project.id},
            )
            line["sort"] = fields.Date.to_string(project.deadline) or ""
            results = [format_amount(self.env, project.amount_reached, currency)]
            if project.number_sponsorships_reached:
                results.append(
                    _("%s sponsorships", project.number_sponsorships_reached)
                )
            line["result"] = " · ".join(results)
            if project.number_sponsorships_goal:
                line["progress"] = min(
                    100,
                    round(
                        100
                        * project.number_sponsorships_reached
                        / project.number_sponsorships_goal
                    ),
                )
            elif project.product_number_goal:
                line["progress"] = min(
                    100,
                    round(
                        100
                        * project.product_number_reached
                        / project.product_number_goal
                    ),
                )
            upcoming = project.state == "active"
            lines.append(
                self._involvement_status(line, upcoming, states.get(project.state, ""))
            )
        return lines

    def _involvement_training_lines(self, now):
        """Trainings of an advocate (partner_compassion)."""
        advocate = self.advocate_details_id
        if not advocate:
            return []
        lines = []
        for training in advocate.formation_ids.sorted("start", reverse=True)[
            :INVOLVEMENT_ACTIVITY_LIMIT
        ]:
            line = self._involvement_line(
                f"training-{training.id}",
                "training",
                "fa-graduation-cap",
                format_date(self.env, training.start),
                training.name or "",
                _("Attendee"),
                "participant",
                {"res_model": "calendar.event", "res_id": training.id},
            )
            line["sort"] = fields.Datetime.to_string(training.start)
            lines.append(self._involvement_status(line, training.start >= now))
        return lines

    def _involvement_zoom(self):
        """The last Zoom session attended (partner_communication_switzerland,
        not a dependency). Every new sponsor is invited: only an attended
        session says something."""
        if "res.partner.zoom.attendee" not in self.env:
            return False
        attendee = self.env["res.partner.zoom.attendee"].search(
            [("partner_id", "=", self.id), ("state", "=", "attended")],
            order="id desc",
            limit=1,
        )
        if not attendee:
            return False
        return {
            "id": attendee.id,
            "date": format_date(self.env, attendee.zoom_session_id.date_start),
        }

    def _involvement_origins(self):
        """Sponsorships brought, by origin: the raw data of the soft giving
        (roadmap D4.5), without deciding the credit."""
        groups = (
            self.env["recurring.contract"]
            .sudo()
            ._read_group(
                self._brought_sponsorship_domain(),
                groupby=["origin_id"],
                aggregates=["__count"],
                order="__count desc",
            )
        )
        total = sum(count for _origin, count in groups)
        if not total:
            return False
        origins = [
            {"name": origin.display_name or _("No origin"), "count": count}
            for origin, count in groups[:INVOLVEMENT_ORIGINS_SHOWN]
        ]
        other = sum(count for _origin, count in groups[INVOLVEMENT_ORIGINS_SHOWN:])
        if other:
            origins.append({"name": _("Other"), "count": other})
        for origin in origins:
            origin["share"] = round(100 * origin["count"] / total)
        return {"total": total, "origins": origins}

    ##########################################################################
    #                    RELATIONSHIP (OPPORTUNITIES)                        #
    ##########################################################################
    # The opportunities are the pipeline of the church relationship managers
    # (stages such as "Call 2027", "Meetings held 2026"), seldom an expected
    # amount: they live in this context, not in the donations one.

    def _involvement_open_leads(self):
        """Open opportunities of the partner and of its contacts, the last
        changed first. False if the user may not read them.

        Open means not archived (lost): the probability and the won stages
        say nothing here. Many opportunities stay at 100 % in a stage that is
        not won ("Scheduled Events"), and a won stage serves as a working
        column ("Youth Groups CH-D")."""
        lead_obj = self.env["crm.lead"]
        if not lead_obj.has_access("read"):
            return False
        return lead_obj.search(
            [("partner_id", "child_of", self.id), ("type", "=", "opportunity")],
            order="write_date desc, id desc",
        )

    def _involvement_relationship(self):
        leads = self._involvement_open_leads()
        if leads is False:
            return {"no_access": True}
        if not leads:
            return {"count": 0}
        lead = leads[0]
        steps = self._involvement_next_steps(lead)
        events = (
            lead.event_ids.sorted("start_date", reverse=True)
            if "event_ids" in lead._fields
            else []
        )
        now = fields.Datetime.now()
        return {
            "count": len(leads),
            "id": lead.id,
            "name": lead.name or "",
            "stage": lead.stage_id.name or "",
            "user": lead.user_id.name or "",
            "team": lead.team_id.name or "",
            "since": format_date(self.env, lead.create_date),
            "next": steps[:2],
            "events": [
                {
                    "id": event.id,
                    "name": event.name or "",
                    "date": format_date(self.env, event.start_date),
                    "result": _("%s planned", event.planned_sponsorships)
                    if event.end_date >= now
                    else _("%s won", event.won_sponsorships),
                }
                for event in events[:3]
            ],
        }

    def _involvement_next_steps(self, lead):
        """Planned activities and scheduled calls of an opportunity, the
        soonest first."""
        steps = [
            {
                "key": f"activity-{activity.id}",
                "name": activity.summary or activity.activity_type_id.name or "",
                "type": activity.activity_type_id.name or "",
                "date": format_date(self.env, activity.date_deadline),
                "sort": fields.Date.to_string(activity.date_deadline),
                "state": activity.state,
            }
            for activity in lead.activity_ids
        ]
        for call in self._history_scheduled_calls(lead):
            steps.append(
                {
                    "key": f"call-{call.id}",
                    "name": call.name or "",
                    "type": _("Call"),
                    "date": format_date(self.env, call.date),
                    "sort": fields.Datetime.to_string(call.date),
                    "state": self._history_call_state(call),
                }
            )
        return sorted(steps, key=lambda step: step["sort"])

    ##########################################################################
    #                               NETWORK                                  #
    ##########################################################################

    def _involvement_network(self):
        """The church of a person, and the relations grouped by influence."""
        church = self.church_id
        relations = {"strong": [], "weak": []}
        for relation in self.relation_all_ids:
            relations["strong" if relation.influence == "strong" else "weak"].append(
                {
                    "id": relation.id,
                    "type": relation.type_selection_id.display_name or "",
                    "other_id": relation.other_partner_id.id,
                    "other": relation.other_partner_id.display_name or "",
                    "since": format_date(self.env, relation.date_start)
                    if relation.date_start
                    else "",
                }
            )
        return {
            "church": {
                "id": church.id,
                "name": church.display_name,
                "members": church.church_member_count,
            }
            if church
            else False,
            "strong": relations["strong"],
            "weak": relations["weak"],
        }

    def _involvement_people(self):
        """People to know at a company: the persons with a strong relation
        (pastor, director, board member), then for a church its engaged
        members (advocates not inactive)."""
        if not self.is_company:
            return False
        leaders = [
            {
                "id": relation.other_partner_id.id,
                "name": relation.other_partner_id.name or "",
                "role": relation.type_selection_id.display_name or "",
                "since": format_date(self.env, relation.date_start)
                if relation.date_start
                else "",
            }
            for relation in self.relation_all_ids
            if relation.influence == "strong"
        ]
        engaged = []
        if self.partner_kind == "church":
            states = dict(
                self.env["advocate.details"]
                ._fields["state"]
                ._description_selection(self.env)
            )
            advocates = (
                self._get_counted_church_members()
                .mapped("advocate_details_id")
                .filtered(lambda a: a.state in ENGAGED_ADVOCATE_STATES)
            )
            # The church engagements first, then the active ones
            church_first = advocates.sorted(
                lambda a: (
                    not (a.engaged_church_advocate or a.engaged_church_presentation),
                    a.state != "active",
                    a.partner_id.name or "",
                )
            )
            engaged = [
                {
                    "id": advocate.partner_id.id,
                    "name": advocate.partner_id.name or "",
                    "role": " · ".join(
                        part
                        for part in (
                            ", ".join(advocate.engagement_ids[:2].mapped("name")),
                            states.get(advocate.state, ""),
                        )
                        if part
                    ),
                }
                for advocate in church_first
            ]
        return {
            "leaders": leaders[:INVOLVEMENT_PEOPLE_SHOWN],
            "more_leaders": max(len(leaders) - INVOLVEMENT_PEOPLE_SHOWN, 0),
            "engaged": engaged[:INVOLVEMENT_PEOPLE_SHOWN],
            "more_engaged": max(len(engaged) - INVOLVEMENT_PEOPLE_SHOWN, 0),
        }

    @api.depends(
        "member_ids.partner_kind", "member_ids.child_ids", "member_ids.child_ids.type"
    )
    def _compute_church_member_count(self):
        return super()._compute_church_member_count()

    def _get_counted_church_members(self):
        """A supporter group with members does not count: its members count,
        each one with the church set on itself. A group without members
        counts as one."""
        return (
            super()
            ._get_counted_church_members()
            .filtered(
                lambda p: p.partner_kind != "supporter_group"
                or not p.child_ids.filtered(lambda c: c.type == "contact")
            )
        )

    def _involvement_members(self):
        """Members of a church by what they give: sponsors (an active
        sponsorship, as payer or correspondent), donors of the last 12 months
        without sponsorship, and the others. A member of a supporter group
        gives through the group: its sponsorships and gifts are the group's."""
        members = self._get_counted_church_members()
        if self.partner_kind != "church" or not members:
            return False

        def giver(member):
            parent = member.parent_id
            return parent if parent.partner_kind == "supporter_group" else member

        givers = {member: member | giver(member) for member in members}
        partners = self.browse().union(*givers.values())
        contracts = (
            self.env["recurring.contract"]
            .sudo()
            .search(
                [
                    "|",
                    ("partner_id", "in", partners.ids),
                    ("correspondent_id", "in", partners.ids),
                    ("state", "in", ACTIVE_SPONSORSHIP_STATES),
                    ("type", "in", SPONSORSHIP_TYPES),
                ]
            )
        )
        paying = contracts.mapped("partner_id") | contracts.mapped("correspondent_id")
        sponsors = members.filtered(lambda m: givers[m] & paying)
        donors = self.browse()
        try:
            others = members - sponsors
            other_givers = self.browse().union(*[givers[m] for m in others])
            groups = self.env["account.move.line"]._read_group(
                [
                    ("partner_id", "in", other_givers.ids),
                    ("account_id.account_type", "=", "income"),
                    ("parent_state", "=", "posted"),
                    (
                        "date",
                        ">=",
                        fields.Date.context_today(self) - relativedelta(years=1),
                    ),
                ],
                groupby=["partner_id"],
            )
            giving = self.browse([partner.id for (partner,) in groups])
            donors = others.filtered(lambda m: givers[m] & giving)
        except AccessError:
            donors = False
        return {
            "total": len(members),
            "sponsors": len(sponsors),
            "donors": len(donors) if donors is not False else False,
            "others": len(members) - len(sponsors) - len(donors or []),
            "children": len(contracts.filtered("child_id").mapped("child_id")),
        }

    ##########################################################################
    #                               ACTIONS                                  #
    ##########################################################################

    def action_view_involvement_events(self):
        """Compassion events of the partner: at its place (venue), as staff,
        or registered through their website event. Replaces open_events of
        crm_compassion, which only lists the events at its place."""
        self.ensure_one()
        domain = [
            "|",
            ("partner_id", "child_of", self.id),
            ("staff_ids", "=", self.id),
        ]
        if "event.registration" in self.env:
            registered = (
                self.env["event.registration"]
                .search([("partner_id", "=", self.id), ("state", "!=", "cancel")])
                .mapped("event_id.compassion_event_id")
            )
            if registered:
                domain = ["|", ("id", "in", registered.ids), *domain]
        return {
            "type": "ir.actions.act_window",
            "name": _("Events of %s", self.name),
            "res_model": "crm.event.compassion",
            "view_mode": "list,form",
            "domain": domain,
            "target": "current",
        }

    def action_view_brought_sponsorships(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Sponsorships brought by %s", self.name),
            "res_model": "recurring.contract",
            "view_mode": "list,form",
            "domain": self._brought_sponsorship_domain(),
            "context": {"group_by": "origin_id"},
            "target": "current",
        }

    def action_view_raised_as_ambassador(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Raised as ambassador by %s", self.name),
            "res_model": "account.move.line",
            "view_mode": "list,form",
            "views": [
                (self.env.ref("account.view_move_line_tree").id, "list"),
                (False, "form"),
            ],
            "domain": self._raised_as_ambassador_domain(),
            "target": "current",
        }

    def action_view_translated_letters(self):
        self.ensure_one()
        translator = self._involvement_translator_user()
        if not translator:
            return False
        return translator.open_translated_letters()

    def action_view_opportunities(self):
        """Open opportunities of the partner and of its contacts."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Opportunities of %s", self.name),
            "res_model": "crm.lead",
            "view_mode": "list,kanban,form",
            "domain": [
                ("partner_id", "child_of", self.id),
                ("type", "=", "opportunity"),
            ],
            "context": {
                "default_partner_id": self.id,
                "default_type": "opportunity",
            },
            "target": "current",
        }

    def action_new_opportunity(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("New opportunity"),
            "res_model": "crm.lead",
            "view_mode": "form",
            "views": [(False, "form")],
            "context": {
                "default_partner_id": self.id,
                "default_type": "opportunity",
            },
            "target": "current",
        }

    def action_new_advocate(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("New advocate"),
            "res_model": "advocate.details",
            "view_mode": "form",
            "views": [(False, "form")],
            "context": {"default_partner_id": self.id},
            "target": "current",
        }

    def action_child_protection(self):
        """The child protection documents in a dialog. The criminal record is
        restricted to its group on the field and in the view."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Child protection"),
            "res_model": "res.partner",
            "res_id": self.id,
            "view_mode": "form",
            "views": [
                (
                    self.env.ref(
                        "partner_supporter_group_switzerland."
                        "view_partner_child_protection_form"
                    ).id,
                    "form",
                )
            ],
            "target": "new",
        }

    def action_set_church(self):
        """The church of a person, in a dialog opened from the network card."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Church"),
            "res_model": "res.partner",
            "res_id": self.id,
            "view_mode": "form",
            "views": [
                (
                    self.env.ref(
                        "partner_supporter_group_switzerland.view_partner_church_form"
                    ).id,
                    "form",
                )
            ],
            "target": "new",
        }

    ##########################################################################
    #                    HISTORY: PLANNED ACTIVITIES                         #
    ##########################################################################

    def _history_scheduled_calls(self, leads=None):
        """Open phone calls (crm_phonecall) of the partner, or of the given
        opportunities only, dated in the last months or later."""
        call_obj = self.env["crm.phonecall"]
        if not call_obj.has_access("read"):
            return call_obj
        since = fields.Datetime.now() - relativedelta(months=HISTORY_CALL_MONTHS)
        if leads is None:
            leads = self._involvement_open_leads() or self.env["crm.lead"]
            target = [
                "|",
                ("partner_id", "in", (self | self._get_email_aliases()).ids),
                ("opportunity_id", "in", leads.ids),
            ]
        else:
            target = [("opportunity_id", "in", leads.ids)]
        return call_obj.search(
            [("state", "=", "open"), ("date", ">=", since), *target],
            order="date, id",
        )

    def _history_call_state(self, call):
        """State of a call as the one of an activity: overdue, today or
        planned."""
        day = fields.Datetime.context_timestamp(self, call.date).date()
        today = fields.Date.context_today(self)
        if day < today:
            return "overdue"
        return "today" if day == today else "planned"
