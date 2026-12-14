#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import format_amount, format_date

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
        lines = line_obj.search(
            self._donation_domain(), order="date desc, id desc", limit=LIST_LIMIT
        )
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
