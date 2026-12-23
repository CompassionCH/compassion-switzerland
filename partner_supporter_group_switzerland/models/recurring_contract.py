#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class RecurringContract(models.Model):
    """Index on the ambassador: the involvement context counts the sponsorships
    each partner brought (crm_compassion), and would read all the contracts."""

    _inherit = "recurring.contract"

    ambassador_id = fields.Many2one(index=True)
