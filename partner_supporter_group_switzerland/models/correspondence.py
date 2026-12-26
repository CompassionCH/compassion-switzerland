#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class Correspondence(models.Model):
    """The partner form reads the letters of a partner and of a sponsorship
    each time it opens: without these indexes, each read scans all the
    letters."""

    _inherit = "correspondence"

    partner_id = fields.Many2one(index=True)
    sponsorship_id = fields.Many2one(index=True)
