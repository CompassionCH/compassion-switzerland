import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class PartnerCommunicationJob(models.Model):
    _inherit = "partner.communication.job"

    @api.model_create_multi
    def create(self, vals_list):
        """The Polish office sends only the communications that have a Polish
        text: the other rules of the database are written for another office.

        A contact of the Polish office who is not registered in Polish would get
        the text of another office: staff send it. An email that answers what the
        contact just did, such as a password reset, asks for its sending and
        leaves at once."""
        kept = []
        for vals in vals_list:
            config = self.env["partner.communication.config"].browse(
                vals.get("config_id")
            )
            partner = self.env["res.partner"].browse(vals.get("partner_id"))
            if self._my2_is_for_polish_office(partner, config, vals.get("object_ids")):
                if not config._my2_has_polish_text():
                    _logger.info(
                        "Communication rule %s has no Polish text: nothing is created"
                        " for partner %s of the Polish office.",
                        config.id,
                        partner.id,
                    )
                    continue
                if (
                    config.email_template_id
                    and partner.lang != "pl_PL"
                    and "auto_send" not in vals
                    and "default_auto_send" not in self.env.context
                ):
                    vals = {**vals, "auto_send": False}
                # The calls are for the staff of the other office.
                vals = {**vals, "need_call": False}
            kept.append(vals)
        if not kept:
            return self.browse()
        return super().create(kept)

    @api.model
    def _my2_is_for_polish_office(self, partner, config, object_ids):
        """Whether the Polish office is in charge of a communication: from the
        company of the records it is about, else from the ties of the contact."""
        if isinstance(object_ids, str):
            object_ids = [int(i) for i in object_ids.split(",") if i.strip()]
        elif isinstance(object_ids, int):
            object_ids = [object_ids]
        model = config.sudo().model_id.model
        if object_ids and model in self.env and model != "res.partner":
            records = self.env[model].sudo().browse(object_ids).exists()
            if model == "correspondence":
                records = records.sponsorship_id
            if "company_id" in records._fields and records.company_id:
                return all(c._my2_is_polish() for c in records.company_id)
        return bool(partner and partner._my2_polish_office())

    def _compute_company(self):
        """A communication about the contact, such as a password reset, belongs
        to the Polish office when it is their only one, whoever creates it."""
        res = super()._compute_company()
        for job in self:
            if not job.company_id._my2_is_polish() and not job.partner_id.company_id:
                records = job.sudo().get_objects() if job.object_ids else None
                if (
                    not records
                    or "company_id" not in records._fields
                    or (records._name == "res.partner")
                ):
                    job.company_id = job.partner_id._my2_polish_office() or (
                        job.company_id
                    )
        return res

    def _compute_content(self):
        """The text of the Polish office has its signature."""
        polish = self.filtered(lambda job: job.company_id._my2_is_polish())
        for company in polish.company_id:
            jobs = polish.filtered(lambda job, co=company: job.company_id == co)
            super(
                PartnerCommunicationJob,
                jobs.with_context(my2_signature_company=company.id),
            )._compute_content()
        return super(PartnerCommunicationJob, self - polish)._compute_content()

    def _my2_invitation_company(self):
        """The Polish company of the sponsorships the invitation is about.

        The company of the communication is the one of the contact when the
        contact has one, and staff may have assigned it to the other office."""
        self.ensure_one()
        companies = (
            self.env["recurring.contract"]
            .sudo()
            .search([("partner_id", "=", self.partner_id.id)])
            .company_id.filtered(lambda company: company._my2_is_polish())
        )
        return companies[:1] or self.company_id

    def _set_company_sender(self):
        res = super()._set_company_sender()
        config = self.env.ref(
            "my_compassion_poland.config_portal_invitation", raise_if_not_found=False
        )
        for job in self.filtered(lambda j: config and j.config_id == config):
            company = job._my2_invitation_company()
            if company.email:
                job.email_from = company.email_formatted
                job.reply_to = company.email
        return res
