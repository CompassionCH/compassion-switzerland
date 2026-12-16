# Copyright 2026 Compassion CH
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import models


class IrCron(models.Model):
    _inherit = "ir.cron"

    def action_open_monitor_logs(self):
        # ir.cron delegates its fields (not its methods) to ir.actions.server
        return self.ir_actions_server_id.action_open_monitor_logs()
