##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo import api, fields, models


class RecurringContract(models.Model):
    _inherit = "recurring.contract"

    # Searchable link to the letters, used by the follow-up automation rules
    # (data/letter_followup_rules.xml) to find sponsorships without a child letter.
    correspondence_ids = fields.One2many(
        "correspondence", "sponsorship_id", string="Letters", readonly=True
    )
    # Stored, so that a time-based automation rule can count from it.
    last_child_letter_date = fields.Date(
        "Last child letter or start",
        compute="_compute_last_child_letter_date",
        store=True,
        help="Date of the last letter from the child that reached the sponsor "
        "(state 'Published to Global Partner'), or the sponsorship start date "
        "when no letter has reached the sponsor yet.",
    )

    @api.depends(
        "start_date",
        "correspondence_ids.direction",
        "correspondence_ids.state",
        "correspondence_ids.status_date",
    )
    def _compute_last_child_letter_date(self):
        for sponsorship in self:
            dates = sponsorship.correspondence_ids.filtered(
                lambda letter: letter.direction == "Beneficiary To Supporter"
                and letter.state == "Published to Global Partner"
            ).mapped("status_date")
            last_date = max(dates) if dates else sponsorship.start_date
            sponsorship.last_child_letter_date = last_date and last_date.date()
