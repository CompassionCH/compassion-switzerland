##############################################################################
#
#    Copyright (C) 2017 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#    @author: Emanuel Cino <ecino@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo import api, models


class SubSponsorshipWizard(models.TransientModel):
    _inherit = "sds.subsponsorship.wizard"

    def create_subsponsorship(self):
        res = super().create_subsponsorship()
        if self.child_id:
            # In this case the sponsorship is already made
            # we generate the departure letter.
            sponsorship_id = self.env.context.get("active_id")
            sponsorship = self.env["recurring.contract"].browse(sponsorship_id)
            res = self.send_sub_communication(sponsorship) or res
        return res

    def no_sub(self):
        """No SUB for the sponsorship."""
        res = super().no_sub()
        sponsorship_id = self.env.context.get("active_id")
        contract = self.env["recurring.contract"].browse(sponsorship_id)
        res = self.send_sub_communication(contract) or res
        return res

    @api.model
    def send_sub_communication(self, sponsorship):
        """
        Selects and send the correct communication after making sub sponsorship
        :param sponsorship: recurring.contract record
        :return: Action for opening generated communication or False if no
                 communication was generated
        """
        config = False
        res = False
        communications = self.env["partner.communication.job"]
        if sponsorship.state != "active":
            # Make sure new child has all info
            sponsorship.sub_sponsorship_id.child_id.with_context(
                queue_job__no_delay=True
            ).get_infos()
            # Generate depart letter
            child = sponsorship.child_id
            lifecycle = child.lifecycle_ids and child.lifecycle_ids[0]
            lifecycle_type = lifecycle and lifecycle.type or "Unplanned Exit"
            certificate = self.env.ref(
                "partner_communication_switzerland.sponsorship_certificate"
            )
            if lifecycle_type == "Planned Exit":
                config = self.env.ref(
                    "partner_communication_compassion.lifecycle_child_planned_exit"
                )
                # Send also the sponsorship certificate
                communications += sponsorship.send_communication(certificate, both=True)
            elif lifecycle_type == "Unplanned Exit":
                config = self.env.ref(
                    "partner_communication_compassion.lifecycle_child_unplanned_exit"
                )
                # Send also the sponsorship certificate
                communications += sponsorship.send_communication(certificate, both=True)
                if lifecycle and lifecycle.request_reason == "deceased":
                    sponsorship = sponsorship.with_context(default_need_call=True)
        else:
            # In case of No SUB, the contract can still be active.
            # Contract is active -> generate no sub confirmation
            config = self.env.ref("partner_communication_switzerland.planned_no_sub")

        if config:
            communications += sponsorship.send_communication(config, both=True)
        if communications:
            res = {
                "name": communications[0].subject,
                "type": "ir.actions.act_window",
                "view_type": "form",
                "view_mode": "list,form",
                "res_model": "partner.communication.job",
                "domain": [("id", "in", communications.ids)],
                "target": "current",
                "context": self.env.context,
            }
        return res
