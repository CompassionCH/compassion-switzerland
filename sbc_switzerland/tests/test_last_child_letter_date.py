from datetime import date, datetime

from odoo.tests import TransactionCase

PUBLISHED = "Published to Global Partner"
B2S = "Beneficiary To Supporter"
S2B = "Supporter To Beneficiary"


class TestLastChildLetterDate(TransactionCase):
    """The date the rule "no child letter for 1 year" counts from (T3636).

    In-memory records: a persisted sponsorship needs BaseSponsorshipTest, whose
    setUpClass is broken (see sbc_compassion test_letter_language_verdict).
    """

    def _sponsorship(self, letters):
        return self.env["recurring.contract"].new(
            {
                "start_date": datetime(2025, 1, 10, 9, 0),
                "correspondence_ids": [
                    (
                        0,
                        0,
                        {"direction": direction, "state": state, "status_date": when},
                    )
                    for direction, state, when in letters
                ],
            }
        )

    def test_no_letter_gives_start_date(self):
        self.assertEqual(
            self._sponsorship([]).last_child_letter_date, date(2025, 1, 10)
        )

    def test_last_published_child_letter(self):
        sponsorship = self._sponsorship(
            [
                (B2S, PUBLISHED, datetime(2025, 4, 1)),
                (B2S, PUBLISHED, datetime(2025, 9, 15)),
            ]
        )
        self.assertEqual(sponsorship.last_child_letter_date, date(2025, 9, 15))

    def test_unpublished_and_sponsor_letters_do_not_count(self):
        sponsorship = self._sponsorship(
            [
                (B2S, PUBLISHED, datetime(2025, 4, 1)),
                (B2S, "Global Partner translation queue", datetime(2025, 10, 1)),
                (S2B, PUBLISHED, datetime(2025, 11, 1)),
            ]
        )
        self.assertEqual(sponsorship.last_child_letter_date, date(2025, 4, 1))
