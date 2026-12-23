#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class MailingTrace(models.Model):
    """The follow-up context reads the mailings of a partner: without this
    index, each read scans the statistics of all the mailings."""

    _inherit = "mailing.trace"

    partner_id = fields.Many2one(index="btree_not_null")
