from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from ..hooks import post_init_hook
from .common import POLISH_URL, SWISS_URL, PolishOfficeCase

B2S = "Beneficiary To Supporter"
LETTER = (
    "Kochany Lesemie, dziękuję Ci za Twój piękny list i za rysunek. Modlę się za"
    " Ciebie i za Twoją rodzinę każdego dnia."
)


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

    def _write(self, company, body, spoken_languages=None):
        """A letter written on the portal, until its dispatch."""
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
        generator = self.env["correspondence.s2b.generator"].create(
            {
                "name": "Letter",
                "partner_id": contract.partner_id.id,
                "child_id": child.id,
                "sponsorship_ids": [(6, 0, contract.ids)],
                "template_id": self.env["correspondence.template"]
                .create({"name": "Plain", "type": "s2b"})
                .id,
                "body": body,
                "source": "mycompassion",
            }
        )
        generator.generate_letters_job()
        self.assertEqual(len(generator.letter_ids), 1)
        return generator.letter_ids

    def test_letter_in_polish_waits_in_its_queue(self):
        letter = self._write(self.polish_company, LETTER)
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
            self.polish_company, LETTER, spoken_languages=self.english | spanish
        )
        # The languages of the office were read before the letter had its child.
        letter.invalidate_recordset()
        self.assertEqual(letter.beneficiary_language_ids[-1], spanish)
        self.assertEqual(
            self._queue(letter),
            self.env.ref("my_compassion_poland.translation_polish_english"),
        )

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

    def test_earlier_polish_sponsors_get_polish(self):
        polish = self._signup(self.polish_company).partner_id
        swiss = self._signup(self.swiss_company).partner_id
        english = self._signup(self.polish_company, lang="en_US").partner_id
        partners = polish | swiss | english
        partners.write({"spoken_lang_ids": [(6, 0, self.english.ids)]})
        post_init_hook(self.env)
        self.assertEqual(polish.spoken_lang_ids, self.english | self.polish)
        self.assertEqual((swiss | english).spoken_lang_ids, self.english)

    def test_letters_are_read_on_the_website_of_the_sponsorship(self):
        for company, url in (
            (self.polish_company, POLISH_URL),
            (self.swiss_company, SWISS_URL),
        ):
            letter = self.env["correspondence"].new(
                {"sponsorship_id": self._signup(company).id}
            )
            self.assertEqual(letter.get_base_url(), url)
