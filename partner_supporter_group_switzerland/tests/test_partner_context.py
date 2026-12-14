#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPartnerContext(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        partner_obj = cls.env["res.partner"]
        cls.thomas = partner_obj.create({"firstname": "Thomas", "lastname": "Zingg"})
        cls.church = partner_obj.create(
            {"name": "Evangelical Church of Bochud", "partner_kind": "church"}
        )
        cls.env["res.partner.relation"].create(
            {
                "left_partner_id": cls.thomas.id,
                "right_partner_id": cls.church.id,
                "type_id": cls.env.ref(
                    "partner_supporter_group_switzerland.relation_type_board_member"
                ).id,
            }
        )
        cls.form_view = cls.env.ref(
            "partner_supporter_group_switzerland.view_partner_form_context"
        )

    def test_contacts_menu_opens_context_form(self):
        self.assertEqual(
            self.env.ref("contacts.action_contacts_view_form").view_id, self.form_view
        )
        supporters = self.env.ref("partner_compassion.action_partner_supporter_form")
        self.assertEqual(
            [mode for _view, mode in supporters.views], ["list", "kanban", "form"]
        )
        self.assertEqual(dict(supporters.views)[self.form_view.id], "form")
        # The usual form stays the default one everywhere else
        self.assertNotEqual(
            self.env["res.partner"].get_view(view_type="form")["id"],
            self.form_view.id,
        )
        arch = self.env["res.partner"].get_view(self.form_view.id, "form")["arch"]
        self.assertIn("ctx_overview", arch)

    def test_full_form(self):
        action = self.thomas.action_open_full_form()
        self.assertEqual(action["res_id"], self.thomas.id)
        self.assertEqual(
            action["views"], [(self.env.ref("base.view_partner_form").id, "form")]
        )

    def test_overview(self):
        overview = self.thomas.get_partner_context_data("overview")
        self.assertEqual(
            set(overview), {"sponsorship", "donations", "followup", "involvement"}
        )
        self.assertEqual(overview["sponsorship"]["children"], [])
        self.assertEqual(len(overview["donations"]["years"]), 5)
        self.assertEqual(overview["donations"]["last_donations"], [])

    def test_involvement(self):
        data = self.thomas.get_partner_context_data("involvement")
        self.assertFalse(data["advocate"])
        self.assertEqual(len(data["relations"]), 1)
        relation = data["relations"][0]
        self.assertEqual(relation["other"], self.church.display_name)
        self.assertEqual(relation["influence"], "strong")
        church_data = self.church.get_partner_context_data("involvement")
        self.assertEqual(len(church_data["relations"]), 1)

    def test_followup_and_unknown_context(self):
        self.assertEqual(
            self.thomas.get_partner_context_data("followup")["requests"], []
        )
        self.assertEqual(self.thomas.get_partner_context_data("unknown"), {})
