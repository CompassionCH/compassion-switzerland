#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from unittest.mock import patch

from odoo import Command
from odoo.tests import TransactionCase, tagged

from .. import hooks
from ..hooks import _group_title_ids, _kinds_by_rules, post_init_hook
from ..tools.partner_dedup import clean_duplicates


@tagged("post_install", "-at_install")
class TestPartnerDedup(TransactionCase):
    """Cleanup of the duplicates run by the install hook."""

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

    def test_children_with_another_name(self):
        """A child recorded under another name is someone else: it stays, also when
        it has nothing of its own. Without a first name, it is the same person."""
        anna = self._person(
            "Anna", "Dedupb", email="anna@dedupb.ch", street="Rue 1", zip="1000"
        )
        vals = {"parent_id": anna.id, "type": "other", "street": "Rue 1", "zip": "1000"}
        marc = self._person("Marc", "Dedupb", **vals)
        unnamed = self._person(False, "Dedupb", **vals)
        self._clean()
        self.assertTrue(marc.active)
        self.assertFalse(unnamed.active)

    def test_member_of_a_family_without_first_name(self):
        """A person sharing the e-mail of a family becomes its member, whether or not
        the family has a first name."""
        title = self.env.ref("partner_compassion.res_partner_title_family")
        for firstname, lastname in ((False, "Unnama"), ("Karin und Jan", "Unnamb")):
            with self.subTest(firstname=firstname):
                email = f"{lastname}@example.ch"
                family = self._person(firstname, lastname, title=title.id, email=email)
                karin = self._person("Karin", lastname, email=email)
                self._clean()
                self.assertEqual(karin.parent_id, family)

    def test_couple_without_plural_title(self):
        """A record with the first names of a couple is a family: it becomes the
        group of the persons sharing its address or its e-mail, never a member."""
        for lastname, vals in (
            ("Couplea", {"street": "Weg 3", "zip": "1300"}),
            ("Coupleb", {"email": "coupleb@example.ch"}),
        ):
            with self.subTest(vals=vals):
                couple = self._person("Karin und Martin", lastname, **vals)
                karin = self._person("Karin", lastname, **vals)
                self._clean()
                self.assertFalse(couple.parent_id)
                self.assertEqual(karin.parent_id, couple)
                self.assertEqual(
                    _kinds_by_rules(self.env, couple.ids),
                    {couple.id: "supporter_group"},
                )

    def test_same_street_of_unknown_town(self):
        """The same name and street are the same person only in the same town."""
        for lastname, vals, other_vals, same in (
            ("Towna", {"city": "Bern"}, {"city": "Thun"}, False),
            ("Townb", {}, {}, False),
            ("Townc", {"city": "Bern"}, {"city": "bern"}, True),
        ):
            with self.subTest(vals=vals, other=other_vals):
                street = {"street": "Hauptstrasse 1"}
                one = self._person("Hans", lastname, **street, **vals)
                other = self._person("Hans", lastname, **street, **other_vals)
                self._clean()
                self.assertEqual(len((one | other).exists()), 1 if same else 2)
                self.partners -= one | other

    def test_members_of_two_offices_by_different_rules(self):
        """A group without company got a member of an office by its address: the one
        of another office, matching by e-mail, stays apart."""
        other = self.env["res.company"].create({"name": "Other office"})
        title = self.env.ref("partner_compassion.res_partner_title_family")
        address = {"street": "Weg 1", "zip": "1200"}
        email = "officee@example.ch"
        family = self._person(
            "Jan und Ewa", "Officee", title=title.id, email=email, **address
        )
        jan = self._person("Jan", "Officee", company_id=self.env.company.id, **address)
        ewa = self._person("Ewa", "Officee", company_id=other.id, email=email)
        self._clean()
        self.assertEqual(jan.parent_id, family)
        self.assertFalse(ewa.parent_id)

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

    def test_merge_supporter_groups(self):
        """The other e-mail of a duplicated family becomes an alias, although the
        family already has its kind when the job runs."""
        title = self.env.ref("partner_compassion.res_partner_title_family")
        vals = {"title": title.id, "partner_kind": "supporter_group"}
        family = self._person(False, "Familio", email="one@familio.ch", **vals)
        double = self._person(False, "Familio", email="two@familio.ch", **vals)
        family._dedup_merge(double.ids)
        self.assertFalse(double.exists())
        self.assertEqual(family.partner_kind, "supporter_group")
        (alias,) = family.child_ids
        self.assertEqual(alias.email, "two@familio.ch")
        self.assertEqual(alias.type, "email_alias")
        self.assertEqual(alias.partner_kind, "person")

    def test_family_is_not_one_of_its_persons(self):
        """A family sharing the e-mail of a person is not merged with it, while two
        records of the person still are."""
        family = self._person(
            False,
            "Mixo",
            title=self.env.ref("partner_compassion.res_partner_title_family").id,
            email="mixo@example.ch",
            street="Weg 1",
            zip="1200",
        )
        sandra = self._person("Sandra", "Mixo", email="mixo@example.ch")
        double = self._person("Sandra", "Mixo", email="mixo@example.ch", zip="1200")
        self._clean()
        self.assertTrue(family.exists())
        self.assertEqual(len((sandra | double).exists()), 1)

    def test_people_linked_by_a_record_without_first_name(self):
        """Two persons are not merged through a record that matches both."""
        phone = "+41 79 123 45 67"
        unnamed = self._person(False, "Linko", email="one@linko.ch", phone=phone)
        other = self._person(False, "Linko", email="two@linko.ch", phone=phone)
        anna = self._person("Anna", "Linko", email="one@linko.ch")
        lea = self._person("Lea", "Linko", email="two@linko.ch")
        self._clean()
        partners = unnamed | other | anna | lea
        self.assertEqual(partners.exists(), partners)

    def test_members_of_several_companies(self):
        """A group without company doesn't bring together the persons of two
        offices."""
        other = self.env["res.company"].create({"name": "Other office"})
        address = {"street": "Weg 1", "zip": "1200"}
        title = self.env.ref("partner_compassion.res_partner_title_family")
        self._person(False, "Officed", title=title.id, **address)
        jan = self._person("Jan", "Officed", company_id=self.env.company.id, **address)
        ewa = self._person("Ewa", "Officed", company_id=other.id, **address)
        self._clean()
        self.assertFalse(jan.parent_id | ewa.parent_id)

    def _church_with_a_couple(self, firstname="Karin und Martin"):
        """A church counting a couple still recorded as a person, and its child
        contact. The cleanup is about to make it a supporter group."""
        church = self.env["res.partner"].create(
            {"name": "Church of Countwil", "partner_kind": "church"}
        )
        couple = self._person(firstname, "Counto", church_id=church.id)
        karin = self._person(
            "Karin", "Counto", parent_id=couple.id, church_id=church.id, type="contact"
        )
        self.assertEqual(church.church_member_count, 2)
        return church, couple, karin

    def test_church_count_after_the_install(self):
        """The whole hook, without the cleanup of the other partners."""
        church, couple, _karin = self._church_with_a_couple()
        with patch.object(hooks, "clean_duplicates"):
            post_init_hook(self.env)
        self.assertEqual(couple.partner_kind, "supporter_group")
        self.env.invalidate_all()
        self.assertEqual(church.church_member_count, 1)

    def test_fields_of_the_kind_after_the_install(self):
        """The stored fields that depend on the kind follow it: a person renamed a
        church or an organisation, and its contact."""
        firm = self._person(False, "Menuiserie Kindo SA")
        contact = self._person("Karin", "Kindo", parent_id=firm.id)
        self.assertFalse(firm.plural)
        with patch.object(hooks, "clean_duplicates"):
            post_init_hook(self.env)
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(firm.partner_kind, "organisation")
        self.assertTrue(firm.plural)
        self.assertEqual(contact.commercial_company_name, firm.name)

    def test_church_of_a_church_after_the_install(self):
        """A person that becomes a church loses its own church, whose members are
        counted again."""
        church = self.env["res.partner"].create(
            {"name": "Church of Countwil", "partner_kind": "church"}
        )
        chapel = self._person(False, "Chiesa", church_id=church.id)
        self.assertEqual(church.church_member_count, 1)
        with patch.object(hooks, "clean_duplicates"):
            post_init_hook(self.env)
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(chapel.partner_kind, "church")
        self.assertFalse(chapel.church_id)
        self.assertEqual(church.church_member_count, 0)

    def _family_double(self):
        title = self.env.ref("partner_compassion.res_partner_title_family")
        return self._person(
            False, "Counto", title=title.id, partner_kind="supporter_group"
        )

    def test_kind_of_the_staff_kept_by_the_job(self):
        """The kind chosen by the staff before the job stays, with the accounting of
        the members, whether or not something is merged."""
        group = self._person("Karin", "Counto", title=self.madam.id)
        group.partner_kind = "supporter_group"
        member = self._person("Lea", "Counto", parent_id=group.id, type="contact")
        double = self._person("Karin", "Counto")
        for duplicates in ([], double.ids):
            with self.subTest(duplicates=duplicates):
                group._dedup_merge(duplicates)
                self.env.flush_all()
                self.env.invalidate_all()
                self.assertEqual(group.partner_kind, "supporter_group")
                self.assertEqual(member.commercial_partner_id, member)
        self.assertFalse(double.exists())

    def test_kind_changed_by_the_job(self):
        """What depends on the kind follows it, when the job changes it: the title
        of the merged family goes to the record kept."""
        church, couple, karin = self._church_with_a_couple(firstname=False)
        self.assertEqual(karin.commercial_partner_id, karin.parent_id)
        couple._dedup_merge(self._family_double().ids)
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(couple.partner_kind, "supporter_group")
        self.assertEqual(church.church_member_count, 1)
        self.assertEqual(karin.commercial_partner_id, karin)

    def test_merge_same_phone(self):
        hans = self._person("Hans", "Phono", mobile="+41 79 123 45 67", zip="1000")
        double = self._person("Hans", "Phono", phone="079 123 45 67")
        self._clean()
        self.assertTrue(hans.exists())
        self.assertFalse(double.exists())

    def test_no_merge(self):
        eva = self._person("Eva", "Sponsa", street="Weg 1", zip="1200")
        double = self._person("Eva", "Sponsa", street="Weg 1", zip="1200")
        self._sponsor(eva)
        self._sponsor(double)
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

    def test_other_company(self):
        """The database is shared by two offices: their partners stay apart, and
        a new supporter group gets the company of its members."""
        other = self.env["res.company"].create({"name": "Other office"})
        address = {"street": "Weg 1", "zip": "1200"}
        ours = {**address, "company_id": self.env.company.id}
        theirs = {**address, "company_id": other.id}
        here = self._person("Ola", "Officea", **ours)
        there = self._person("Ola", "Officea", **theirs)
        man = self._person("Jan", "Officeb", **ours)
        woman = self._person("Ewa", "Officeb", **theirs)
        paul = self._person("Paul", "Officec", **ours)
        ruth = self._person("Ruth", "Officec", **address)
        self._clean()
        self.assertTrue(here.exists() and there.exists())
        self.assertFalse(man.parent_id | woman.parent_id)
        self.assertEqual(paul.parent_id, ruth.parent_id)
        self.assertEqual(paul.parent_id.company_id, self.env.company)

    def test_changed_before_the_job(self):
        """The duplicate got a sponsorship, or another company, between the
        cleanup and its job: it goes to a review, without an e-mail alias."""
        other = self.env["res.company"].create({"name": "Other office"})
        lisa = self._person(
            "Lisa", "Lato", email="lisa@one.ch", company_id=self.env.company.id
        )
        sponsor = self._person("Lisa", "Lato", email="lisa@two.ch")
        self._sponsor(sponsor)
        moved = self._person("Lisa", "Lato", email="lisa@three.ch", company_id=other.id)
        lisa._dedup_merge((sponsor | moved).ids)
        self.assertTrue(sponsor.exists() and moved.exists())
        self.assertFalse(lisa.child_ids)
        (activity,) = lisa.activity_ids
        self.assertIn("a running sponsorship", activity.note)
        self.assertIn("another company", activity.note)

    def test_corrected_before_the_job(self):
        """The staff corrected the name or the birthdate of the duplicate since the
        cleanup: it is not merged any more."""
        lisa = self._person("Lisa", "Korrekta", birthdate_date="1980-01-01")
        renamed = self._person("Lea", "Korrekta")
        born = self._person("Lisa", "Korrekta", birthdate_date="2010-01-01")
        same = self._person("Lisa", "Korrekta")
        lisa._dedup_merge((renamed | born | same).ids)
        self.assertTrue(renamed.exists() and born.exists())
        self.assertFalse(same.exists())
        (activity,) = lisa.activity_ids
        self.assertIn("another name", activity.note)
        self.assertIn("another birthdate", activity.note)

    def test_kept_partner_deleted_before_the_job(self):
        lisa = self._person("Lisa", "Weggo")
        double = self._person("Lisa", "Weggo")
        lisa.unlink()
        self.assertTrue(lisa._dedup_merge(double.ids))
        self.assertTrue(double.exists())

    def test_manual_merge_in_a_supporter_group(self):
        """The merge wizard keeps the other e-mail in an alias of the group."""
        group = self._person(
            False, "Manuelo", partner_kind="supporter_group", email="one@manuelo.ch"
        )
        double = self._person("Karin", "Manuelo", email="two@manuelo.ch")
        self.env["base.partner.merge.automatic.wizard"].create(
            {
                "partner_ids": [Command.set((group | double).ids)],
                "dst_partner_id": group.id,
            }
        ).action_merge()
        self.assertFalse(double.exists())
        (alias,) = group.child_ids
        self.assertEqual(
            (alias.email, alias.type, alias.partner_kind),
            ("two@manuelo.ch", "email_alias", "person"),
        )

    def test_failed_merge_leaves_no_alias(self):
        lisa = self._person("Lisa", "Failo", email="lisa@one.ch")
        double = self._person("Lisa", "Failo", email="lisa@two.ch")
        wizard = type(self.env["base.partner.merge.automatic.wizard"])
        with (
            patch.object(wizard, "_merge", side_effect=ValueError("no merge")),
            self.assertLogs("odoo.addons.crm_request.models.res_partner", "ERROR"),
        ):
            lisa._dedup_merge(double.ids)
        self.assertTrue(double.exists())
        self.assertFalse(lisa.child_ids)
        self.assertTrue(lisa.activity_ids)
