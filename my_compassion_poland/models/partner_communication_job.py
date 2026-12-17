import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class PartnerCommunicationJob(models.Model):
    _inherit = "partner.communication.job"

    @api.model_create_multi
    def create(self, vals_list):
        """The Polish office sends only the communications that have a Polish text:
        the other rules of the database are written for another office."""
        return super().create(
            [vals for vals in vals_list if self._my2_prepare_for_office(vals)]
        )

    @api.model
    def _my2_prepare_for_office(self, vals):
        """Adapt the values of a communication of the Polish office.

        :return: False when the office does not send it
        """
        config = self.env["partner.communication.config"].browse(vals.get("config_id"))
        partner = self.env["res.partner"].browse(vals.get("partner_id"))
        if not self._my2_is_for_poland(config, partner, vals.get("object_ids")):
            return True
        if not config._my2_has_polish_text():
            _logger.info(
                "Communication rule %s has no Polish text: nothing is created for"
                " partner %s of the Polish office.",
                config.id,
                partner.id,
            )
            return False
        # The calls are for the staff of the other office.
        vals["need_call"] = False
        # The texts in the other languages are those of the other office: staff
        # decide, except for the emails of the account.
        if partner.lang != "pl_PL" and not config._my2_is_account_email():
            vals["auto_send"] = False
        return True

    @api.model
    def _my2_is_for_poland(self, config, partner, object_ids):
        """Whether a communication comes from the Polish office: the one of the
        records it is about, else the one of the contact."""
        if isinstance(object_ids, int):
            object_ids = [object_ids]
        elif isinstance(object_ids, str):
            object_ids = [
                int(i) for i in object_ids.strip("[]").split(",") if i.strip()
            ]
        model = config.sudo().model_id.model
        company = self.env["res.company"]
        if object_ids and model in self.env and model != "res.partner":
            records = self.env[model].sudo().browse(object_ids).exists()
            if model == "correspondence":
                records = records.sponsorship_id
            if "company_id" in records._fields:
                company = records.company_id
        return (company or partner._my2_office())._my2_is_polish()
