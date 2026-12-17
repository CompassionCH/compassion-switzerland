#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class RecurringContract(models.Model):
    _inherit = "recurring.contract"

    # The involvement context counts the sponsorships each partner brought
    # (crm_compassion): without an index, every count reads all the contracts.
    ambassador_id = fields.Many2one(index=True)
