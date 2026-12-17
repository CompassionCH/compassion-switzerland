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

    def _create_sponsorship(self, lines, contract_type="O", lang="fr_CH"):
        """Sponsorship without child holding the given (product, amount) lines,
        paid by standing order."""
        partner = self.env["res.partner"].create({"name": "Slip Sponsor", "lang": lang})
        group = self.env["recurring.contract.group"].create(
            {
                "partner_id": partner.id,
                "payment_mode_id": self.env.ref(
                    "sponsorship_switzerland.payment_mode_permanent_order"
                ).id,
                "advance_billing_months": 1,
            }
        )
        return self.env["recurring.contract"].create(
            {
                "type": contract_type,
                "partner_id": partner.id,
                "correspondent_id": partner.id,
                "group_id": group.id,
                "source_id": self.env["utm.source"].create({"name": "Slip test"}).id,
                "contract_line_ids": [
                    (0, 0, {"product_id": product.id, "amount": amount, "quantity": 1})
                    for product, amount in lines
                ],
            }
        )

    def _slip_lines(self, sponsorship, lang="fr_CH"):
        """Amount line and subject line of the payment slip of the sponsorship."""
        date = "2050-08-01"
        payment_slip = sponsorship.group_id.with_context(lang=lang).get_communication(
            date, date, sponsorship
        )
        amount_line, subject_line = payment_slip.split("<br/>")[:2]
        return amount_line, subject_line

    def test_fund_sponsorship_slip_prints_label_without_balance(self):
        product = self._create_fund_product(
            {"en_US": "for the sponsorship fund", "fr_CH": "pour le fonds parrainage"}
        )
        balance = self.env["product.product"].create(
            {
                "name": "Sponsorship Balance",
                "default_code": "SPN_BAL",
                "type": "service",
            }
        )

        sponsorship = self._create_sponsorship([(product, 50.0), (balance, 2.0)])

        amount_line, subject_line = self._slip_lines(sponsorship)

        self.assertIn("CHF 52", amount_line)
        self.assertEqual(subject_line, "Fonds parrainage")

    def test_slip_prints_each_label_once(self):
        first = self._create_fund_product({"en_US": "for the mother and child program"})
        second = self._create_fund_product(
            {"en_US": "for the mother and child program"}
        )
        other = self._create_fund_product({"en_US": "for the medical fund"})

        sponsorship = self._create_sponsorship(
            [(first, 40.0), (second, 10.0), (other, 5.0)], lang="en_US"
        )

        amount_line, subject_line = self._slip_lines(sponsorship, lang="en_US")

        self.assertIn("CHF 55", amount_line)
        self.assertEqual(subject_line, "Mother and child program, Medical fund")

    def test_survival_sponsorship_slip_names_only_the_sponsorship(self):
        survival = self._create_fund_product(
            {
                "en_US": "for Mother and child program",
                "fr_CH": "pour le parrainage d'une maman et de son bébé",
            }
        )
        general_fund = self._create_fund_product(
            {"en_US": "for the general fund", "fr_CH": "pour le fonds général"}
        )
        sponsorship = self._create_sponsorship(
            [(survival, 62.0), (general_fund, 8.0)], contract_type="CSP"
        )
        # Flagged after the lines exist: the slot check of a survival product
        # needs interventions, which this test is not about.
        survival.product_tmpl_id.survival_sponsorship_sale = True

        amount_line, subject_line = self._slip_lines(sponsorship)

        self.assertIn("CHF 70", amount_line)
        self.assertEqual(subject_line, "Parrainage d'une maman et de son bébé")
