from odoo.tests.common import TransactionCase


class TestDescriptionLanguage(TransactionCase):
    def test_language_without_description_gets_the_english_one(self):
        child = self.env["compassion.child"].new(
            {"preferred_name": "Ana", "description_en": "<p>English child</p>"}
        )
        project = self.env["compassion.project"].new(
            {"description_en": "<p>English project</p>"}
        )
        self.assertIn(
            "English child", child.with_context(lang="pl_PL").description_left
        )
        self.assertIn("English project", project.with_context(lang="pl_PL").description)
