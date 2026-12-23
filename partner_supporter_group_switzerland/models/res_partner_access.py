#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Rights of the user on the data of the partner form by context.

PART_SOURCES: the model that names a part refused as a whole, for the parts that a
record rule or a linked record can refuse although their model is readable.

CONTEXT_SOURCES: the models each context reads, besides the partner. The ones the
user may not read are named in a note of the form: a missing donation must never
look like a partner who gave nothing."""

from odoo import _, api, models
from odoo.exceptions import AccessError

CONTEXT_SOURCES = {
    "overview": (
        "recurring.contract",
        "compassion.child",
        "correspondence",
        "account.move.line",
        "child.disaster.impact",
        "crm.claim",
        "partner.communication.job",
        "mailing.list",
        "survey.user_input",
        "crm.event.compassion",
        "crm.lead",
        "translation.user",
    ),
    "sponsorship": (
        "recurring.contract",
        "compassion.child",
        "correspondence",
        "sponsorship.gift",
        "account.move.line",
    ),
    "donations": (
        "account.move.line",
        "recurring.contract",
        "partner.communication.job",
        "crm.lead",
    ),
    "followup": (
        "crm.claim",
        "partner.communication.job",
        "mailing.trace",
        "mailing.list",
        "survey.user_input",
    ),
    "involvement": (
        "crm.lead",
        "crm.event.compassion",
        "event.registration.task.rel",
        "recurring.contract",
        "account.move.line",
        "translation.user",
        "res.partner.zoom.attendee",
    ),
    "history": ("crm.lead", "crm.phonecall"),
}

PART_SOURCES = {
    "sponsorship": "recurring.contract",
    "programmes": "recurring.contract",
    "former": "recurring.contract",
    "leaving": "recurring.contract",
    "origins": "recurring.contract",
    "children": "compassion.child",
    "letters": "correspondence",
    "gifts": "sponsorship.gift",
    "donations": "account.move.line",
    "payment": "account.move.line",
    "invoices": "account.move.line",
    "around": "account.move.line",
    "relationship": "crm.lead",
    "requests": "crm.claim",
    "closed_requests": "crm.claim",
    "communications": "partner.communication.job",
    "mailings": "mailing.trace",
    "unsubscribed": "mailing.list",
    "surveys": "survey.user_input",
    "translator": "translation.user",
    "zoom": "res.partner.zoom.attendee",
}


class ResPartner(models.Model):
    """The contexts read everything with the rights of the user."""

    _inherit = "res.partner"  # pylint: disable=consider-merging-classes-inherited

    @api.model
    def _context_source_labels(self):
        return {
            "recurring.contract": _("Sponsorships"),
            "compassion.child": _("Sponsored children"),
            "correspondence": _("Letters"),
            "sponsorship.gift": _("Gifts to children"),
            "account.move.line": _("Donations and invoices"),
            "child.disaster.impact": _("Disaster alerts"),
            "crm.claim": _("Requests"),
            "crm.lead": _("Opportunities"),
            "crm.phonecall": _("Calls"),
            "crm.event.compassion": _("Events"),
            "event.registration.task.rel": _("Event tasks"),
            "partner.communication.job": _("Communications"),
            "mailing.trace": _("Mailings"),
            "mailing.list": _("Newsletter subscriptions"),
            "survey.user_input": _("Surveys"),
            "translation.user": _("Translation work"),
            "res.partner.zoom.attendee": _("Zoom sessions"),
        }

    @api.model
    def _hidden_sources(self, context_name):
        """What a context leaves out because of the rights of the user: a list of
        labels."""
        sources = CONTEXT_SOURCES[context_name]
        labels = self._context_source_labels()
        hidden = [
            labels[model]
            for model in sources
            if model in self.env and not self.env[model].has_access("read")
        ]
        if (
            "recurring.contract" in sources
            and self.env["recurring.contract"].has_access("read")
            and not self._can_read_childless_contracts()
        ):
            hidden.append(_("Survival sponsorships and regular donations"))
        return hidden

    @api.model
    def _can_read_childless_contracts(self):
        """A record rule of sponsorship_compassion shows the contracts without a
        child only to the accounting. The search leaves them out without an
        error: apply the rules to an example."""
        domain = self.env["ir.rule"]._compute_domain("recurring.contract", "read")
        contract = self.env["recurring.contract"].new(
            {"company_id": self.env.company.id, "child_id": False}
        )
        return bool(contract.filtered_domain(domain or []))

    def _context_parts(self, methods, *args):
        """Read each part of a context on its own, so that a part the user may
        not read doesn't hide the others: {name: data, or {"no_access": True}}.

        :param methods: dict name -> method
        """
        parts = {}
        for name, method in methods.items():
            try:
                parts[name] = method(*args)
            except AccessError:
                parts[name] = {"no_access": True}
        return parts

    @api.model
    def _context_with_hidden(self, context_name, data):
        """Name in the data of a context what the user may not see in it. A record
        rule can also refuse a part whose models are readable."""
        hidden = self._hidden_sources(context_name)
        labels = self._context_source_labels()
        for name, part in data.items():
            if isinstance(part, dict) and part.get("no_access"):
                hidden.append(
                    _("Activities")
                    if name == "activities"
                    else labels.get(PART_SOURCES.get(name), _("Some of the data"))
                )
        if data.get("no_access") and not hidden:
            hidden.append(_("Some of the data"))
        return {**data, "hidden": list(dict.fromkeys(hidden))}

    @api.model
    def _if_readable(self, method, *args, default=False):
        """Result of a method, or the default when the user may not read its data:
        the note of the context says that it is missing."""
        try:
            return method(*args)
        except AccessError:
            return default
