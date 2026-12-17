##############################################################################
#
#    Copyright (C) 2016-2023 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#    @author: Emanuel Cino <ecino@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import base64
import logging
from collections import OrderedDict
from datetime import date, datetime
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import requests
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.pdf import PdfReader, PdfWriter

_logger = logging.getLogger(__name__)


# Characters of the transfer title in the ZBP QR code
ZBP_TITLE_SIZE = 32


class PartnerCommunication(models.Model):
    _inherit = "partner.communication.job"

    event_id = fields.Many2one("crm.event.compassion", "Event", readonly=False)
    ambassador_id = fields.Many2one("res.partner", "Ambassador", readonly=False)
    currency_id = fields.Many2one(
        "res.currency", compute="_compute_currency", readonly=False
    )
    child_country_id = fields.Many2one(
        "res.country",
        "Child country",
        store=True,
        index=True,
        compute="_compute_child_country",
    )
    is_biennial = fields.Boolean(compute="_compute_is_biennial")

    @api.depends("object_ids", "model")
    def _compute_child_country(self):
        for job in self:
            country = self.env["res.country"]
            if job.model == "compassion.child" and job.object_ids:
                first_id = job.object_ids.strip("[]").split(",")[0].strip()
                if first_id.isdigit():
                    child = self.env["compassion.child"].browse(int(first_id)).exists()
                    country = child.field_office_id.country_id
            job.child_country_id = country

    @api.depends("config_id")
    def _compute_is_biennial(self):
        biennial = self.env.ref("partner_communication_compassion.biennial")
        for job in self:
            job.is_biennial = job.config_id == biennial

    def action_download_photos_zip(self):
        """The photos of a biennial in a ZIP, one PDF per child in the print
        format: the pages of the communication's photos PDF, each one found
        by the child code printed on it (T2244). Made again when it has none
        (sent by post) or when it no longer matches the children."""
        if len(self) != 1:
            raise UserError(_("Select one communication to download its photos."))
        if not self.is_biennial:
            raise UserError(_("Only the photos of a new biennial can be downloaded."))
        children = self.get_objects()
        pdf = self.attachment_ids.filtered(
            lambda a: a.report_name == "child_compassion.child_picture"
        )[:1].attachment_id.raw
        pages = self._photo_pages(pdf, children)
        if len(pages) != len(children):
            pdf = base64.b64decode(
                self._get_pdf_from_data(
                    {"doc_ids": children.ids}, "child_compassion.report_child_picture"
                )
            )
            pages = self._photo_pages(pdf, children)
        if len(pages) != len(children):
            raise UserError(
                _("The photos of the children of this communication cannot be found.")
            )
        buffer = BytesIO()
        with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
            for child, page in pages.items():
                writer = PdfWriter()
                writer.add_page(page)
                child_pdf = BytesIO()
                writer.write(child_pdf)
                country = child.field_office_id.country_id.name or "ZZ"
                archive.writestr(
                    f"{country}_{child.sponsor_ref or ''}_{child.local_id}.pdf",
                    child_pdf.getvalue(),
                )
        # Kept on the communication to download it again, never sent with it:
        # its e-mail only takes its own attachments (attachment_ids).
        name = f"photos_{self.partner_id.ref or self.partner_id.id}.zip"
        attachments = self.env["ir.attachment"]
        attachments.search(
            [
                ("res_model", "=", self._name),
                ("res_id", "=", self.id),
                ("name", "=", name),
            ]
        ).unlink()
        attachment = attachments.create(
            {
                "name": name,
                "raw": buffer.getvalue(),
                "res_model": self._name,
                "res_id": self.id,
                "mimetype": "application/zip",
            }
        )
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{attachment.id}?download=true",
            "target": "self",
        }

    def _photo_pages(self, pdf, children):
        """The page of each child in the photos PDF, found by the child code
        printed on it: empty if any page matches no child or several."""
        pages = {}
        for page in PdfReader(BytesIO(pdf)).pages if pdf else []:
            text = page.extract_text() or ""
            child = children.filtered(lambda c, t=text: c.local_id in t)
            if len(child) != 1 or child in pages:
                return {}
            pages[child] = page
        return pages

    def _compute_content(self):
        # Write&Pray communications greet the sponsor by their preferred name
        wrpr_jobs = self.filtered(lambda j: j._is_write_and_pray())
        super(
            PartnerCommunication, wrpr_jobs.with_context(salutation_preferred_name=True)
        )._compute_content()
        res = super(PartnerCommunication, self - wrpr_jobs)._compute_content()
        self._set_company_sender()
        return res

    def _set_company_sender(self):
        """The e-mail templates send from the Swiss address. A communication
        about the records of another company (e.g. Fundacja Compassion Polska)
        is sent from that company's address, and replies go to it."""
        main_company = self.env.ref("base.main_company")
        for job in self:
            company = job.company_id
            if company and company != main_company and company.email:
                job.email_from = company.email_formatted
                job.reply_to = company.email

    def _is_write_and_pray(self):
        """A job is a Write&Pray communication if it uses a Write&Pray rule, or
        if it is about Write&Pray sponsorships only."""
        self.ensure_one()
        config = self.config_id
        if "wrpr" in config.get_external_id().get(config.id, ""):
            return True
        if self.model == "recurring.contract" and self.object_ids:
            sponsorships = self.get_objects()
            return bool(sponsorships) and set(sponsorships.mapped("type")) == {"SWP"}
        return False

    def _print_batch(self):
        biennial = self.env.ref("partner_communication_compassion.biennial")
        if biennial in self.mapped("config_id"):
            biennials = self.filtered(lambda j: j.config_id == biennial).sorted(
                key=lambda j: (
                    j.child_country_id.name or "",
                    j.partner_id.ref or "",
                    j.partner_id.id,
                )
            )
            others = self.filtered(lambda j: j.config_id != biennial)
            self = others + biennials
        return super()._print_batch()

    def schedule_call(self):
        self.ensure_one()
        user_id = self.user_id.id
        sponsorship_reminder_2 = self.env.ref(
            "partner_communication_reminder.sponsorship_activation_reminder_2"
        )

        if self.config_id == sponsorship_reminder_2:
            related_contracts = self.get_objects()
            for contract in related_contracts:
                ambassador = contract.origin_id.event_id.user_id
                employee = (
                    self.env["hr.employee"]
                    .sudo()
                    .search([("user_id", "=", ambassador.id)], limit=1)
                )
                # Event ambassador is a church rep
                if employee.job_id.with_context(lang="en_US").name == "Church rep":
                    user_id = ambassador.id

        return super(PartnerCommunication, self.with_user(user_id)).schedule_call()

    def _ensure_employee_signer(self):
        """Event thank-you letters must be signed by an employee: the event's
        Responsible is often external (church rep, partner contact). Fall back
        to an employee among the event staff, then to the configured default
        signer, keeping the original user as last resort.
        """
        for job in self:
            if not job.event_id or not job.user_id or job.user_id.employee_ids:
                continue
            employee = (
                self.env["hr.employee"]
                .sudo()
                .search([("user_id", "in", job.event_id.user_ids.ids)], limit=1)
            )
            if employee.user_id:
                job.user_id = employee.user_id
                # The text holds the signature of the previous user
                job.refresh_text()
                continue
            default_signer_id = self.env["res.config.settings"].get_param(
                "event_thank_you_default_signer_id"
            )
            if default_signer_id:
                job.user_id = default_signer_id
                job.refresh_text()
            else:
                _logger.warning(
                    "No employee found to sign the thank you letter for event "
                    "%s (job #%s) - keeping non-employee user %s as signer.",
                    job.event_id.display_name,
                    job.id,
                    job.user_id.display_name,
                )

    def _compute_currency(self):
        chf = self.env.ref("base.CHF")
        for wizard in self:
            wizard.currency_id = chf.id

    def get_birthday_bvr(self):
        """
        Attach birthday gift slip with background for sending by e-mail
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        attachments = dict()
        background = self.send_mode and "physical" not in self.send_mode
        sponsorships = self.get_objects().filtered(lambda s: not s.birthday_paid)
        gifts_to = sponsorships[:1].gift_partner_id
        if sponsorships and gifts_to == self.partner_id:
            birthday_gift = self.env.ref(
                "sponsorship_compassion.gift_type_birthday"
            ).product_id.product_variant_id
            attachments = sponsorships.get_bvr_gift_attachment(
                birthday_gift, background
            )
        return attachments

    def get_graduation_bvr(self):
        """
        Attach graduation gift slip with background for sending by e-mail
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        attachments = dict()
        background = self.send_mode and "physical" not in self.send_mode
        sponsorships = self.get_objects()
        graduation = self.env.ref(
            "sponsorship_compassion.gift_type_graduation"
        ).product_id.product_variant_id
        gifts_to = sponsorships[0].gift_partner_id
        if sponsorships and gifts_to == self.partner_id:
            attachments = sponsorships.get_bvr_gift_attachment(graduation, background)
        return attachments

    def get_family_slip_attachment(self):
        """
        Attach family gift slip with background for sending by e-mail
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        attachments = dict()
        background = self.send_mode and "physical" not in self.send_mode
        sponsorships = self.get_objects()
        family = self.env.ref(
            "sponsorship_compassion.gift_type_family"
        ).product_id.product_variant_id
        gifts_to = sponsorships[0].gift_partner_id
        if sponsorships and gifts_to == self.partner_id:
            attachments = sponsorships.get_bvr_gift_attachment(family, background)
        return attachments

    @api.model
    def _get_yearly_gift_products(self):
        """
        Products of the 3 gift slips attached to the yearly communications:
        birthday, family and project (center) gifts, in that order.
        """
        gift_types = (
            self.env.ref("sponsorship_compassion.gift_type_birthday")
            + self.env.ref("sponsorship_compassion.gift_type_family")
            + self.env.ref("sponsorship_compassion.gift_type_project")
        )
        return gift_types.mapped("product_id.product_variant_id")

    def get_all_gift_bvr(self):
        """
        attach all 3 gifts slip with background for sending by e-mail
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        attachments = dict()
        background = self.send_mode and "physical" not in self.send_mode
        sponsorships = self.get_objects()
        all_gifts = self._get_yearly_gift_products()
        gifts_to = sponsorships[0].gift_partner_id
        if sponsorships and gifts_to == self.partner_id:
            attachments = sponsorships.filtered(
                lambda x: x.state not in ("terminated", "cancelled")
            ).get_bvr_gift_attachment(all_gifts, background)
        return attachments

    def get_fund_bvr(self):
        """
        attach any fund slip with background for sending by e-mail
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        background = self.send_mode and "physical" not in self.send_mode
        product = self.config_id.product_id
        data = {
            "product_id": product.id,
            "product_ids": product.ids,
            "background": background,
            "doc_ids": self.partner_id.ids,
        }
        report_name = "report_compassion.bvr_fund"
        pdf = self._get_pdf_from_data(data, "report_compassion.report_bvr_fund")
        return {product.name + ".pdf": [report_name, pdf]}

    def get_reminder_bvr(self):
        """
        Attach sponsorship due payment slip with background for sending by
        e-mail. Polish sponsors pay by a standing order set up in their bank:
        they get its details instead of a Swiss slip. The standing order pays
        the whole group under its reference, so its details count every
        active or waiting contract of the group, not only the reminded ones.
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        sponsorships = self.get_objects()
        pl_sponsorships = sponsorships.filtered(
            lambda s: s.company_id.country_id.code == "PL"
        )
        group_contracts = self.env["recurring.contract"].search(
            [
                ("group_id", "in", pl_sponsorships.mapped("group_id").ids),
                ("state", "in", ["active", "waiting"]),
            ]
        )
        attachments = self._get_standing_order_pl_attachments(
            pl_sponsorships | group_contracts
        )
        sponsorships -= pl_sponsorships
        if sponsorships:
            attachments.update(self._get_reminder_swiss_slip(sponsorships))
        return attachments

    def _get_reminder_swiss_slip(self, sponsorships):
        """Swiss payment slip (or LSV / Direct Debit form) of a reminder.

        :param sponsorships: recurring.contract not of the Polish company
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        payment_mode = sponsorships.with_context(lang="en_US").mapped(
            "payment_mode_id.name"
        )[0]
        # LSV-DD Waiting reminders special case
        if "Waiting Reminder" in self.config_id.name and (
            "LSV" in payment_mode or "Postfinance" in payment_mode
        ):
            if not self.partner_id.bank_ids or not self.partner_id.valid_mandate_id:
                # Don't put payment slip if we just wait the authorization form
                lang = self.env.lang[:2].upper() if self.env.lang != "en_US" else "DE"
                pdf_form = base64.b64encode(
                    requests.get(
                        f"https://compassion.ch/wp-content/uploads/documents_compassion/"
                        f"Formulaire_LSV_DD_{lang}.pdf",
                        timeout=3,
                    ).content
                )
                return {
                    _("bank authorization form.pdf"): [
                        "partner_communication.a4_communication",
                        pdf_form,
                    ]
                }

        # Put product sponsorship to print the payment slip for physical print.
        if self.send_mode and "physical" in self.send_mode:
            self.product_id = self.env["product.product"].search(
                [("default_code", "=", "sponsorship")], limit=1
            )
            return dict()

        # In other cases, attach the payment slip.
        report_name = "report_compassion.bvr_due"
        data = {
            "background": True,
            "doc_ids": sponsorships.ids,
            "disable_scissors": True,
        }
        pdf = self._get_pdf_from_data(data, "report_compassion.report_bvr_due")
        return {_("sponsorship due.pdf"): [report_name, pdf]}

    def get_label_from_sponsorship(self):
        """
        Attach sponsorship labels. Used from communication linked to children.
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        sponsorships = self.get_objects()
        return self.get_label_attachment(sponsorships)

    def get_label_attachment(self, sponsorships=False):
        """
        Attach sponsorship labels. Used from communication linked to children.
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        if not sponsorships:
            sponsorships = self.env["recurring.contract"]
            children = self.get_objects()
            for child in children:
                sponsorships += child.sponsorship_ids[0]
        attachments = dict()
        report_name = "label.report_label"
        label_data = {
            "doc_ids": sponsorships.ids,
        }
        pdf = self._get_pdf_from_data(label_data, "label.dynamic_label")
        attachments[_("sponsorship labels.pdf")] = [report_name, pdf]
        return attachments

    def get_yearly_payment_slips(self):
        """
        Attach payment slips
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        sponsorships = self.get_objects()
        payment_mode_bvr = self.env.ref("sponsorship_switzerland.payment_mode_bvr")
        attachments = dict()
        # IF payment mode is BVR and partner is paying
        # attach sponsorship payment slips
        pay_bvr = sponsorships.filtered(
            lambda s: s.payment_mode_id == payment_mode_bvr
            and s.partner_id == self.partner_id
        )
        if pay_bvr and pay_bvr.must_pay_next_year():
            today = date.today()
            year_start = today.year if today.month < 2 else today.year + 1
            date_start = today.replace(year_start, 1, 1)
            date_stop = date_start.replace(month=12, day=31)
            report_name = "report_compassion.2bvr_sponsorship"
            data = {
                "doc_ids": pay_bvr.ids,
                "date_start": date_start,
                "date_stop": date_stop,
                "background": self.send_mode != "physical",
            }
            pdf = self._get_pdf_from_data(
                data, "report_compassion.report_2bvr_sponsorship"
            )
            attachments.update({_("sponsorship payment slips.pdf"): [report_name, pdf]})
        # Attach gifts for correspondents
        pays_gift = self.env["recurring.contract"]
        for sponsorship in sponsorships.filtered("child_id"):
            if sponsorship.mapped(sponsorship.send_gifts_to) == self.partner_id:
                pays_gift += sponsorship
        if pays_gift:
            product_ids = self._get_yearly_gift_products().ids
            report_name = "report_compassion.2bvr_gift_sponsorship"
            data = {"doc_ids": pays_gift.ids, "product_ids": product_ids}
            pdf = self._get_pdf_from_data(
                data,
                "report_compassion.report_2bvr_gift_sponsorship",
            )
            attachments.update({_("sponsorship gifts.pdf"): [report_name, pdf]})
        return attachments

    def get_photo_by_post_attachment(self):
        self.ensure_one()
        attachments = self.get_child_picture_attachment()
        # Add a blank page for printing the address
        attachments.update(self.get_blank_communication_attachment())
        return attachments

    def get_blank_communication_attachment(self):
        blank_communication = self._get_pdf_from_data(
            {"doc_ids": self.ids},
            "report_compassion.report_blank_communication",
        )
        return {
            "cover.pdf": ["report_compassion.blank_communication", blank_communication]
        }

    def get_childpack_attachment(self):
        self.ensure_one()
        lang = self.partner_id.lang
        sponsorships = self.get_objects()
        children = sponsorships.mapped("child_id")
        report_name = "child_compassion.childpack_small"
        data = {
            "lang": lang,
            "is_pdf": self.send_mode != "physical",
            "type": report_name,
            "doc_ids": children.ids,
        }
        pdf = self._get_pdf_from_data(data, "child_compassion.report_childpack_small")
        return {_("child dossier.pdf"): [report_name, pdf]}

    def get_end_sponsorship_certificate_new_version(self):
        return self.get_end_sponsorship_certificate(new_version=True)

    def get_end_sponsorship_certificate(self, new_version=False):
        self.ensure_one()
        lang = self.partner_id.lang
        sponsorships = self.get_objects()
        report_name = "report_compassion.ending_sponsorship_certificate"
        data = {
            "lang": lang,
            "digital": self.send_mode != "physical",
            "doc_ids": sponsorships.ids,
            "long_lasting": max(sponsorships.mapped("contract_duration")) >= 730,
            "new_version": new_version,
        }
        pdf = self._get_pdf_from_data(
            data,
            "report_compassion.report_ending_sponsorship_certificate",
        )
        return {_("ending sponsorship certificate.pdf"): [report_name, pdf]}

    def get_tax_receipt(self):
        self.ensure_one()
        report_name = "report_compassion.tax_receipt"
        data = {
            "doc_ids": self.partner_id.ids,
            # The year before the receipt's creation, also when the PDF is
            # made again later (refresh_text)
            "year": self.env.context.get("year", self._tax_receipt_year()),
            "lang": self.partner_id.lang,
        }
        pdf = self._get_pdf_from_data(data, "report_compassion.tax_receipt_report")
        return {_("tax receipt.pdf"): [report_name, pdf]}

    def _tax_receipt_year(self):
        """The year a tax receipt is about: the year before its creation, in
        Swiss time (created on 1 January just after midnight, it is still
        31 December in UTC)."""
        self.ensure_one()
        created = fields.Datetime.context_timestamp(
            self.with_context(tz=self.env.user.tz or "Europe/Zurich"),
            self.date or fields.Datetime.now(),
        )
        return created.year - 1

    def refresh_text(self):
        """A tax receipt is about the year before its creation, also when it
        is made again later, e.g. once a donor who gave only an email gives
        their name: its text and PDF take the year from the context."""
        if "year" in self.env.context:
            return super().refresh_text()
        config = self.env.ref("partner_communication_switzerland.tax_receipt_config")
        receipts = self.filtered(lambda j: j.config_id == config)
        for year, jobs in receipts.grouped(lambda j: j._tax_receipt_year()).items():
            super(PartnerCommunication, jobs.with_context(year=year)).refresh_text()
        return super(PartnerCommunication, self - receipts).refresh_text()

    def send(self):
        """
        Sends communication jobs, handling various functionalities:

        - Mark B2S correspondence as read when printed.
        - Postpone no money holds when reminders sent.
        - Update donor tag
        - Send SMS for sms send_mode
        - Add to zoom session when zoom invitation is sent
        - Set onboarding_start_date when first communication is sent
        - Start onboarding new donor after first thank you letter is sent
        - Prepare SUB validation after SUB proposal is sent

        Returns:
            True
        """
        # Prevent sending onboarding card with unverified partners
        if not self._check_onboarding_verification():
            raise UserError(
                _("Onboarding postcard cannot be sent for unverified partners.")
            )

        # Send remaining jobs
        res = super().send()
        other_jobs = self.filtered(lambda j: j.send_mode != "sms")
        other_jobs._handle_no_money_holds()
        other_jobs._start_new_donors_onboarding()
        other_jobs._handle_zoom_and_sub_proposal()
        self._prepare_onboarding()

        return res

    # Helper functions for improved readability and modularity
    def _check_onboarding_verification(self):
        """
        Checks if any jobs in the provided list are for sending the onboarding postcard
        and the corresponding partner is not yet verified.
        """
        onboarding_card = self.env.ref(
            "partner_communication_switzerland"
            ".config_new_donors_onboarding_postcard_and_magazine"
        )
        verify_activity = self.env.ref("partner_auto_match.activity_check_duplicates")

        # Filter jobs for onboarding postcard and unverified partners
        unverified_jobs = self.filtered(
            lambda j: j.config_id == onboarding_card
            and j.partner_id.activity_ids.filtered(
                lambda a: a.activity_type_id == verify_activity
            )
        )
        return not unverified_jobs

    def _handle_no_money_holds(self):
        """
        Extends the expiration date of no money holds based on configured settings
        for jobs related to corresponding communication templates.
        """
        settings = self.env["res.config.settings"].sudo()
        first_extension = settings.get_param("no_money_hold_duration")
        second_extension = settings.get_param("no_money_hold_extension")

        # Define template references for no money holds
        no_money_1 = self.env.ref(
            "partner_communication_reminder.sponsorship_activation_reminder_1"
        )
        no_money_2 = self.env.ref(
            "partner_communication_reminder.sponsorship_activation_reminder_2"
        )
        no_money_3 = self.env.ref(
            "partner_communication_reminder.sponsorship_activation_reminder_3"
        )

        for communication in self:
            extension_days = 0

            # Determine extension based on communication template
            if communication.config_id == no_money_1:
                extension_days = first_extension + 7
            elif communication.config_id == no_money_2:
                extension_days = second_extension + 7
            elif communication.config_id == no_money_3:
                extension_days = 10

            # Apply extension if applicable
            if extension_days:
                holds = communication.get_objects().mapped("child_id.hold_id")
                for hold in holds:
                    hold.expiration_date = datetime.now() + relativedelta(
                        days=extension_days
                    )

    def _start_new_donors_onboarding(self):
        """
        Starts the onboarding process for new donors identified from thank you letters.
        """

        new_donor_template_field = "thankyou_preference"
        invoice_line_model = "account.move.line"

        # Filter jobs for thank you letters sent to new donors
        new_donor_jobs = self.filtered(
            lambda j: j.config_id.model == invoice_line_model
            and j.config_id.send_mode_pref_field == new_donor_template_field
        )

        # Extract and filter partner records for new donors
        new_donor_partners = new_donor_jobs.mapped(
            "partner_id"
        ).filter_onboarding_new_donors()

        # Start onboarding for the identified new donors
        new_donor_partners.start_new_donors_onboarding()

    def _handle_zoom_and_sub_proposal(self):
        """
        Handles two functionalities:
            - Adds partners to Zoom sessions for jobs related to the onboarding
            invitation.
            - Updates the SUB proposal date for jobs related to the SUB proposal
            template.
        """

        # Zoom session reference
        zoom_invitation = self.env.ref(
            "partner_communication_switzerland.config_onboarding_step1"
        )

        # Handle adding partners to Zoom sessions
        for invitation in self.filtered(
            lambda j: j.config_id == zoom_invitation
            and j.get_objects().filtered("is_first_sponsorship")
        ):
            next_zoom = (
                self.env["res.partner.zoom.session"]
                .with_context(lang=invitation.partner_id.lang)
                .get_next_session()
            )
            if next_zoom:
                next_zoom.add_participant(invitation.partner_id)

        # SUB proposal reference
        sub_proposal = self.env.ref(
            "partner_communication_switzerland.planned_sub_dossier"
        )

        # Update SUB proposal date for relevant jobs
        subs = self.filtered(lambda j: j.config_id == sub_proposal)
        if subs:
            subs.get_objects().write({"sub_proposal_date": fields.Date.today()})

    def _prepare_onboarding(self):
        """
        Prepares onboarding for new sponsors identified from communication:
            - Sets the onboarding start date for the first communication sent.
            - Prepares the signup URL for new sponsors.

        Args:
            jobs: List of communication jobs.
        """

        welcome_onboarding = self.env.ref(
            "partner_communication_switzerland"
            ".config_onboarding_sponsorship_confirmation"
        )
        wrpr_onboarding = self.env.ref(
            "partner_communication_switzerland.config_wrpr_welcome"
        )

        # Filter relevant welcome communication jobs for new sponsors
        welcome_comms = self.filtered(
            lambda j: j.config_id in (welcome_onboarding + wrpr_onboarding)
        )

        if welcome_comms:
            # Prepare MyCompassion Account
            _logger.info("Prepare signup URL for new sponsor")
            welcome_comms.filtered(
                lambda j: j.get_objects().filtered("is_first_sponsorship")
            ).mapped("partner_id").action_signup_prepare()
            # Set onboarding start date for identified new sponsors
            welcome_comms.get_objects().write(
                {"onboarding_start_date": datetime.today()}
            )

    def get_print_dossier_attachments(self):
        """
        Returns pdfs for the Printed New Dossier Communication, including:
        - Sponsorship payment slips (if payment is True)
        - Small Childpack
        - Sponsorship labels
        - Child picture
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        attachments = self.get_sponsorship_payment_slip_attachments()
        attachments.update(self.get_childpack_attachment())
        write_sponsorships = self.get_objects().filtered(
            lambda s: s.correspondent_id == self.partner_id
        )
        if write_sponsorships and self.send_mode == "physical":
            attachments.update(self.get_label_attachment(write_sponsorships))

        # Child picture
        attachments.update(self.get_child_picture_attachment())

        return attachments

    def get_contract_payment_slip_a4(self):
        self.ensure_one()
        return self.get_sponsorship_payment_slip_attachments(
            force_a4=self.send_mode == "physical"
        )

    def get_sponsorship_payment_slip_attachments(self, force_a4=False):
        """
        Generates PDF payment slips and bank forms for all of a partner's
        sponsorships.
        -  Searches for all active sponsorships
        -  BVR: includes unpaid contracts (a brand-new sponsorship whose
            invoice is not generated yet counts as unpaid)
        -  Permanent Order: includes the full standing order, regardless of
            paid state
        -  Consolidates these sponsorships into a single payment slip
        -  Renders single or double BVR report based on payment mode
            and force_a4 flag
        -  Attaches external LSV/DD bank authorization if applicable

        :param bool force_a4: Force double BVR layout
        :return dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        module = "partner_communication_switzerland."
        # The engagement is ending: nothing left to pay (T3740).
        if self.config_id == self.env.ref(module + "cc_call_to_continue_no_rule"):
            return {}
        account_payment_mode_obj = self.env["account.payment.mode"].with_context(
            lang="en_US"
        )
        lsv_dd_modes = account_payment_mode_obj.search(
            ["|", ("name", "like", "Direct Debit"), ("name", "like", "LSV")]
        )
        permanent_order = self.env.ref(
            "sponsorship_switzerland.payment_mode_permanent_order"
        )
        bvr = self.env.ref("sponsorship_switzerland.payment_mode_bvr")

        # Fetch ALL active sponsorships
        sponsorships = self.env["recurring.contract"].search(
            [
                ("partner_id", "=", self.partner_id.id),
                ("state", "in", ["active", "waiting"]),
                ("sds_state", "in", ["active", "sub_waiting", "sub", "sub_accept"]),
            ]
        )
        # Communications about a limited-time Compassion Communities engagement
        # only carry its own slip, as it is paid separately (T3716, T3740).
        if self.config_id in (
            self.env.ref(module + "cc_welcome_rule")
            | self.env.ref(module + "cc_call_to_continue_rule")
            | self.env.ref(module + "cc_call_to_continue_yes_rule")
        ):
            limited_cc = self.get_objects().filtered(lambda c: c.end_date)
            if limited_cc:
                sponsorships &= limited_cc
        # Polish sponsors pay by a standing order set up in their bank: they
        # get its details, not a Swiss slip.
        pl_sponsorships = sponsorships.filtered(
            lambda s: s.company_id.country_id.code == "PL"
        )
        attachments = self._get_standing_order_pl_attachments(pl_sponsorships)
        sponsorships -= pl_sponsorships

        slip_sponsorships = sponsorships.filtered(
            # 1. The sponsorship amount must be set
            lambda s: s.total_amount
            and (
                # 2. Permanent Order is always included (full standing order)
                s.payment_mode_id == permanent_order
                # 3. BVR only if not already paid (no posted invoice yet -
                #    brand-new or cancelled-only - counts as unpaid)
                or (
                    s.payment_mode_id == bvr
                    and not (
                        s.period_paid
                        and s.invoice_line_ids.filtered(
                            lambda line: line.move_id.state == "posted"
                        )
                    )
                )
            )
            # (LSV/DD are debited automatically and match neither mode above,
            #  so they are never included)
        )

        # Payment slips
        if slip_sponsorships:
            report_name = "report_compassion.2bvr_sponsorship"
            report_ref = "report_compassion.report_2bvr_sponsorship"
            if (
                slip_sponsorships.mapped("payment_mode_id") == permanent_order
                and not force_a4
            ):
                # One single slip is enough for permanent order.
                report_name = "report_compassion.single_bvr_sponsorship"
                report_ref = "report_compassion.report_single_bvr_sponsorship"
            data = {
                "doc_ids": slip_sponsorships.ids,
                "background": self.send_mode != "physical",
            }
            pdf = self._get_pdf_from_data(data, report_ref)
            attachments.update({_("sponsorship payment slips.pdf"): [report_name, pdf]})

        lsv_dd_sponsorships = sponsorships.filtered(
            lambda s: s.payment_mode_id in lsv_dd_modes
        )
        if lsv_dd_sponsorships and not self.partner_id.valid_mandate_id:
            lang = self.env.lang[:2].upper() if self.env.lang != "en_US" else "DE"
            pdf_form = base64.b64encode(
                requests.get(
                    f"https://compassion.ch/wp-content/uploads/documents_compassion/"
                    f"Formulaire_LSV_DD_{lang}.pdf",
                    timeout=3,
                ).content
            )
            attachments.update(
                {
                    _("bank authorization form.pdf"): [
                        "partner_communication.a4_communication",
                        pdf_form,
                    ]
                }
            )
        return attachments

    def _get_standing_order_pl_attachments(self, sponsorships):
        """Standing order details for Polish sponsorships, one per group.

        Sponsorships paid by a payment provider (PayU card) are charged by
        Compassion, the others are paid by a standing order (zlecenie stałe)
        the sponsor sets up in their bank: the PDF gives its details and the
        ZBP QR code banking apps read to fill in the transfer.

        :param sponsorships: recurring.contract of the Polish company
        :return dict {attachment_name: [report_name, pdf_data]}
        """
        self.ensure_one()
        # The provider of a payment mode comes with my_compassion.
        modes = self.env["account.payment.mode"]
        charged = "payment_provider_id" in modes._fields
        sponsorships = sponsorships.filtered(
            lambda s: s.total_amount
            and not (charged and s.payment_mode_id.payment_provider_id)
        )
        if not sponsorships:
            return {}
        groups = sponsorships.mapped("group_id")
        data = {
            "doc_ids": groups.ids,
            "lang": self.partner_id.lang,
            "orders": [
                self._get_standing_order_pl_values(
                    sponsorships.filtered(lambda s, g=group: s.group_id == g)
                )
                for group in groups
            ],
        }
        pdf = self._get_pdf_from_data(
            data, "partner_communication_switzerland.report_standing_order_pl"
        )
        return {
            _("standing order.pdf"): [
                "partner_communication_switzerland.standing_order_pl",
                pdf,
            ]
        }

    def _get_standing_order_pl_values(self, sponsorships):
        """What the sponsor types in their bank for the sponsorships of one
        group.

        The transfer title is "darowizna" (donation, asked by Compassion
        Polska) and the reference of the group, or failing that of the
        sponsorships: the reference identifies the payment on the bank
        statement. The QR code is left out when the title is longer than the
        ZBP standard allows: a cut title would lose a reference.
        """
        group = sponsorships.mapped("group_id")
        company = sponsorships.mapped("company_id")[:1]
        reference = group.ref if group.ref and group.ref.strip() != "/" else ""
        if not reference:
            reference = ", ".join(sponsorships.mapped("reference"))
        title = f"darowizna, {reference}"
        bank = group.payment_mode_id.fixed_journal_id.bank_account_id
        if not bank:
            bank = (
                self.env["account.journal"]
                .search(
                    [
                        ("company_id", "=", company.id),
                        ("type", "=", "bank"),
                        ("bank_account_id", "!=", False),
                    ],
                    limit=1,
                )
                .bank_account_id
            )
        if not bank:
            raise UserError(
                _("The company %s has no bank account for standing orders.")
                % company.name
            )
        account = bank.sanitized_acc_number or ""
        nrb = account[2:] if account[:2].upper() == "PL" else account
        amount = sum(sponsorships.mapped("total_amount"))
        currency = group.currency_id or company.currency_id
        return {
            "company": company,
            "recipient": company.partner_id,
            "account": " ".join(
                [nrb[:2]] + [nrb[i : i + 4] for i in range(2, len(nrb), 4)]
            ),
            "amount": amount,
            "currency": currency,
            "reference": reference,
            "title": title,
            "children": sponsorships.mapped("child_id"),
            "qr_code": len(title) <= ZBP_TITLE_SIZE
            and base64.b64encode(
                self.env["ir.actions.report"].barcode(
                    "QR",
                    self._get_zbp_qr_value(company, nrb, amount, title),
                    width=300,
                    height=300,
                )
            ).decode(),
        }

    @api.model
    def _get_zbp_qr_value(self, company, nrb, amount, title):
        """Transfer details in the QR code of the Polish Bank Association
        (ZBP 2D standard), read by Polish banking apps:
        NIP|country|account|amount in grosze|recipient|title|||

        The recipient is cut to 20 characters and the title to 32, as the
        standard requires. An amount of 000000 lets the payer type it.
        """
        nip = "".join(c for c in company.vat or "" if c.isdigit())
        grosze = round(amount * 100)
        fields_values = [
            nip if len(nip) == 10 else "",
            "PL",
            nrb,
            f"{grosze:06d}" if 0 < grosze <= 999999 else "000000",
            (company.partner_id.name or "")[:20].strip(),
            title[:ZBP_TITLE_SIZE].strip(),
            "",
            "",
            "",
        ]
        return "|".join(v.replace("|", " ") for v in fields_values)

    def get_toiletten_tanzania(self):
        self.ensure_one()
        attachments = dict()
        report_name = "partner_communication.a4_communication"
        pdf_attachment = (
            self.env["ir.attachment"]
            .search([("name", "=", "Abschlussbericht_Wash_Tansania.pdf")], limit=1)
            .with_context(bin_size=False)
        )
        attachments.update(
            {"Abschlussbericht_Wash_Tansania.pdf": [report_name, pdf_attachment.datas]}
        )
        return attachments

    def get_csp_picture(self):
        self.ensure_one()
        field_offices = set(
            self.get_objects().mapped(
                "contract_line_ids.product_id.survival_sponsorship_field_office_id"
            )
        )
        attachments = {}
        data_name = "partner_communication_switzerland.report_csp_picture"
        report_name = "partner_communication_switzerland.csp_picture"
        for field_office in field_offices:
            pdf_data = self._get_pdf_from_data(
                {"FO": field_office.field_office_id, "doc_ids": self.ids},
                data_name,
            )
            attachments.update({field_office.name + ".pdf": [report_name, pdf_data]})
        return attachments

    def get_csp_attachment(self):
        self.ensure_one()
        attachments = OrderedDict()
        account_payment_mode_obj = self.env["account.payment.mode"]
        csp = self.get_objects()

        # Include all active csp for Permanent Order
        if "Permanent Order" in csp.with_context(lang="en_US").mapped(
            "payment_mode_id.name"
        ):
            csp += csp.mapped("group_id.contract_ids").filtered(
                lambda s: s.state == "active"
            )

        is_payer = self.partner_id in csp.mapped("partner_id")
        make_payment_pdf = True

        # LSV/DD don't need a payment slip
        groups = csp.mapped("group_id")
        lsv_dd_modes = account_payment_mode_obj.search(
            ["|", ("name", "like", "Direct Debit"), ("name", "like", "LSV")]
        )
        lsv_dd_groups = groups.filtered(lambda r: r.payment_mode_id in lsv_dd_modes)
        if len(lsv_dd_groups) == len(groups):
            make_payment_pdf = False

        # If partner already paid, avoid payment slip
        if len(csp.filtered("period_paid")) == len(csp):
            make_payment_pdf = False

        # Payment slips
        if is_payer and make_payment_pdf:
            report_name = "report_compassion.2bvr_sponsorship"
            data = {"doc_ids": csp.ids}
            pdf = self._get_pdf_from_data(
                data, "report_compassion.report_2bvr_sponsorship"
            )
            attachments.update({_("csp payment slips.pdf"): [report_name, pdf]})
        return attachments

    def get_third_party_letters(self):
        """
        Get the third party letters stored in Odoo's attachments table
        """
        self.ensure_one()
        res = {}
        field_offices = set(
            self.get_objects().mapped("child_id.field_office_id.field_office_id")
        )
        lang = self.partner_id.lang[:2]
        for fo in field_offices:
            attachment = (
                self.env["ir.attachment"]
                .with_context(bin_size=False)
                .search([("name", "like", f"TP_{fo}_{lang}.pdf")], limit=1)
            )
            if attachment:
                self.env["partner.communication.attachment"].create(
                    {
                        "name": attachment.name,
                        "communication_id": self.id,
                        "report_id": attachment.report_id.id,
                        "report_name": attachment.report_id.report_name,
                        "attachment_id": attachment.id,
                    }
                )
        return res
