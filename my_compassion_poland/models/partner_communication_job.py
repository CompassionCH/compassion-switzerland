import logging

from odoo import _, api, models
from odoo.exceptions import UserError
from odoo.tools import html2plaintext

_logger = logging.getLogger(__name__)

# What staff of another office decide about a communication of the Polish one.
STAFF_VALUES = {
    "auto_send",
    "config_id",
    "need_call",
    "object_ids",
    "partner_id",
    "send_mode",
}


class PartnerCommunicationJob(models.Model):
    """The Polish office sends only the communications that have a Polish text:
    the other rules of the database are written for another office."""

    _inherit = "partner.communication.job"

    @api.model_create_multi
    def create(self, vals_list):
        polish_companies = self.env["res.company"].sudo()._my2_polish_companies()
        if not polish_companies:
            return super().create(vals_list)
        polish_vals, other_vals = [], []
        for vals in vals_list:
            polish, other = self._my2_split_by_office(vals)
            if other:
                other_vals.append(other)
            if polish and self._my2_prepare_polish_vals(polish):
                polish_vals.append(polish)
        jobs = self.browse()
        # A pending communication only takes the objects of its own office.
        if other_vals:
            author = self._my2_with_search("not in", polish_companies)
            jobs |= super(PartnerCommunicationJob, author).create(other_vals)
        if polish_vals:
            author = self._my2_polish_author(polish_vals, polish_companies)
            jobs |= super(PartnerCommunicationJob, author).create(polish_vals)
        return jobs.with_env(self.env)

    def _my2_with_search(self, operator, polish_companies):
        search = self.env.context.get("same_job_search", [])
        office = [("company_id", operator, polish_companies.ids)]
        return self.with_context(same_job_search=search + office)

    def _my2_polish_author(self, vals_list, polish_companies):
        """Who creates the communications of the Polish office.

        Staff who work in the other office only may write to a Polish contact, for
        example in a batch: the communication still belongs to the Polish office,
        which they cannot access. They get that right for a new communication about
        records they can read, and nothing else: no other value, no option of the
        caller, no change to a communication of the Polish office that waits."""
        if self.env.su or polish_companies <= self.env.companies:
            return self._my2_with_search("in", polish_companies)
        for vals in vals_list:
            # Without records, Odoo takes the id of the contact as theirs: right for
            # a rule about the contact, any record for another one.
            named = vals.get("object_ids") or self._my2_objects(vals)._name == (
                "res.partner"
            )
            if vals.keys() - STAFF_VALUES or not named:
                return self._my2_with_search("in", polish_companies)
        self.browse().check_access("create")
        for vals in vals_list:
            self.env["res.partner"].browse(vals.get("partner_id")).check_access("read")
            self._my2_objects(vals).check_access("read")
        context = {
            key: value
            for key, value in self.env.context.items()
            if key in ("allowed_company_ids", "lang", "skip_interaction_fetch", "tz")
        }
        context["same_job_search"] = [("id", "=", False)]
        # Replaced, not extended: the other keys of the caller would act in sudo.
        return self.with_context(context).sudo()  # pylint: disable=context-overridden

    def web_save(self, vals, specification, next_id=None):
        """Staff who prepare a communication by hand are told why there is none."""
        config = self.env["partner.communication.config"].browse(vals.get("config_id"))
        if not self and config and not config._my2_has_polish_text():
            polish, other = self._my2_split_by_office(vals)
            if polish and not other:
                raise UserError(self._my2_no_polish_text_message())
        return super().web_save(vals, specification, next_id=next_id)

    def write(self, vals):
        if not {"auto_send", "need_call", "config_id"} & vals.keys():
            return super().write(vals)
        polish = self.filtered(lambda job: job.company_id._my2_is_polish())
        for job in polish:
            config = job.config_id.browse(vals.get("config_id") or job.config_id.id)
            job_vals = dict(vals, need_call=False)
            if config._my2_waits_for_staff(job.partner_id):
                job_vals["auto_send"] = False
            super(PartnerCommunicationJob, job).write(job_vals)
        return super(PartnerCommunicationJob, self - polish).write(vals)

    def send(self):
        refused, reason = self.browse(), False
        for job in self.filtered(lambda job: job.state == "pending"):
            job_reason = job._my2_polish_refusal()
            if job_reason:
                _logger.warning("Communication %s not sent: %s", job.id, job_reason)
                refused, reason = refused | job, job_reason
        if refused and refused == self:
            raise UserError(reason)
        return super(PartnerCommunicationJob, self - refused).send()

    def _my2_polish_refusal(self):
        """Why the Polish office does not send the communication, or False.

        The text was stored when the communication was prepared: the one of a
        template translated since then is still in the other language."""
        self.ensure_one()
        translated = self.config_id._my2_has_polish_text()
        if translated and self.partner_id.lang != "pl_PL":
            return False
        for_polish_office = self._my2_split_by_office(
            {
                "partner_id": self.partner_id.id,
                "config_id": self.config_id.id,
                "object_ids": self.object_ids,
            }
        )[0]
        if not for_polish_office:
            return False
        if not translated:
            return self._my2_no_polish_text_message()
        if self.config_id._my2_is_free_text() or not self.email_template_id:
            # Staff wrote it.
            return False
        language = self.env["langdetect"].detect_language(
            html2plaintext(self.body_html or "")
        )
        if language and language.lang_id.code != "pl_PL":
            return _(
                "The text of this communication is not in Polish, so it cannot be"
                " sent to a contact registered in Polish. Refresh its text, or"
                " write it in Polish."
            )
        return False

    @api.model
    def _my2_no_polish_text_message(self):
        return _(
            "This communication has no Polish text, so it cannot be sent to a"
            " contact of the Polish office. Translate its template into"
            " Polish, or cancel it."
        )

    @api.model
    def _my2_split_by_office(self, vals):
        """Split the values of a communication between the Polish office and the
        others: from the company of the records it is about, else from the ties of
        the contact.

        :return: (values for the Polish office or None, values for the others or
            None)
        """
        partner = self.env["res.partner"].browse(vals.get("partner_id"))
        objects = self._my2_objects(vals)
        polish_ids, other_ids = [], []
        if objects._name not in ("res.partner", "res.users"):
            for record in objects.sudo():
                is_letter = record._name == "correspondence"
                owner = record.sponsorship_id if is_letter else record
                if "company_id" in owner._fields and owner.company_id:
                    is_polish = owner.company_id._my2_is_polish()
                    (polish_ids if is_polish else other_ids).append(record.id)
        if polish_ids and other_ids:
            return {**vals, "object_ids": polish_ids}, {**vals, "object_ids": other_ids}
        if polish_ids or (not other_ids and partner and partner._my2_polish_office()):
            return dict(vals), None
        return None, dict(vals)

    @api.model
    def _my2_objects(self, vals):
        """The records a communication is about, without those deleted since."""
        config = self.env["partner.communication.config"].browse(vals.get("config_id"))
        object_ids = vals.get("object_ids") or []
        if isinstance(object_ids, str):
            object_ids = [
                int(i) for i in object_ids.strip("[]").split(",") if i.strip()
            ]
        elif isinstance(object_ids, int):
            object_ids = [object_ids]
        model = config.sudo().model_id.model
        if model not in self.env:
            return self.env["res.partner"]
        return self.env[model].browse(object_ids).exists()

    @api.model
    def _my2_prepare_polish_vals(self, vals):
        """Adapt the values of a communication of the Polish office.
        :return: False when the office does not send it
        """
        config = self.env["partner.communication.config"].browse(vals.get("config_id"))
        partner = self.env["res.partner"].browse(vals.get("partner_id"))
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
        if config._my2_waits_for_staff(partner):
            vals["auto_send"] = False
        return True

    def _compute_company(self):
        """A communication about the contact, such as a password reset, belongs
        to the Polish office when it is their only one, whoever creates it."""
        res = super()._compute_company()
        if not self.env["res.company"].sudo()._my2_polish_companies():
            return res
        for job in self:
            # The company of the records or of the contact is already right.
            if job.partner_id.company_id or job.company_id._my2_is_polish():
                continue
            polish, _other = self._my2_split_by_office(
                {
                    "partner_id": job.partner_id.id,
                    "config_id": job.config_id.id,
                    "object_ids": job.object_ids,
                }
            )
            office = polish and job.partner_id._my2_polish_office()
            if office:
                job.company_id = office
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
