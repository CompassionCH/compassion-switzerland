##############################################################################
#
#    Copyright (C) 2016-2017 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#    @author: Emanuel Cino <ecino@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import base64
import logging
from datetime import datetime, timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.tools import format_amount

from odoo.addons.sponsorship_compassion.models.contracts import SPONSORSHIP_TYPE_LIST

logger = logging.getLogger(__name__)


class RecurringContract(models.Model):
    """
    Add method to send all planned communication of sponsorships.
    """

    _inherit = "recurring.contract"

    ##########################################################################
    #                                 FIELDS                                 #
    ##########################################################################
    birthday_paid = fields.Many2many(
        "sponsorship.gift", compute="_compute_birthday_paid", readonly=False
    )
    origin_type = fields.Selection(related="origin_id.type")
    origin_name = fields.Char(related="origin_id.name")
    onboarding_start_date = fields.Date(
        help="Indicates when the first email of " "the onboarding process was sent.",
        copy=False,
    )
    sub_proposal_date = fields.Date(
        help="Trigger for automatic SUB sponsorship validation after 2 weeks"
    )

    correspondent_mobile = fields.Char(
        "Correspondent mobile",
        related="correspondent_id.mobile",
        readonly=False,
        help="Write&Pray communications are sent by SMS to this number.",
    )

    @api.onchange("type", "correspondent_id")
    def _onchange_write_and_pray_correspondent(self):
        if self.type != "SWP" or not self.correspondent_id:
            return
        if not self.correspondent_id.mobile:
            return {
                "warning": {
                    "title": "Write&Pray",
                    "message": "The correspondent doesn't have a mobile phone set. "
                    "Please enter it in the 'Correspondent mobile' field, "
                    "otherwise he or she won't receive the communications by SMS.",
                }
            }
        if not self.correspondent_id.is_young:
            return {
                "warning": {
                    "title": "Write&Pray",
                    "message": "The correspondent is not a young person. "
                    "Please check that this sponsorship is indeed a "
                    "Write&Pray, or use the 'Correspondence' type otherwise.",
                }
            }

    def get_payment_type_attachment_string(self):
        pl_sponsorships = self.filtered(lambda s: s.company_id.country_id.code == "PL")
        if pl_sponsorships:
            return pl_sponsorships._get_payment_type_attachment_string_pl()
        payment_mode = (
            self.with_context(lang="en_US").mapped("payment_mode_id")[:1].name or ""
        )
        if payment_mode == "Permanent Order":
            total_paid = self.mapped("group_id.contract_ids").filtered(
                lambda s: s.state not in ("cancelled", "terminated") and s.total_amount
            )
            total_amount = int(sum(self.mapped("total_amount")))
            if len(self) == len(total_paid):
                phrase = _(
                    "Please find attached a payment slip to set up a standing order "
                    "for your monthly donation of {amount} CHF."
                ).format(amount=total_amount)
            else:
                phrase = _(
                    "We thank you in advance for adding your monthly support "
                    "of {amount} CHF to your existing standing order."
                ).format(amount=total_amount)
        elif "LSV" in payment_mode or "Postfinance" in payment_mode:
            if "mandate" in self.mapped("state"):
                phrase = _(
                    "Attached you will find the LSV or Direct Debit authorization "
                    "form to fill in if you haven't already done it!"
                )
            else:
                phrase = _(
                    "We will continue to withdraw the amount for "
                    "the sponsorship from your account."
                )
        else:
            freq = self.mapped("group_id.recurring_value")[:1]
            if freq == 12:
                phrase = _(
                    "Attached you will find a payment slip for the annual "
                    "sponsorship payment"
                )
            else:
                phrase = _(
                    "Attached you will find the payment slips for the "
                    "sponsorship payment"
                )
        return phrase

    def _get_payment_type_attachment_string_pl(self):
        """Polish sponsors pay by card (PayU) or by a standing order whose
        details are attached (see _get_standing_order_pl_attachments).

        The attached details give the whole amount of the contract group, as
        one standing order pays it: a sponsor whose group already has other
        sponsorships increases the standing order they have by what is added,
        instead of setting up a new one.
        """
        sponsorships = self.filtered("total_amount")
        currency = (
            sponsorships[:1].group_id.currency_id
            or sponsorships[:1].company_id.currency_id
        )
        added = sum(sponsorships.mapped("total_amount"))
        modes = sponsorships.mapped("payment_mode_id")
        # The provider of a payment mode comes with my_compassion.
        if (
            modes
            and "payment_provider_id" in modes._fields
            and all(mode.payment_provider_id for mode in modes)
        ):
            return _(
                "Your monthly donation of {amount} will be charged to your card."
            ).format(amount=format_amount(self.env, added, currency))
        # The sponsorships the attached standing order details are made of.
        group_sponsorships = sponsorships.mapped("group_id.contract_ids").filtered(
            lambda s: s.state in ("active", "waiting") and s.total_amount
        )
        total = sum((group_sponsorships | sponsorships).mapped("total_amount"))
        if group_sponsorships - sponsorships:
            return _(
                "Please increase your existing standing order by {added}: the "
                "attached details give its new monthly amount of {total}."
            ).format(
                added=format_amount(self.env, added, currency),
                total=format_amount(self.env, total, currency),
            )
        return _(
            "Please find attached the details to set up a standing order for "
            "your monthly donation of {amount}."
        ).format(amount=format_amount(self.env, total, currency))

    def _compute_birthday_paid(self):
        today = datetime.today()
        in_three_months = today + relativedelta(months=3)
        since_six_months = today - relativedelta(months=6)
        for sponsorship in self:
            sponsorship.birthday_paid = self.env["sponsorship.gift"].search(
                [
                    ("sponsorship_id", "=", sponsorship.id),
                    ("gift_date", ">=", since_six_months),
                    ("gift_date", "<", in_three_months),
                    ("sponsorship_gift_type", "=", "Birthday"),
                ]
            )

    ##########################################################################
    #                             PUBLIC METHODS                             #
    ##########################################################################
    @api.model
    def send_daily_communication(self):
        """
        Prepare daily communications to send.
        - Birthday reminders
        """
        logger.info("Sponsorship Planned Communications started!")

        logger.info("....Creating Birthday Reminder Communications")
        self._send_reminders_for_birthday_in_1day_or_2months()

        logger.info("Sponsorship Planned Communications finished!")

    @api.model
    def _send_reminders_for_birthday_in_1day_or_2months(self):
        module = "partner_communication_switzerland."
        logger.info("....Creating Birthday Reminder Communications")
        today = datetime.now()

        in_two_month = today + relativedelta(months=2)
        sponsorships_with_birthday_in_two_months = (
            self._get_sponsorships_with_child_birthday_on(in_two_month)
        )
        self._send_birthday_reminders(
            sponsorships_with_birthday_in_two_months,
            self.env.ref(module + "planned_birthday_reminder"),
        )

        tomorrow = today + relativedelta(days=1)
        sponsorships_with_birthday_tomorrow = (
            self._get_sponsorships_with_child_birthday_on(tomorrow)
        )

        sponsorships_to_avoid = sponsorships_with_birthday_tomorrow.filtered(
            lambda s: s.type == "SWP"
        )

        for sponsorship in sponsorships_with_birthday_tomorrow:
            sponsorship_correspondences = self.env["correspondence"].search_count(
                [
                    ("sponsorship_id", "=", sponsorship.id),
                    ("direction", "=", "Supporter To Beneficiary"),
                    (
                        "scanned_date",
                        ">=",
                        fields.Date.to_string(datetime.now() - relativedelta(months=2)),
                    ),
                ]
            )

            if sponsorship_correspondences:
                sponsorships_to_avoid += sponsorship
                continue

            sponsorship_gifts = self.env["sponsorship.gift"].search(
                [
                    ("sponsorship_id", "=", sponsorship.id),
                    (
                        "gift_date",
                        ">=",
                        fields.Date.to_string(datetime.now() - relativedelta(months=2)),
                    ),
                    ("sponsorship_gift_type", "=", "Birthday"),
                ]
            )

            if sponsorship_gifts:
                sponsorships_to_avoid += sponsorship

        self._send_birthday_reminders(
            sponsorships_with_birthday_tomorrow - sponsorships_to_avoid,
            self.env.ref(module + "birthday_remainder_1day_before"),
        )

    @api.model
    def _send_birthday_reminders(self, sponsorships, communication):
        # The daily cron may fire more than once a day. Skip any
        # sponsorship that already got this reminder in the last week.
        recent = fields.Datetime.to_string(datetime.now() - relativedelta(days=7))
        recent_jobs = self.env["partner.communication.job"].search(
            [
                ("config_id", "=", communication.id),
                ("date", ">=", recent),
            ]
        )
        already_reminded = {
            int(obj_id)
            for job in recent_jobs
            for obj_id in (job.object_ids or "").split(",")
            if obj_id.strip().isdigit()
        }
        for sponsorship in sponsorships:
            if sponsorship.id in already_reminded:
                continue
            send_to_payer = (
                sponsorship.send_gifts_to == "partner_id"
                and sponsorship.partner_id.birthday_reminder
            )
            send_to_correspondent = sponsorship.correspondent_id.birthday_reminder
            sponsorship.with_delay_sh(
                "send_communication",
                communication,
                send_to_correspondent,
                send_to_payer and send_to_correspondent,
                channel="root.partner_communication",
                identity_key=f"{sponsorship._name}."
                f"send_birthday_reminder.{sponsorship.id}",
                priority=50,
            )

    @api.model
    def _get_sponsorships_with_child_birthday_on(self, birth_day):
        corresp_compass_tag = "partner_compassion.res_partner_category_corresp_compass"
        return self.search(
            [
                ("child_id.birthdate", "like", birth_day.strftime("%%-%m-%d")),
                "|",
                ("correspondent_id.birthday_reminder", "=", True),
                ("partner_id.birthday_reminder", "=", True),
                "|",
                "|",
                ("correspondent_id.email", "!=", False),
                ("partner_id.email", "!=", False),
                "&",
                ("type", "=", "SWP"),
                ("correspondent_id.mobile", "!=", False),
                ("state", "=", "active"),
                ("type", "like", "S"),
                ("partner_id.ref", "!=", "1502623"),
                # (above) if partner is not Demaurex
                (
                    "partner_id.category_id",
                    "not in",
                    self.env.ref(corresp_compass_tag).ids,
                ),
            ]
        ).filtered(
            lambda c: not (
                c.child_id.project_id.lifecycle_ids
                and c.child_id.project_id.hold_s2b_letters
            )
        )

    def get_bvr_gift_attachment(self, products, background=False):
        """
        Get a BVR communication attachment for given gift products.
        :param products: product.product recordset
        :param background: wheter to print background or not
        :return: dict {attachment_name: [report_name, pdf_data]}
        """
        report = "report_compassion.bvr_gift_sponsorship"
        attachments = dict()
        partner_lang = self.mapped("correspondent_id")[0].lang
        product_name = products[0].with_context(lang=partner_lang).name
        report_ref = self.env.ref("report_compassion.report_bvr_gift_sponsorship")
        pdf_data = report_ref._render_qweb_pdf(
            report_ref,
            self.ids,
            data={
                "doc_ids": self.ids,
                "product_ids": products.ids,
                "background": background,
            },
        )[0]
        attachments[product_name + ".pdf"] = [
            report,
            base64.encodebytes(pdf_data),
        ]
        return attachments

    def intersect(self, other):
        """Utility to intersect from template"""
        return self & other

    def must_pay_next_year(self):
        """Utility to tell if sponsorship must be paid next year."""
        return max(self.mapped("months_paid")) < 24

    def action_sub_reject(self):
        res = super().action_sub_reject()
        no_sub_config = self.env.ref("partner_communication_switzerland.planned_no_sub")
        communications = self.send_communication(no_sub_config, both=True)
        if res and communications:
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

    ##########################################################################
    #                            WORKFLOW METHODS                            #
    ##########################################################################
    def contract_waiting_mandate(self):
        res = super().contract_waiting_mandate()
        new_spons = self.filtered(
            lambda c: c.type in SPONSORSHIP_TYPE_LIST + ["CSP"] and not c.is_active
        )
        new_spons._new_dossier()
        csp = self.filtered(
            lambda s: "6014"
            in s.mapped("contract_line_ids.product_id.property_account_income_id.code")
        )
        if csp:
            module = "partner_communication_switzerland."
            other_csp_config = self.env.ref(module + "csp_mail")
            (
                csp.filtered(lambda s: s.type != "CSP").send_communication(
                    other_csp_config, correspondent=False
                )
            )

        return res

    def notify_sds_new_sponsorship(self):
        self.ensure_one()
        sds_partner_id = (
            self.env["res.config.settings"]
            .sudo()
            .get_new_sponsorship_notify_id(self.correspondent_id.lang)
        )
        if not sds_partner_id:
            return
        sds_user = (
            self.env["res.users"].sudo().search([("partner_id", "=", sds_partner_id)])
        )

        if sds_user.id and self.correspondent_id.id not in (560, 22585):
            self.correspondent_id.activity_schedule(
                "partner_communication_switzerland.activity_check_partner_no_communication",
                date_deadline=datetime.date(datetime.today() + timedelta(weeks=1)),
                summary=_("Notify partner of new sponsorship"),
                note=_(
                    "A sponsorship was added to a partner whose communication settings "
                    'are set to "don’t inform." Please verify that the correspondence '
                    "settings for this partner are correct."
                ),
                user_id=sds_user.id,
            )

    def contract_waiting(self):
        mandates_valid = self.filtered(lambda c: c.state == "mandate")

        new_sponsorships = self.filtered(
            lambda c: c.type in SPONSORSHIP_TYPE_LIST + ["CSP", "M2M"]
            and not c.is_active
            and c not in mandates_valid
        )
        res = super().contract_waiting()

        for contract in self.filtered("child_id"):
            old_sponsorships = contract.correspondent_id.sponsorship_ids.filtered(
                lambda c, ref=contract: c.state != "cancelled"
                and c.start_date
                and c.start_date < ref.start_date
            )
            contract.is_first_sponsorship = not old_sponsorships

            # Notify SDS when partner has "don't inform" as comm setting
            if (
                contract.correspondent_id.global_communication_delivery_preference
                == "none"
            ):
                # Notify the same SDS partner as the one notified when a sponsorship
                # is created from the website so that we can manage partner language
                contract.notify_sds_new_sponsorship()

        if new_sponsorships:
            # Invoices must be generated before sending the dossier
            new_sponsorships.with_delay_sh(
                "_new_dossier",
                channel="root.partner_communication",
                identity_key=f"{self._name}.send_new_dossier.{new_sponsorships.ids}",
                eta=fields.Datetime.now() + relativedelta(seconds=3),
            )

        csp = self.filtered(
            lambda s: "6014"
            in s.mapped("contract_line_ids.product_id.property_account_income_id.code")
            and s.type != "CSP"
        )
        if csp:
            module = "partner_communication_switzerland."
            other_csp_config = self.env.ref(module + "csp_mail")
            (
                csp.with_delay_sh(
                    "send_communication",
                    other_csp_config,
                    False,
                    channel="root.partner_communication",
                    identity_key=f"{self._name}.send_csp_mail.{csp.ids}",
                    eta=fields.Datetime.now() + relativedelta(seconds=3),
                )
            )

        return res

    def contract_active(self):
        """Remove waiting reminders if any"""
        self.env["partner.communication.job"].search(
            [
                ("config_id.name", "ilike", "Waiting reminder"),
                ("state", "!=", "done"),
                ("partner_id", "in", self.mapped("partner_id").ids),
            ]
        ).unlink()
        # Send sponsorship confirmation for write&pray sponsorships
        # that didn't get through waiting state (would already have the communication)
        wp = self.filtered(lambda s: s.type in ["SC", "SWP"] and s.state == "draft")
        super().contract_active()
        wp._new_dossier()
        cc = self.filtered(lambda c: c.type == "M2M")
        for rule in ("cc_app_access_rule", "cc_church_inspiration_rule"):
            cc.send_communication(
                self.env.ref(f"partner_communication_switzerland.{rule}")
            )
        return True

    def _contract_terminated(self, vals):
        vals["new_picture"] = False
        cc = self.filtered(lambda c: c.type == "M2M")
        # Reaching the end date sets no end reason; ending by hand always does (T3755).
        expired = cc.filtered(
            lambda c: not (vals.get("end_reason_id") or c.end_reason_id)
        )
        expired.send_communication(
            self.env.ref("partner_communication_switzerland.cc_call_to_continue_rule")
        )
        (cc - expired).send_communication(
            self.env.ref(
                "partner_communication_switzerland.cc_call_to_continue_no_rule"
            )
        )
        return super()._contract_terminated(vals)

    def cancel_sub_validation(self):
        return self.write({"sub_proposal_date": False})

    @api.model
    def send_wrpr_letter_reminder(self):
        # Eligible = W&P sponsorships started more than 1.5 years ago whose
        # sponsor hasn't written a letter in the last 545 days.
        limit = fields.Datetime.now() - relativedelta(days=545)
        wrprs = self.search(
            [
                ("type", "=", "SWP"),
                ("state", "=", "active"),
                ("start_date", "<=", limit),
            ]
        )
        wrote_recently = self.env["correspondence"].read_group(
            [
                ("sponsorship_id", "in", wrprs.ids),
                ("direction", "=", "Supporter To Beneficiary"),
                ("scanned_date", ">=", limit.date()),
            ],
            ["sponsorship_id"],
            ["sponsorship_id"],
        )
        wrote_ids = {group["sponsorship_id"][0] for group in wrote_recently}

        letter_reminder = self.env.ref(
            "partner_communication_switzerland.sponsorship_wrpr_reminder"
        )
        eligible = wrprs.filtered(lambda w: w.id not in wrote_ids)

        # At most one letter-writing reminder per correspondent per month.
        recent_reminders = self.env["partner.communication.job"].search(
            [
                ("config_id", "=", letter_reminder.id),
                ("partner_id", "in", eligible.mapped("correspondent_id").ids),
                ("state", "!=", "cancel"),
                ("create_date", ">=", fields.Datetime.now() - relativedelta(months=1)),
            ]
        )
        reminded_partners = set(recent_reminders.mapped("partner_id").ids)

        for wrpr in eligible:
            correspondent = wrpr.correspondent_id
            if correspondent.id in reminded_partners:
                continue
            reminded_partners.add(correspondent.id)
            wrpr.with_delay_sh(
                "send_communication",
                letter_reminder,
                channel="root.partner_communication",
                identity_key=f"{wrpr._name}.send_wrpr_letter_reminder.{wrpr.id}",
                priority=50,
            )
        return True

    @api.model
    def send_wrpr_contribution_reminder(self):
        wrprs = self.search(
            [
                ("type", "=", "SWP"),
                ("state", "=", "active"),
                ("correspondent_id.mobile", "!=", False),
                ("correspondent_id.lang", "not in", ["it_IT", "en_US"]),
                ("total_amount", ">", 0),
                ("invoice_line_ids.payment_state", "!=", "paid"),
            ]
        )
        contribution_reminder = self.env.ref(
            "partner_communication_switzerland.wrpr_contribution_reminder_config"
        )
        comms = self.env["partner.communication.job"]
        first_reminder = comms
        sub_reminders = comms
        one_month_ago = fields.Date.today() - relativedelta(months=1)
        for wrpr in wrprs.filtered(
            lambda w: not w.last_paid_invoice_date
            and w.invoice_line_ids[:1].due_date < one_month_ago
        ):
            already_reminded = comms.search_count(
                [
                    ("config_id", "=", contribution_reminder.id),
                    ("partner_id", "=", wrpr.partner_id.id),
                    ("object_ids", "like", wrpr.id),
                    ("state", "=", "done"),
                ]
            )
            job = wrpr.send_communication(contribution_reminder, correspondent=False)
            if already_reminded:
                sub_reminders += job
            else:
                first_reminder += job
        sub_reminders.write({"send_mode": "physical"})
        # first_reminder.send()  (not sure if we want to send it automatically)
        return True

    ##########################################################################
    #                             PRIVATE METHODS                            #
    ##########################################################################
    def _new_dossier(self):
        """Sends the dossier of the new sponsorship to both payer and correspondent."""
        for spo in self:
            if spo.correspondent_id.id != spo.partner_id.id:
                corresp = spo.correspondent_id
                payer = spo.partner_id
                if corresp.contact_address != payer.contact_address:
                    spo._send_new_dossier()
                    spo._send_new_dossier(correspondent=False)
                    continue
            spo._send_new_dossier()

    def _send_new_dossier(self, correspondent=True):
        """
        Sends the New Dossier communications if it wasn't already sent for
        this sponsorship.
        :param correspondent: True if communication is sent to correspondent
        :return: None
        """
        self.ensure_one()

        # This pushes the new 'waiting' state and payment mode from Python cache to SQL
        self.flush_recordset(["state", "payment_mode_id"])
        (self.partner_id | self.correspondent_id).flush_recordset()

        swiss = "partner_communication_switzerland."
        common = "partner_communication_compassion."
        new_dossier = self.env.ref(swiss + "config_onboarding_sponsorship_confirmation")
        print_dossier = self.env.ref(common + "planned_dossier")
        wrpr_welcome = self.env.ref(swiss + "config_wrpr_welcome")
        transfer = self.env.ref(common + "new_dossier_transfer")
        child_picture = self.env.ref(swiss + "config_onboarding_photo_by_post")
        survival_config = self.env.ref(swiss + "csp_1") + self.env.ref(swiss + "csp_2a")
        cc_welcome = self.env.ref(swiss + "cc_welcome_rule")
        partner = self.correspondent_id if correspondent else self.partner_id
        if self.sub_proposal_date or self.parent_id.sds_state == "sub":
            # No automated communication in this case. The staff can manually send
            # the SUB Accept communication when appropriate
            return True
        elif self.origin_id.type == "transfer":
            configs = transfer
        elif self.type == "M2M":
            # Compassion Communities members never receive the child dossier, the
            # welcome rule prints itself when the partner has no email.
            configs = cc_welcome
        elif (
            self.type == "SWP"
            and partner.mobile
            and partner.global_communication_delivery_preference != "physical"
        ):
            # Young Write&Pray sponsors often only have a mobile: the welcome
            # is sent by SMS, no email is needed.
            configs = wrpr_welcome + child_picture
        elif (
            not partner.email
            or partner.global_communication_delivery_preference == "physical"
        ):
            configs = print_dossier
        elif self.type == "SWP":
            configs = wrpr_welcome + child_picture
        elif self.type == "CSP":
            configs = survival_config
        else:
            configs = new_dossier + child_picture
        for config in configs:
            already_sent = self.env["partner.communication.job"].search(
                [
                    ("partner_id", "=", partner.id),
                    ("config_id", "=", config.id),
                    ("object_ids", "like", str(self.id)),
                    ("state", "!=", "cancel"),
                ]
            )
            if not already_sent:
                try:
                    with self.env.cr.savepoint():
                        comms = self.send_communication(config, correspondent)
                        if config == wrpr_welcome:
                            comms.write({"send_mode": "sms"})
                except Exception:
                    logger.exception(
                        "Failed to send onboarding communication '%s' for "
                        "sponsorship %s, continuing with the remaining "
                        "onboarding communications.",
                        config.name,
                        self.id,
                    )
        return True
