from unittest.mock import MagicMock, patch

from odoo.tests import TransactionCase, new_test_user, tagged

UTM_FIELDS = ["campaign_id", "source_id", "medium_id"]
MIXIN = "odoo.addons.partner_compassion.models.utm_mixin"


@tagged("post_install", "-at_install")
class TestUtmMailchimp(TransactionCase):
    """The utm_campaign of a Mailchimp link ("<id>-<title>") gives the
    campaign, the source and the medium of the mailing imported from
    Mailchimp, instead of a new campaign per email."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.campaign = cls.env["utm.campaign"].create({"name": "2610CHR test"})
        cls.mailing = cls.env["mailing.mailing"].create(
            {
                "subject": "Christmas letter FR",
                "mailchimp_id": "abcdef0123",
                "campaign_id": cls.campaign.id,
            }
        )
        cls.portal_user = new_test_user(
            cls.env, login="utm_mailchimp_portal", groups="base.group_portal"
        )

    def _default_utm(self, campaign):
        """UTM defaults of a donation made by a portal user who came by a link
        with these cookies (the website creates it with sudo)."""
        cookies = {
            "odoo_utm_campaign": campaign,
            "odoo_utm_source": "Compassion newsletter",
            "odoo_utm_medium": "email",
        }
        fake_request = MagicMock(cookies=cookies)
        with (
            patch("odoo.addons.utm.models.utm_mixin.request", fake_request),
            patch(
                "odoo.addons.partner_compassion.models.utm_mixin.request", fake_request
            ),
        ):
            return (
                self.env["sale.order"]
                .with_user(self.portal_user)
                .sudo()
                .default_get(UTM_FIELDS)
            )

    def _campaigns_named(self, name):
        return self.env["utm.campaign"].search_count([("name", "=", name)])

    def test_mailchimp_link_gives_mailing_utm(self):
        self.assertTrue(self.mailing.source_id)
        self.assertTrue(self.mailing.medium_id)
        values = self._default_utm("abcdef0123-Christmas letter FR")
        self.assertEqual(values["campaign_id"], self.campaign.id)
        self.assertEqual(values["source_id"], self.mailing.source_id.id)
        self.assertEqual(values["medium_id"], self.mailing.medium_id.id)
        self.assertFalse(self._campaigns_named("abcdef0123-Christmas letter FR"))

    def test_mailing_without_campaign_creates_none(self):
        self.mailing.campaign_id = False
        values = self._default_utm("abcdef0123-Christmas letter FR")
        self.assertFalse(values.get("campaign_id"))
        self.assertEqual(values["source_id"], self.mailing.source_id.id)
        self.assertFalse(self._campaigns_named("abcdef0123-Christmas letter FR"))

    def test_other_campaign_unchanged(self):
        # Not a mailing imported from Mailchimp: the usual UTM of the link
        values = self._default_utm("9999999999-Other email")
        campaign = self.env["utm.campaign"].browse(values["campaign_id"])
        self.assertEqual(campaign.name, "9999999999-Other email")
        source = self.env["utm.source"].browse(values["source_id"])
        self.assertEqual(source.name, "Compassion newsletter")
