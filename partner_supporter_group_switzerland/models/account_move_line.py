#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class AccountMoveLine(models.Model):
    """The currency of a gift to a child is the one of its invoice, read each
    time a gift shows: without this index, each read scans all the accounting
    lines. Few lines have a gift, so only those are in the index."""

    _inherit = "account.move.line"

    gift_id = fields.Many2one(index="btree_not_null")
