##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import re

from odoo import models

# Leading prepositions and articles that join `thanks_name` to the sentence of a
# thank you letter ("for the general fund", "pour le fonds", "für den Fonds",
# "per il fondo"). All languages are stripped together, because a translation
# left empty falls back to the English value.
_LEADING_WORDS = (
    # en
    "for",
    "to",
    "the",
    "a",
    "an",
    # fr
    "pour",
    "le",
    "la",
    "les",
    "un",
    "une",
    "des",
    "du",
    "de",
    # de
    "für",
    "den",
    "die",
    "das",
    "dem",
    "der",
    "ein",
    "eine",
    "einen",
    "einem",
    # it
    "per",
    "il",
    "lo",
    "i",
    "gli",
    "uno",
    "una",
)
_LEADING_WORDS_RE = re.compile(
    r"^(?:(?:{})\s+|l['’]|un['’])".format("|".join(_LEADING_WORDS)), re.IGNORECASE
)
# Words that the thank you templates replace with a value of the donation.
_TEMPLATE_PLACEHOLDERS = ("QTY_PRODUCT", "MONTHS", "ERFAHREN", "DEINE")
# Longer values are sentences written for the letters, not labels.
_MAX_LABEL_LENGTH = 60


class ProductProduct(models.Model):
    _inherit = "product.product"

    def _get_payment_slip_label(self):
        """
        Label of the product printed on a payment slip and in its QR code, in the
        language of the environment.

        It is derived from `thanks_name` without its leading preposition and
        article, so that the value written for the thank you letters can be
        reused as a standalone label. When `thanks_name` is a sentence (it
        starts with punctuation, holds a template placeholder or is too long),
        the product name is used instead.
        :return: the label (str)
        """
        self.ensure_one()
        label = (self.thanks_name or "").strip()
        if (
            not label[:1].isalnum()
            or len(label) > _MAX_LABEL_LENGTH
            or any(placeholder in label for placeholder in _TEMPLATE_PLACEHOLDERS)
        ):
            return self.name
        stripped = _LEADING_WORDS_RE.sub("", label)
        while stripped != label:
            label = stripped
            stripped = _LEADING_WORDS_RE.sub("", label)
        if not label:
            return self.name
        return label[:1].upper() + label[1:]
