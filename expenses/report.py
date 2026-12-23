"""Build a self-contained, local review page. No server or remote assets."""

import json
from dataclasses import asdict
from pathlib import Path
from urllib.parse import quote

from .ai import Facts
from .documents import Claim, Invoice
from .policy import Limits, Result, category_totals

Evidence = tuple[Claim, Invoice, Facts, Result]


def write_report(path: Path, evidence: list[Evidence], limits: Limits) -> None:
    rows = []
    for claim, invoice, facts, result in evidence:
        rows.append(
            {
                **asdict(result),
                "merchant": invoice.merchant,
                "identity": invoice.identity,
                "reference": invoice.reference,
                "date": invoice.date,
                "description": claim.description,
                "claimed": f"{claim.amount:.2f}",
                "pdf": "documents/" + quote(claim.document, safe=""),
                "purpose": facts.purpose,
                "items": [
                    [item.label, kind, f"{item.amount:.2f}"]
                    for item, kind in zip(invoice.items, facts.kinds, strict=True)
                ],
                "totals": {
                    key: f"{value:.2f}" for key, value in category_totals(invoice, facts).items()
                },
            }
        )
    template = Path(__file__).with_name("report.html.in").read_text(encoding="utf-8")
    data = json.dumps({"rows": rows, "limits": asdict(limits)}).replace("<", r"\u003c")
    path.write_text(template.replace("/*DATA*/", data), encoding="utf-8")
