from odoo.tests import tagged

from .common import PolishOfficeCase

S2B = "Supporter To Beneficiary"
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

    def test_letter_in_polish_goes_to_its_queue(self):
        sponsor = self.env["res.partner"].create({"name": "Jan", "lang": "pl_PL"})
        self.assertIn(self.polish, sponsor.spoken_lang_ids)
        detected = self.env["langdetect"].detect_language(
            "Kochany Lesemie, dziękuję Ci za Twój piękny list i za rysunek. Modlę"
            " się za Ciebie i za Twoją rodzinę każdego dnia."
        )
        self.assertEqual(detected, self.polish)
        self.assertTrue(detected.translatable)
        self.assertEqual(
            self._queue(self._letter(sponsor, S2B, detected)),
            self.env.ref("my_compassion_poland.translation_polish_english"),
        )

    def test_letter_of_a_child_goes_to_a_polish_queue(self):
        sponsor = self.env["res.partner"].create({"name": "Jan", "lang": "pl_PL"})
        for name in ("english", "spanish", "portuguese", "french"):
            language = self.env.ref(f"advanced_translation.lang_compassion_{name}")
            language.translatable = True
            self.assertEqual(
                self._queue(self._letter(sponsor, B2S, language)),
                self.env.ref(f"my_compassion_poland.translation_{name}_polish"),
            )

    def test_earlier_polish_sponsors_get_polish(self):
        polish = self._signup(self.polish_company).partner_id
        swiss = self._signup(self.swiss_company).partner_id
        english = self._signup(self.polish_company, lang="en_US").partner_id
        partners = polish | swiss | english
        partners.write({"spoken_lang_ids": [(6, 0, self.english.ids)]})
        self.env["res.partner"]._my2_add_polish_spoken_language()
        self.assertEqual(polish.spoken_lang_ids, self.english | self.polish)
        self.assertEqual((swiss | english).spoken_lang_ids, self.english)
