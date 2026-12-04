from decimal import Decimal
from fractions import Fraction
import unittest

from simmer_master.execution.combo_review import compare_fixture_receipt, preview
from simmer_master.markets.combos import Catalog, Leg

A, B = ("0x" + a * 64 for a in "ab")
C = Catalog((Leg(A, ("1", "2"), (Decimal(".2"), Decimal(".8"))),
             Leg(B, ("3", "4"), (Decimal(".75"), Decimal(".25")))), None, "local_fixture")
CHOSEN = [(A, "YES"), (B, "NO")]


class TestComboPreview(unittest.TestCase):
    def test_exact_preview_is_not_a_quote(self):
        plan = preview(C, CHOSEN, "10.000001")
        self.assertEqual(preview(C, CHOSEN[::-1], "10.000001"), plan)
        self.assertEqual(plan.model_price, Fraction(1, 20))
        self.assertEqual(plan.gross_model_payout_sim, Fraction("200.000020"))
        self.assertFalse(plan.is_provider_quote)
        self.assertEqual(plan.balance_delta, 0)

    def test_invalid_budget_or_selection(self):
        for stake in ("NaN", "01", 1, "-10", "0", "1.0000001", "10e2"):
            with self.subTest(stake=stake), self.assertRaises(ValueError):
                preview(C, CHOSEN, stake)
        for legs in ([(A, "YES")], [(A, "YES"), (A, "NO")], [(A, "YES"), (B, "YES/NO")]):
            with self.subTest(legs=legs), self.assertRaises(ValueError):
                preview(C, legs, "10")

    def test_fixture_attribution(self):
        plan = preview(C, CHOSEN, "10")
        rows = [(A, "YES", "OBSERVED"), (B, "NO", "UNAVAILABLE")]
        first = compare_fixture_receipt(plan, rows)
        self.assertEqual(first, compare_fixture_receipt(plan, rows[::-1]))
        self.assertEqual(first["coverage"], "INCOMPLETE_FIXTURE")
        self.assertIsNone(first["atomic"])
        self.assertFalse(first["executed"])
        for bad in (rows[:1], rows[:1] * 2, rows[:1] + [(B, "YES", "OBSERVED")]):
            with self.subTest(rows=bad), self.assertRaises(ValueError):
                compare_fixture_receipt(plan, bad)
