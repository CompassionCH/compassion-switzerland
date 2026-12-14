#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models

INFLUENCE = [
    ("strong", "Is part of"),
    ("weak", "Has a relation with"),
]


class ResPartnerRelationType(models.Model):
    _inherit = "res.partner.relation.type"

    influence = fields.Selection(
        INFLUENCE,
        required=True,
        default="weak",
        help="Is part of: strong influence, can carry soft credit. "
        "Has a relation with: weak influence, only shown.",
    )


class ResPartnerRelationAll(models.Model):
    _inherit = "res.partner.relation.all"

    influence = fields.Selection(related="type_id.influence")
