"""Run with python -m expenses from the directory containing the input files."""

import argparse
import csv
import os
import sys
import tomllib
from collections import Counter, defaultdict
from dataclasses import asdict, fields
from pathlib import Path

import httpx
from dotenv import load_dotenv

from .ai import Classifier, ModelError
from .documents import load_claims, load_invoice
from .policy import Limits, Result, decide


def write_results(path: Path, results: list[Result]) -> None:
    temporary = path.with_suffix(".csv.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=[f.name for f in fields(Result)], lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(asdict(result) for result in results)
    temporary.replace(path)


def run(model: Classifier, limits: Limits, output: Path, report: bool) -> None:
    claims = load_claims(Path("claims.csv"))
    invoices = []
    groups = defaultdict(list)
    for claim in claims:
        try:
            invoice = load_invoice(Path("documents"), claim.document)
        except ValueError as exc:
            raise ValueError(f"Claim {claim.id}: {exc}") from exc
        invoices.append(invoice)
        groups[invoice.identity].append(claim.id)

    results = []
    evidence = []
    for claim, invoice in zip(claims, invoices, strict=True):
        print(f"[{len(results) + 1}/{len(claims)}] Claim {claim.id}", end=" ", flush=True)
        facts = model.classify(invoice.model_input(claim.description))
        duplicates = [i for i in groups[invoice.identity] if i != claim.id]
        row = decide(claim, invoice, facts, limits, duplicates)
        results.append(row)
        evidence.append((claim, invoice, facts, row))
        print(f"{row.category} {row.amount_eur} EUR  {row.decision}")

    write_results(output, results)
    print(f"\n{output}: {len(results)} claims | {len(groups)} unique documents")
    print(" | ".join(f"{k}: {v}" for k, v in Counter(r.decision for r in results).items()))
    print(f"API attempts: {model.requests} | Cache hits: {model.hits}")
    if report:
        from .report import write_report

        write_report(Path("report.html"), evidence, limits)
        print("Open report.html in a browser to inspect each decision.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Review expense claims and their PDF evidence.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--offline", action="store_true", help="Only use previously validated model responses"
    )
    mode.add_argument("--refresh", action="store_true", help="Reclassify even on a cache hit")
    parser.add_argument(
        "--report", action="store_true", help="Also write an interactive local report.html"
    )
    parser.add_argument("--output", type=Path, default=Path("results.csv"))
    parser.add_argument("--policy", type=Path, default=Path("policy.toml"))
    args = parser.parse_args()
    load_dotenv(".env")
    try:
        if (
            args.output.suffix.lower() != ".csv"
            or args.output.resolve() == Path("claims.csv").resolve()
        ):
            raise ValueError("Use a CSV output file different from claims.csv")
        with args.policy.open("rb") as stream:
            config = tomllib.load(stream)
        try:
            limits = Limits(**config)
        except TypeError as exc:
            raise ValueError(f"Invalid policy: {exc}") from exc
        with httpx.Client(timeout=60) as client:
            model = Classifier(
                client,
                os.getenv("GEMINI_API_KEY", ""),
                os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest"),
                int(os.getenv("REQUESTS_PER_MINUTE", "12")),
                Path(".cache"),
                offline=args.offline,
                refresh=args.refresh,
            )
            run(model, limits, args.output, args.report)
    except (OSError, ValueError, ModelError) as exc:
        print(f"\nStopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
