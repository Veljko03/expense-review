from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from expenses.documents import load_claims, load_invoice, parse_invoice

TEXT = """Corner Cafe
Tax ID 123456
RECEIPT No. 55
Date: 15 Jan 2026
Item Qty Price Amount
Sparkling water 2 2.03 4.06
with lemon
Pasta 1 10.69 10.69
TOTAL 14.75 EUR
VAT included"""


class DocumentTests(TestCase):
    def test_wrapping_and_extended_price(self):
        invoice = parse_invoice(TEXT)
        self.assertEqual(invoice.items[0].label, "Sparkling water with lemon")
        self.assertEqual(invoice.items[0].amount, Decimal("4.06"))
        self.assertEqual(invoice.total, Decimal("14.75"))
        data = str(invoice.model_input("Work lunch"))
        self.assertNotIn("123456", data)
        self.assertNotIn("14.75", data)

    def test_identity_uses_issuer_and_reference(self):
        key = parse_invoice(TEXT).identity
        self.assertEqual(key, parse_invoice(TEXT.replace("Cafe", "CAFE")).identity)
        self.assertNotEqual(key, parse_invoice(TEXT.replace("55", "56")).identity)
        self.assertNotEqual(key, parse_invoice(TEXT.replace("Corner", "Other")).identity)

    def test_unreconciled_or_unsupported_pdf_never_becomes_an_approval(self):
        for value in ["", TEXT.replace("14.75", "14.74"), TEXT.replace("EUR", "USD")]:
            with self.assertRaises(ValueError):
                parse_invoice(value)

    def test_files_must_be_in_input_folder(self):
        with self.assertRaisesRegex(ValueError, "inside"):
            load_invoice(Path("documents"), "../outside.pdf")

    def test_csv_quotes_and_duplicate_ids(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "claims.csv"
            header = "id,amount_eur,description,document\n"
            line = '42,15.00,"Dinner, company trip",one.pdf\n'
            path.write_text(header + line, encoding="utf-8-sig")
            self.assertEqual(load_claims(path)[0].description, "Dinner, company trip")
            path.write_text(header + line + line, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                load_claims(path)
