#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class MailingContact(models.Model):
    """The partner form reads the subscriptions of a partner each time it opens:
    without this index, each read scans all the mailing contacts."""

    _inherit = "mailing.contact"

    partner_id = fields.Many2one(index="btree_not_null")
