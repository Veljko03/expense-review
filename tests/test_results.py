"""Check the public output contract and compare runs without sending claims anywhere."""

import csv
import re
import sys
from collections import Counter
from pathlib import Path
from unittest import TestCase

CATEGORIES = {"meal", "transport", "accommodation", "equipment", "software", "services", "other"}
DECISIONS = {"APPROVED", "REJECTED", "MANUAL_REVIEW"}


def read(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["id", "category", "amount_eur", "decision", "reasoning"]:
            raise ValueError(f"Unexpected columns in {path}")
        rows = list(reader)
    if not rows or len({row["id"] for row in rows}) != len(rows):
        raise ValueError(f"Empty results or duplicate IDs in {path}")
    for row in rows:
        if (
            not row["id"]
            or row["category"] not in CATEGORIES
            or row["decision"] not in DECISIONS
            or not re.fullmatch(r"-?\d+\.\d{2}", row["amount_eur"])
            or not row["reasoning"].strip()
        ):
            raise ValueError(f"Malformed result for claim {row['id']}")
    return {r["id"]: r for r in rows}


def differences(baseline, candidate):
    for claim_id in sorted(baseline.keys() | candidate.keys()):
        before, after = baseline.get(claim_id), candidate.get(claim_id)
        if not before or not after:
            yield (
                claim_id,
                "row",
                "present" if before else "absent",
                "present" if after else "absent",
            )
            continue
        for field in ["category", "amount_eur", "decision"]:
            if before[field] != after[field]:
                yield claim_id, field, before[field], after[field]


class ResultTests(TestCase):
    def test_submission_contract(self):
        submitted = read("results.csv")
        self.assertEqual(len(submitted), 40)
        if Path("claims.csv").exists():
            with open("claims.csv", encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(list(submitted), [c["id"] for c in csv.DictReader(stream)])

    def test_detects_new_approval_even_if_text_changes(self):
        before = {
            "category": "meal",
            "amount_eur": "80.01",
            "decision": "REJECTED",
            "reasoning": "A",
        }
        after = before | {"decision": "APPROVED", "reasoning": "B"}
        self.assertEqual(
            list(differences({"1": before}, {"1": after})),
            [("1", "decision", "REJECTED", "APPROVED")],
        )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: python tests/test_results.py results.csv candidate.csv")
    changes = list(differences(read(sys.argv[1]), read(sys.argv[2])))
    for claim_id, field, old, new in changes:
        print(f"#{claim_id} {field}: {old} -> {new}")
    print(f"{len(changes)} changes", dict(Counter(field for _, field, _, _ in changes)))
    sys.exit(1 if changes else 0)
