from decimal import Decimal
from unittest import TestCase

from expenses.ai import Facts
from expenses.documents import Claim, Invoice, Item
from expenses.policy import Limits, decide


def review(lines, *, purpose="business", client=False, name="", claimed=None, duplicates=None):
    items = tuple(Item(label, Decimal(price)) for label, price, kind in lines)
    invoice = Invoice("Shop", "INVOICE No. 1", "Date: today", items, sum(i.amount for i in items))
    claim = Claim("1", Decimal(claimed) if claimed else invoice.total, "Example", "sample.pdf")
    facts = Facts(
        kinds=[kind for _, _, kind in lines], purpose=purpose, client_meal=client, client_name=name
    )
    return decide(claim, invoice, facts, Limits(30, 80, 120, 200), duplicates or [])


class PolicyTests(TestCase):
    def test_inclusive_limits_and_one_cent_over(self):
        for kind, limit in [("meal", 30), ("equipment", 200), ("software", 200), ("services", 200)]:
            with self.subTest(kind=kind):
                self.assertEqual(review([("Item", str(limit), kind)]).decision, "APPROVED")
                over = review([("Item", f"{limit}.01", kind)])
                self.assertEqual(over.decision, "REJECTED" if kind == "meal" else "MANUAL_REVIEW")

    def test_client_name_and_limit(self):
        for amount, name, expected in [
            ("80", "Acme", "APPROVED"),
            ("80.01", "Acme", "REJECTED"),
            ("45", "", "REJECTED"),
            ("45", "Client", "REJECTED"),
            ("45", "the customer", "REJECTED"),
            ("45", "N/A", "REJECTED"),
            ("45", "Client Solutions GmbH", "APPROVED"),
        ]:
            with self.subTest(amount=amount, name=name):
                self.assertEqual(
                    review([("Lunch", amount, "meal")], client=True, name=name).decision, expected
                )

    def test_conflict_does_not_blame_the_first_item(self):
        row = review(
            [("Keyboard", "40", "equipment"), ("Game", "10", "software")], purpose="conflict"
        )
        self.assertEqual(row.decision, "REJECTED")
        self.assertNotIn("Keyboard", row.reasoning)

    def test_alcohol_on_a_small_line_still_blocks_client_meal(self):
        row = review([("Dinner", "45", "meal"), ("Wine", "5", "alcohol")], client=True, name="Acme")
        self.assertEqual((row.category, row.decision), ("meal", "REJECTED"))

    def test_both_duplicate_claims_are_held(self):
        for other in ["earlier", "later"]:
            row = review([("Train", "15", "public_transport")], duplicates=[other])
            self.assertEqual(row.decision, "MANUAL_REVIEW")
            self.assertIn(other, row.reasoning)

    def test_public_transport_does_not_override_amount_mismatch(self):
        line = [("Single ticket", "10", "public_transport")]
        self.assertEqual(review(line, purpose="unclear").decision, "APPROVED")
        row = review(line, claimed="30")
        self.assertEqual(
            (row.category, row.amount_eur, row.decision), ("transport", "10.00", "REJECTED")
        )
        self.assertIn("30.00", row.reasoning)

    def test_business_purpose(self):
        for purpose, decision in [
            ("personal", "REJECTED"),
            ("conflict", "REJECTED"),
            ("unclear", "MANUAL_REVIEW"),
            ("business", "APPROVED"),
        ]:
            with self.subTest(purpose=purpose):
                self.assertEqual(
                    review([("Ride", "14", "taxi")], purpose=purpose).decision, decision
                )

    def test_credit_is_not_a_low_value_purchase(self):
        row = review([("Returned keyboard", "-89", "equipment")])
        self.assertEqual((row.amount_eur, row.decision), ("-89.00", "MANUAL_REVIEW"))

    def test_room_limit_excludes_incidentals(self):
        row = review(
            [
                ("Room 1 night", "120", "accommodation"),
                ("Dinner", "18", "meal"),
                ("Parking", "10", "transport"),
            ]
        )
        self.assertEqual(
            (row.category, row.amount_eur, row.decision), ("accommodation", "148.00", "APPROVED")
        )
        self.assertIn("120.00", row.reasoning)

    def test_never_hide_an_expensive_night_in_an_average(self):
        row = review(
            [("Room 1 night", "90", "accommodation"), ("Room 1 night", "150", "accommodation")]
        )
        self.assertEqual(row.decision, "REJECTED")
        self.assertEqual(review([("Room 2 nights", "240", "accommodation")]).decision, "APPROVED")
        self.assertEqual(review([("Room", "80", "accommodation")]).decision, "MANUAL_REVIEW")

    def test_largest_category_sum_not_largest_line_or_item_count(self):
        row = review(
            [("Tool", "95", "software"), ("Desk", "80", "equipment"), ("Lamp", "35", "equipment")]
        )
        self.assertEqual(
            (row.category, row.amount_eur, row.decision), ("equipment", "210.00", "MANUAL_REVIEW")
        )

    def test_ties_and_uncovered_expenses_need_review(self):
        self.assertEqual(review([("A", "10", "other")]).decision, "MANUAL_REVIEW")
        self.assertEqual(
            review([("A", "10", "equipment"), ("B", "10", "software")]).decision, "MANUAL_REVIEW"
        )
