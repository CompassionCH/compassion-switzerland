#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSupporterGroup(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.partner_obj = cls.env["res.partner"]
        cls.group = cls.partner_obj.create(
            {
                "partner_kind": "supporter_group",
                "lastname": "Zingg",
                "street": "chemin de Francillon 61",
                "city": "Bochud",
                "lang": "fr_CH",
            }
        )
        cls.sandra = cls.partner_obj.create(
            {
                "firstname": "Sandra",
                "lastname": "Zingg",
                "parent_id": cls.group.id,
                "type": "contact",
                "lang": "fr_CH",
            }
        )
        cls.church = cls.partner_obj.create(
            {"name": "Église évangélique de Bochud", "partner_kind": "church"}
        )

    def test_kind_and_company_flag(self):
        self.assertFalse(self.group.is_company)
        self.assertTrue(self.church.is_company)
        self.church.partner_kind = "association"
        self.assertTrue(self.church.is_company)
        self.church.partner_kind = "person"
        self.assertFalse(self.church.is_company)
        company = self.partner_obj.create({"name": "Menuiserie", "is_company": True})
        self.assertEqual(company.partner_kind, "organisation")
        company.is_company = False
        self.assertEqual(company.partner_kind, "person")
        company.company_type = "company"
        self.assertEqual(company.partner_kind, "organisation")
        self.church.partner_kind = "foundation"
        self.church.write({"is_company": True})
        self.assertEqual(self.church.partner_kind, "foundation")

    def test_kind_from_the_context(self):
        """The menus of Contacts create companies by default; the values given
        win."""
        companies = self.partner_obj.with_context(default_is_company=True)
        for vals, kind in (
            ({"name": "Menuiserie"}, "organisation"),
            ({"name": "Zingg", "is_company": False}, "person"),
            ({"name": "Zingg", "partner_kind": "supporter_group"}, "supporter_group"),
            ({"name": "Kirche", "partner_kind": "church"}, "church"),
        ):
            with self.subTest(vals=vals):
                partner = companies.create(vals)
                self.assertEqual(partner.partner_kind, kind)
                self.assertEqual(partner.is_company, kind in ("organisation", "church"))
        defaults = companies.default_get(["partner_kind", "is_company"])
        self.assertEqual(defaults, {"partner_kind": "organisation", "is_company": True})

    def test_church_has_no_church(self):
        """Also when a member of a church becomes one."""
        self.sandra.church_id = self.church
        with self.assertRaises(ValidationError):
            self.sandra.partner_kind = "church"

    def test_member_keeps_own_accounting(self):
        self.assertEqual(self.sandra.commercial_partner_id, self.sandra)
        self.assertEqual(self.group.commercial_partner_id, self.group)
        delivery = self.partner_obj.create(
            {"name": "Bureau", "parent_id": self.sandra.id, "type": "delivery"}
        )
        self.assertEqual(delivery.commercial_partner_id, self.sandra)
        work = self.partner_obj.create(
            {"firstname": "Thomas", "lastname": "Zingg", "parent_id": self.church.id}
        )
        self.assertEqual(work.commercial_partner_id, self.church)

    def test_address_copied_to_members(self):
        self.assertEqual(self.sandra.street, "chemin de Francillon 61")
        self.group.street = "rue du Temple 4"
        self.assertEqual(self.sandra.street, "rue du Temple 4")

    def test_display_name(self):
        family = self.env.ref("partner_compassion.res_partner_title_family")
        label = family.with_context(lang="fr_CH").name
        self.assertEqual(
            self.sandra.with_context(lang="fr_CH").display_name,
            f"{label} Zingg, Sandra",
        )
        work = self.partner_obj.create(
            {"firstname": "Thomas", "lastname": "Zingg", "parent_id": self.church.id}
        )
        self.assertEqual(
            work.display_name, "Église évangélique de Bochud, Thomas Zingg"
        )

    def test_person_can_be_parent(self):
        alias = self.partner_obj.create(
            {"name": "Sandra", "parent_id": self.sandra.id, "type": "other"}
        )
        self.assertEqual(alias.parent_id, self.sandra)

    def test_supporter_group_has_no_parent(self):
        with self.assertRaises(ValidationError):
            self.group.parent_id = self.church

    def test_is_church_follows_kind(self):
        self.assertTrue(self.church.is_church)
        self.church.partner_kind = "organisation"
        self.assertFalse(self.church.is_church)
        self.assertFalse(self.group.is_church)

    def test_mailing_unit(self):
        self.assertEqual(self.sandra.get_mailing_unit(), self.group)
        self.assertEqual(self.church.get_mailing_unit(), self.church)
        self.assertEqual((self.sandra | self.group).get_mailing_unit(), self.group)

    def test_company_hierarchy(self):
        denomination = self.partner_obj.create(
            {"name": "Fédération des Églises de Bochud", "partner_kind": "association"}
        )
        self.church.company_group_id = denomination
        self.assertEqual(denomination.company_group_member_count, 1)
        action = denomination.action_open_company_group_members()
        self.assertEqual(self.partner_obj.search(action["domain"]), self.church)
        with self.assertRaises(ValidationError):
            denomination.company_group_id = self.church
        with self.assertRaises(ValidationError):
            denomination.company_group_id = denomination

    def test_relation_types(self):
        work_type = self.env.ref(
            "partner_supporter_group_switzerland.relation_type_work_contact"
        )
        self.assertEqual(work_type.influence, "weak")
        board = self.env.ref(
            "partner_supporter_group_switzerland.relation_type_board_member"
        )
        self.assertEqual(board.influence, "strong")
