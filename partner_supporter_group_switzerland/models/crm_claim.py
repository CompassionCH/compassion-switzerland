#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class CrmClaim(models.Model):
    """The partner form reads the requests of a partner each time it opens:
    without this index, each read scans all the requests."""

    _inherit = "crm.claim"

    partner_id = fields.Many2one(index="btree_not_null")
