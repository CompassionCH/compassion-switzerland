#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.tests import TransactionCase, tagged

from ..hooks import _set_partner_kinds


@tagged("post_install", "-at_install")
class TestPartnerKinds(TransactionCase):
    """Kinds given to the existing partners by the install hook."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.partner_obj = cls.env["res.partner"]

    def _company(self, name, **vals):
        return self.partner_obj.create({"name": name, "is_company": True, **vals})

    def _person(self, lastname, firstname=False, **vals):
        return self.partner_obj.create(
            {"lastname": lastname, "firstname": firstname, **vals}
        )

    def _set_kinds(self):
        _set_partner_kinds(self.env)

    def test_companies(self):
        tag = self.env["res.partner.category"].create({"name": "partnerchurch"})
        partners = {
            "church": self._company("Ref. Kirchgemeinde Testwil")
            | self._company("Église évangélique du Test")
            | self._company("Test Friedenskirche")
            | self._company("Centre de Test", category_id=[(6, 0, tag.ids)]),
            "foundation": self._company("Stiftung Testwerk")
            | self._company("Fondation Pierre Test"),
            "association": self._company("Turnverein Testwil")
            | self._company("Association du Test")
            | self._company("Kiwanis-Club Testwil"),
            "organisation": self._company("Club Test GmbH")
            | self._company("Muster AG")
            | self._company("Verein Kirchen Testwil Sàrl")
            | self._company("Gemeinde Testwil")
            | self._company("Bürgergemeinde Testwil"),
        }
        self._set_kinds()
        for kind, records in partners.items():
            for partner in records:
                self.assertEqual(partner.partner_kind, kind, partner.name)
                self.assertTrue(partner.is_company)
        self.assertTrue(all(partners["church"].mapped("is_church")))

    def test_persons(self):
        couple = self._person("Test", "Karin und Martin")
        italian = self._person("Test", "Rosa e Benedetto")
        several = self._person("Test", "Estelle, Lionel et Elie")
        initial = self._person("Test", "Marie E.")
        trailing_comma = self._person("Test.com,")
        church = self._person("Église Chinoise Test")
        company = self._person("Freemont Test SA")
        email = self._person("info@association-test.ch")
        member = self._person("Test", "Anna und Paul", parent_id=couple.id)
        family = self._person(
            "Test", title=self.env.ref("partner_compassion.res_partner_title_family").id
        )
        self._set_kinds()
        for partner in couple | italian | several | family:
            self.assertEqual(partner.partner_kind, "supporter_group", partner.name)
            self.assertFalse(partner.is_company)
        for partner in initial | trailing_comma | email | member:
            self.assertEqual(partner.partner_kind, "person", partner.name)
        self.assertEqual(church.partner_kind, "church")
        self.assertTrue(church.is_company)
        self.assertTrue(church.is_church)
        self.assertEqual(company.partner_kind, "organisation")
        self.assertTrue(company.is_company)
