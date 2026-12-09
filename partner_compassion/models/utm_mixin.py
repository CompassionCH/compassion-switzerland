##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import re

from odoo import api, models
from odoo.http import request

# utm_campaign of the links of a Mailchimp email (its Google Analytics link
# tracking): "<Mailchimp campaign id>-<title of the email>"
MAILCHIMP_CAMPAIGN = re.compile(r"([0-9a-f]{10})-.*")


class UtmMixin(models.AbstractModel):
    _inherit = "utm.mixin"

    @api.model
    def _get_mailchimp_mailing(self, campaign_name):
        """Mailing imported from Mailchimp whose id starts the utm_campaign
        of the link, empty if none."""
        match = MAILCHIMP_CAMPAIGN.fullmatch((campaign_name or "").strip())
        if not match:
            return self.env["mailing.mailing"]
        # The visitor (public or portal user) can't read the mailings
        return (
            self.env["mailing.mailing"]
            .sudo()
            .with_context(active_test=False)
            .search([("mailchimp_id", "=", match.group(1))], limit=1)
        )

    def _find_or_create_record(self, model_name, name):
        """A Mailchimp email is a source (the mailing), its utm_campaign is not
        a campaign: take the campaign of the mailing (none if it has none)
        instead of creating a campaign per email."""
        if model_name == "utm.campaign":
            mailing = self._get_mailchimp_mailing(name)
            if mailing:
                return mailing.campaign_id.sudo(False)
        return super()._find_or_create_record(model_name, name)

    @api.model
    def default_get(self, fields):
        """The utm_source of a Mailchimp link is the audience (e.g. Compassion
        newsletter), the same for all the emails: take the source and the
        medium of the mailing, as for the emails sent by Odoo."""
        values = super().default_get(fields)
        if not request or (
            not self.env.is_superuser()
            and self.env.user.has_group("sales_team.group_sale_salesman")
        ):
            return values
        mailing = self._get_mailchimp_mailing(request.cookies.get("odoo_utm_campaign"))
        if mailing:
            for field_name in ("source_id", "medium_id"):
                if field_name in fields and mailing[field_name]:
                    values[field_name] = mailing[field_name].id
        return values
