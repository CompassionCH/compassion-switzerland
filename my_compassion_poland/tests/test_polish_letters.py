from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from .common import PolishOfficeCase

B2S = "Beneficiary To Supporter"


@tagged("post_install", "-at_install")
class TestPolishLetters(PolishOfficeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.polish = cls.env.ref("advanced_translation.lang_compassion_polish")
        cls.english = cls.env.ref("advanced_translation.lang_compassion_english")

    def _queue(self, letter):
        source, destination = letter._get_translation_langs()
        return self.env["translation.competence"].search(
            [
                ("source_language_id", "in", source._origin.ids),
                ("dest_language_id", "in", destination._origin.ids),
            ]
        )

    def _letter(self, partner, direction, language):
        contract = self._signup(self.polish_company)
        contract.correspondent_id = partner
        return self.env["correspondence"].new(
            {
                "sponsorship_id": contract.id,
                "partner_id": partner.id,
                "direction": direction,
                "original_language_id": language.id,
            }
        )

    def _write(
        self, company, body, spoken_languages=None, draft=None, donation=None, **vals
    ):
        """A letter written on the portal, until its dispatch.

        :param draft: the text of the saved draft, when it is not the final one
        :param donation: the company the sponsor also gives to by bank transfer
        """
        project = self.env["compassion.project"].create({"fcp_id": "PL000001"})
        if spoken_languages:
            project.field_office_id = self.env["compassion.field.office"].create(
                {
                    "name": "Office",
                    "field_office_id": "PL",
                    "spoken_language_ids": [(6, 0, spoken_languages.ids)],
                    "translated_language_ids": [(6, 0, self.english.ids)],
                }
            )
        child = self.env["compassion.child"].create(
            {
                "name": "Lesem",
                "preferred_name": "Lesem",
                "global_id": f"polish-letters-{company.id}-{len(body)}",
                "local_id": "PL0000001",
                "project_id": project.id,
            }
        )
        hold = self.env["compassion.hold"].create(
            {
                "child_id": child.id,
                "type": "E-Commerce Hold",
                "expiration_date": fields.Datetime.now() + timedelta(days=1),
            }
        )
        child.write({"state": "N", "hold_id": hold.id})
        contract = self._make_digital_contract(child=child, company=company)
        contract.partner_id.write({"lang": "pl_PL"})
        if donation:
            self._bank_donation(contract.partner_id, donation)
        generator = self.env["correspondence.s2b.generator"].create(
            {
                "name": "Letter",
                "partner_id": contract.partner_id.id,
                "child_id": child.id,
                "sponsorship_ids": [(6, 0, contract.ids)],
                "template_id": self.env["correspondence.template"]
                .create({"name": "Plain", "type": "s2b"})
                .id,
                "body": draft or body,
                "source": "mycompassion",
                **vals,
            }
        )
        generator.body = body
        generator.generate_letters_job()
        self.assertEqual(len(generator.letter_ids), 1)
        return generator.letter_ids

    def test_letter_in_polish_waits_in_its_queue(self):
        for body in (
            "Kochany Lesemie, dziękuję Ci za Twój piękny list i za rysunek. Modlę"
            " się za Ciebie i za Twoją rodzinę każdego dnia.",
            "Dziękuję za Twój list!",
        ):
            with self.subTest(body=body):
                letter = self._write(self.polish_company, body)
                self.assertEqual(letter.original_language_id, self.polish)
                self.assertEqual(
                    letter.translation_competence_id,
                    self.env.ref("my_compassion_poland.translation_polish_english"),
                )
                self.assertEqual(letter.state, "Global Partner translation queue")
                self.assertEqual(letter.translation_status, "to do")

    def test_letter_in_polish_for_an_office_speaking_spanish(self):
        """Such an office also takes English, the only way out of Polish."""
        spanish = self.env.ref("advanced_translation.lang_compassion_spanish")
        spanish.translatable = True
        letter = self._write(
            self.polish_company,
            "Dziękuję za Twój list!",
            spoken_languages=self.english | spanish,
        )
        # The languages of the office were read before the letter had its child.
        letter.invalidate_recordset()
        self.assertEqual(letter.beneficiary_language_ids[-1], spanish)
        self.assertEqual(
            self._queue(letter),
            self.env.ref("my_compassion_poland.translation_polish_english"),
        )

    def test_language_of_the_letter_wins(self):
        """Chosen by the sponsor, or recognised in the text."""
        short = self._write(
            self.polish_company,
            "Thank you!",
            language_id=self.english.id,
            my2_language_chosen=True,
        )
        self.assertEqual(short.original_language_id, self.english)
        english = self._write(
            self.polish_company,
            "Dear Lesem, thank you for your beautiful letter and for your drawing."
            " I pray for you and your family every day.",
        )
        self.assertEqual(english.original_language_id, self.english)

    def test_language_of_the_final_text_wins_over_the_draft(self):
        english = (
            "Dear Lesem, thank you for your beautiful letter and for your drawing."
            " I pray for you and your family every day."
        )
        letter = self._write(self.polish_company, "Kocham Cię!", draft=english)
        self.assertEqual(letter.original_language_id, self.polish)
        self.assertEqual(letter.translation_status, "to do")
        letter = self._write(self.polish_company, english, draft="Kocham Cię!")
        self.assertEqual(letter.original_language_id, self.english)

    def test_office_of_the_sponsorship_counts_for_a_donor_of_both(self):
        letter = self._write(
            self.polish_company, "Kocham Cię!", donation=self.swiss_company
        )
        self.assertEqual(letter.original_language_id, self.polish)
        letter = self._write(
            self.swiss_company, "Dziękuję!", donation=self.polish_company
        )
        self.assertEqual(letter.original_language_id, self.english)

    def test_short_letter_of_the_swiss_office_is_unchanged(self):
        letter = self._write(self.swiss_company, "Dziękuję!")
        self.assertEqual(letter.original_language_id, self.english)

    def test_new_contact_in_polish_speaks_polish(self):
        sponsor = self.env["res.partner"].create({"name": "Jan", "lang": "pl_PL"})
        self.assertIn(self.polish, sponsor.spoken_lang_ids)

    def test_letter_of_a_child_goes_to_a_polish_queue(self):
        sponsor = self.env["res.partner"].create({"name": "Jan", "lang": "pl_PL"})
        for name in ("english", "spanish", "portuguese", "french"):
            language = self.env.ref(f"advanced_translation.lang_compassion_{name}")
            if name != "english" and not language.translatable:
                # Turned on by the modules of the Swiss office.
                language.translatable = True
            self.assertEqual(
                self._queue(self._letter(sponsor, B2S, language)),
                self.env.ref(f"my_compassion_poland.translation_{name}_polish"),
            )

    def test_contact_registered_in_polish_later_reads_polish(self):
        sponsor = self.env["res.partner"].create({"name": "Jan", "lang": "en_US"})
        self.assertNotIn(self.polish, sponsor.spoken_lang_ids)
        sponsor.lang = "pl_PL"
        self.assertIn(self.polish, sponsor.spoken_lang_ids)

    def test_letter_of_a_child_is_translated_for_a_sponsor_who_has_english_too(self):
        """English stays on the file of a contact created in English."""
        text = (
            "Dear sponsor, thank you for your letter. I am in good health and I"
            " play football with my friends every day after school."
        )
        for company, waits in (
            (self.polish_company, True),
            (self.swiss_company, False),
        ):
            contract = self._signup(company)
            contract.partner_id.spoken_lang_ids = self.english | self.polish
            letter = self.env["correspondence"].create(
                {
                    "sponsorship_id": contract.id,
                    "direction": B2S,
                    "original_language_id": self.english.id,
                    "original_text": text,
                    "english_text": text,
                }
            )
            letter.publish_b2s_letter()
            self.assertEqual(letter.translation_status == "to do", waits)
            self.assertEqual(letter.sponsor_needs_final_letter, waits)
            if waits:
                self.assertEqual(
                    letter.translation_competence_id,
                    self.env.ref("my_compassion_poland.translation_english_polish"),
                )
                letter.translated_text = (
                    "Drogi Opiekunie, dziękuję za Twój list. Jestem zdrowy i po"
                    " szkole codziennie gram w piłkę z kolegami."
                )
                self.assertTrue(letter._sponsor_can_read_letter())

    def test_earlier_polish_sponsors_get_polish(self):
        polish = self._signup(self.polish_company).partner_id
        swiss = self._signup(self.swiss_company).partner_id
        english = self._signup(self.polish_company, lang="en_US").partner_id
        partners = polish | swiss | english
        partners.write({"spoken_lang_ids": [(6, 0, self.english.ids)]})
        self.env["res.partner"]._my2_add_polish_spoken_language()
        self.assertEqual(polish.spoken_lang_ids, self.english | self.polish)
        self.assertEqual((swiss | english).spoken_lang_ids, self.english)
