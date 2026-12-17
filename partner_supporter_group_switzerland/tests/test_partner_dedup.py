#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.tests import TransactionCase, tagged

from ..hooks import _group_title_ids
from ..tools.partner_dedup import clean_duplicates


@tagged("post_install", "-at_install")
class TestPartnerDedup(TransactionCase):
    """Cleanup of the duplicates run by the install hook (roadmap D6.7)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(
            context=dict(
                cls.env.context, tracking_disable=True, queue_job__no_delay=True
            )
        )
        cls.partners = cls.env["res.partner"]
        cls.mister = cls.env.ref("base.res_partner_title_mister")
        cls.madam = cls.env.ref("base.res_partner_title_madam")

    def _person(self, firstname, lastname, **vals):
        partner = self.env["res.partner"].create(
            {"firstname": firstname, "lastname": lastname, **vals}
        )
        self.partners |= partner
        return partner

    def _clean(self):
        clean_duplicates(self.env, _group_title_ids(self.env), self.partners.ids)
        self.env.invalidate_all()

    def _sponsor(self, partner):
        group = self.env["recurring.contract.group"].create({"partner_id": partner.id})
        self.env["recurring.contract"].create(
            {"partner_id": partner.id, "group_id": group.id, "type": "S"}
        )

    def test_redundant_children(self):
        anna = self._person(
            "Anna", "Dedupa", email="anna@dedupa.ch", street="Rue 1", zip="1000"
        )
        empty = self._person(
            "Anna", "Dedupa", parent_id=anna.id, type="other", email="anna@dedupa.ch"
        )
        own_email = self._person(
            "Anna", "Dedupa", parent_id=anna.id, type="email_alias", email="a@d.ch"
        )
        own_address = self._person(
            "Anna", "Dedupa", parent_id=anna.id, type="other", street="Rue 9"
        )
        self._clean()
        self.assertFalse(empty.active)
        self.assertTrue(own_email.active)
        self.assertTrue(own_address.active)
        self.assertTrue(anna.active)

    def test_members_of_group(self):
        family = self.env.ref("partner_compassion.res_partner_title_family")
        group = self._person(
            "Karin und Martin", "Gruppa", title=family.id, street="Weg 2", zip="3000"
        )
        karin = self._person("Karin", "Gruppa", street="weg  2", zip="3000")
        elsewhere = self._person("Lea", "Gruppa", street="Weg 5", zip="3000")
        self._clean()
        self.assertEqual(karin.parent_id, group)
        self.assertEqual(karin.type, "contact")
        self.assertFalse(elsewhere.parent_id)

    def test_couple_sharing_email(self):
        martin = self._person(
            "Martin",
            "Coupla",
            title=self.mister.id,
            email="coupla@example.ch",
            street="Gasse 3",
            zip="8000",
            city="Zürich",
        )
        ruth = self._person(
            "Ruth", "Coupla", title=self.madam.id, email="coupla@example.ch"
        )
        self._clean()
        group = martin.parent_id
        self.assertTrue(group)
        self.assertEqual(ruth.parent_id, group)
        self.assertEqual(group.partner_kind, "supporter_group")
        self.assertEqual(
            group.title,
            self.env.ref("partner_compassion.res_partner_title_mister_miss"),
        )
        self.assertEqual(group.lastname, "Coupla")
        self.assertEqual(group.city, "Zürich")
        self.assertEqual(group.email, "coupla@example.ch")
        self.assertEqual(martin.commercial_partner_id, martin)

    def test_household(self):
        """Same last name and address, each with an e-mail of their own."""
        emanuel = self._person(
            "Emanuel",
            "Housa",
            title=self.mister.id,
            email="emanuel@housa.ch",
            street="Rue Hermann-Lienhard 12",
            zip="2504",
        )
        alix = self._person(
            "Alix",
            "Housa",
            title=self.madam.id,
            email="alix@housa.ch",
            street="Rue Hermann-Lienhard 12",
            zip="2504",
        )
        self._clean()
        group = emanuel.parent_id
        self.assertTrue(group)
        self.assertEqual(alix.parent_id, group)
        self.assertEqual(group.street, "Rue Hermann-Lienhard 12")
        self.assertFalse(group.email)
        self.assertEqual(alix.email, "alix@housa.ch")

    def test_merge_same_email(self):
        paul = self._person(
            "Paul", "Mergo", email="paul@mergo.ch", street="Weg 1", zip="1200"
        )
        double = self._person("Paul", "Mergo", email="paul@mergo.ch")
        self._clean()
        self.assertFalse(double.exists())
        self.assertTrue(paul.exists())

    def test_merge_same_address_other_email(self):
        lisa = self._person(
            "Lisa", "Adresso", email="lisa@one.ch", street="Weg 1", zip="1200"
        )
        double = self._person(
            "Lisa", "Adresso", email="lisa@two.ch", street="Weg 1", zip="1200"
        )
        self._clean()
        self.assertFalse(double.exists())
        self.assertIn("lisa@two.ch", lisa.child_ids.mapped("email"))

    def test_merge_same_phone(self):
        hans = self._person("Hans", "Phono", mobile="+41 79 123 45 67", zip="1000")
        double = self._person("Hans", "Phono", phone="079 123 45 67")
        self._clean()
        self.assertTrue(hans.exists())
        self.assertFalse(double.exists())

    def test_no_merge(self):
        # Both sponsor: a review activity instead of a merge
        eva = self._person("Eva", "Sponsa", street="Weg 1", zip="1200")
        double = self._person("Eva", "Sponsa", street="Weg 1", zip="1200")
        self._sponsor(eva)
        self._sponsor(double)
        # Other birthdates: other persons
        jon = self._person(
            "Jon", "Birtho", street="Weg 1", zip="1200", birthdate_date="1980-01-01"
        )
        junior = self._person(
            "Jon", "Birtho", street="Weg 1", zip="1200", birthdate_date="2010-01-01"
        )
        self._clean()
        self.assertTrue(double.exists())
        self.assertTrue(eva.activity_ids | double.activity_ids)
        self.assertTrue(jon.exists())
        self.assertTrue(junior.exists())
