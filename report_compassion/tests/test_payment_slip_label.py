##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo.tests.common import TransactionCase


class TestPaymentSlipLabel(TransactionCase):
    def _create_fund_product(self, thanks_names):
        product = self.env["product.product"].create(
            {"name": "Fund product name", "type": "service"}
        )
        for lang, thanks_name in thanks_names.items():
            self.env["res.lang"]._activate_lang(lang)
            product.with_context(lang=lang).thanks_name = thanks_name
        return product

    def test_strips_leading_preposition_and_article(self):
        product = self._create_fund_product(
            {
                "en_US": "for the sponsorship fund",
                "fr_CH": "pour de l'eau pour les enfants",
                "de_DE": "für den Patenschaftsfonds",
                "it_IT": "il fondo di sostegno",
            }
        )
        expected = {
            "en_US": "Sponsorship fund",
            "fr_CH": "Eau pour les enfants",
            "de_DE": "Patenschaftsfonds",
            "it_IT": "Fondo di sostegno",
        }
        for lang, label in expected.items():
            with self.subTest(lang=lang):
                self.assertEqual(
                    product.with_context(lang=lang)._get_payment_slip_label(), label
                )

    def test_falls_back_to_name_for_sentences(self):
        sentences = [
            "",
            ", qui permet d'apporter un soutien de QTY_PRODUCT MONTHS",
            "für QTY_PRODUCT Kinder",
            ". Il sera utilisé pour soutenir des enfants en attente.",
            "pour contribuer à la mission de Compassion de venir en aide aux "
            "enfants démunis",
        ]
        for sentence in sentences:
            with self.subTest(thanks_name=sentence):
                product = self._create_fund_product({"en_US": sentence})
                self.assertEqual(product._get_payment_slip_label(), "Fund product name")

    def test_fund_sponsorship_slip_prints_label_without_balance(self):
        product = self._create_fund_product(
            {"en_US": "for the sponsorship fund", "fr_CH": "pour le fonds parrainage"}
        )
        partner = self.env["res.partner"].create(
            {"name": "Slip Sponsor", "lang": "fr_CH"}
        )
        group = self.env["recurring.contract.group"].create(
            {
                "partner_id": partner.id,
                "payment_mode_id": self.env.ref(
                    "sponsorship_switzerland.payment_mode_permanent_order"
                ).id,
                "advance_billing_months": 1,
            }
        )
        balance = self.env["product.product"].create(
            {
                "name": "Sponsorship Balance",
                "default_code": "SPN_BAL",
                "type": "service",
            }
        )
        sponsorship = self.env["recurring.contract"].create(
            {
                "type": "O",
                "partner_id": partner.id,
                "correspondent_id": partner.id,
                "group_id": group.id,
                "source_id": self.env["utm.source"].create({"name": "Slip test"}).id,
                "contract_line_ids": [
                    (0, 0, {"product_id": product.id, "amount": 50.0, "quantity": 1}),
                    (0, 0, {"product_id": balance.id, "amount": 2.0, "quantity": 1}),
                ],
            }
        )

        date = "2050-08-01"
        payment_slip = group.with_context(lang="fr_CH").get_communication(
            date, date, sponsorship
        )

        amount_line, subject_line = payment_slip.split("<br/>")[:2]
        self.assertIn("CHF 52", amount_line)
        self.assertEqual(subject_line, "Fonds parrainage")
