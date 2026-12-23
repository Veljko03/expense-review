"""Read the supplied text-based invoice format without asking the model to do math."""

import csv
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError


@dataclass(frozen=True)
class Claim:
    id: str
    amount: Decimal
    description: str
    document: str


@dataclass(frozen=True)
class Item:
    label: str
    amount: Decimal


@dataclass(frozen=True)
class Invoice:
    merchant: str
    reference: str
    date: str
    items: tuple[Item, ...]
    total: Decimal

    @property
    def identity(self) -> str:
        # File names, PDF metadata and the date of submission can all differ.
        return " ".join(f"{self.merchant} {self.reference}".casefold().split())

    def model_input(self, description: str) -> dict:
        # Exclude employee, claimed amount, tax ID, address and document number.
        return {
            "description": description,
            "merchant": self.merchant,
            "type": self.reference.split(" No.")[0],
            "date": self.date,
            "items": [item.label for item in self.items],
        }


def load_claims(path: Path) -> list[Claim]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        required = {"id", "amount_eur", "description", "document"}
        if not required.issubset(rows.fieldnames or []):
            raise ValueError(f"Missing columns in {path}: {required - set(rows.fieldnames or [])}")
        claims = []
        ids = set()
        for row in rows:
            claim_id = row["id"].strip()
            if not claim_id or claim_id in ids:
                raise ValueError(f"Invalid or duplicate claim ID on line {rows.line_num}")
            ids.add(claim_id)
            try:
                amount = Decimal(row["amount_eur"])
                if not amount.is_finite() or amount != amount.quantize(Decimal("0.01")):
                    raise ValueError
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise ValueError(f"Invalid amount on line {rows.line_num}") from exc
            claims.append(Claim(claim_id, amount, row["description"].strip(), row["document"]))
    if not claims:
        raise ValueError("No claims in input")
    return claims


MONEY = r"-?\d+\.\d{2}"
ITEM = re.compile(rf"(.+?)\s+\d+\s+{MONEY}\s+({MONEY})")
TOTAL = re.compile(rf"TOTAL\s+({MONEY})\s+EUR")


def parse_invoice(text: str) -> Invoice:
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError("Empty PDF or image-only scan")
    reference = next((line for line in lines if " No. " in line), "")
    date = next((line for line in lines if line.startswith("Date:")), "")
    if not reference or not date or lines.count("Item Qty Price Amount") != 1:
        raise ValueError("Unsupported invoice header")

    items: list[Item] = []
    start = lines.index("Item Qty Price Amount") + 1
    for line in lines[start:]:
        if match := TOTAL.fullmatch(line):
            total = Decimal(match[1])
            break
        if match := ITEM.fullmatch(line):
            items.append(Item(match[1], Decimal(match[2])))
        elif items and not line.startswith("TOTAL"):
            # Wrapped descriptions follow the numeric columns on the next line.
            last = items[-1]
            items[-1] = Item(f"{last.label} {line}", last.amount)
        else:
            raise ValueError("Unrecognized invoice line")
    else:
        raise ValueError("Missing EUR total")
    if not items or sum(item.amount for item in items) != total:
        raise ValueError("Line amounts do not reconcile with the printed total")
    return Invoice(lines[0], reference, date, tuple(items), total)


def load_invoice(folder: Path, filename: str) -> Invoice:
    path = (folder / filename).resolve()
    if path.parent != folder.resolve() or path.suffix.lower() != ".pdf":
        raise ValueError("Expected a PDF inside the documents folder")
    try:
        reader = PdfReader(path)
        return parse_invoice("\n".join(page.extract_text() for page in reader.pages))
    except (PyPdfError, OSError) as exc:
        raise ValueError(f"Cannot read {filename}") from exc
