##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools import convert_file

# An extension of the thank-you page whose anchor the page does not have.
STALE_ARCH = """<data>
  <xpath expr="//div[hasclass('mx-4')]" position="after">
    <div id="ch_pending_payment_notice"/>
  </xpath>
</data>"""


@tagged("post_install", "-at_install")
class TestThankYouViewsUpdate(TransactionCase):
    """Updating the module over a database that still holds the "All set"
    notice under the thank-you page, with an xpath that page does not match.
    """

    def test_update_moves_the_all_set_notice_before_checking_the_page(self):
        notice = self.env.ref(
            "my_compassion_switzerland.my2_new_sponsorship_thank_you_pending_payment"
        )
        thank_you = self.env.ref("my_compassion.my2_new_sponsorship_thank_you_page")
        all_set = self.env.ref("my_compassion.my2_new_sponsorship_all_set")
        # Written in SQL: the ORM checks the arch and would refuse it.
        self.env.cr.execute(
            """
            UPDATE ir_ui_view
               SET inherit_id = %s, arch_db = jsonb_build_object('en_US', %s)
             WHERE id = %s
            """,
            [thank_you.id, STALE_ARCH, notice.id],
        )
        self.env.invalidate_all()

        convert_file(
            self.env,
            "my_compassion_switzerland",
            "templates/my2_new_sponsorship_thank_you.xml",
            {},
            mode="update",
            kind="data",
        )

        self.assertEqual(notice.inherit_id, all_set)
        self.assertIn("//div[hasclass('ns-aside-item')]", notice.arch_db)
        self.assertIn(
            "my_compassion_switzerland.my2_ch_pending_payment_notice", notice.arch_db
        )
        self.assertNotIn("hasclass('mx-4')", notice.arch_db)
        page_notice = self.env.ref(
            "my_compassion_switzerland.my2_new_sponsorship_thank_you_page_pending_payment"
        )
        self.assertEqual(page_notice.inherit_id, thank_you)
        # The page and its extensions combine without an unmatched xpath.
        thank_you._get_combined_arch()
