from odoo import api, models


class GenerateCommunicationWizard(models.TransientModel):
    _inherit = "partner.communication.generate.wizard"

    @api.model
    def _finish_communication(self, communication, force_language=False):
        """The wizard completes what it created, also for the Polish office when
        it is used by staff of the other one."""
        if communication.sudo().company_id._my2_is_polish():
            communication = communication.sudo()
        return super()._finish_communication(communication, force_language)
