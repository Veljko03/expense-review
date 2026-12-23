"""Pure policy rules. No files, network or model calls during a decision."""

import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from .ai import Facts
from .documents import Claim, Invoice

Decision = Literal["APPROVED", "REJECTED", "MANUAL_REVIEW"]
CATEGORY = {"alcohol": "meal", "public_transport": "transport", "taxi": "transport"}


@dataclass(frozen=True)
class Limits:
    meal: int
    client_meal: int
    per_night: int
    purchase: int

    def __post_init__(self):
        if any(type(value) is not int or value < 0 for value in vars(self).values()):
            raise ValueError("Policy limits must be non-negative whole EUR amounts")


@dataclass(frozen=True)
class Result:
    id: str
    category: str
    amount_eur: str
    decision: Decision
    reasoning: str


def category_totals(invoice: Invoice, facts: Facts) -> dict[str, Decimal]:
    totals = defaultdict(Decimal)
    for item, kind in zip(invoice.items, facts.kinds, strict=True):
        totals[CATEGORY.get(kind, kind)] += item.amount
    return dict(totals)


def room_check(invoice: Invoice, facts: Facts, limit: int) -> tuple[int, Decimal | None]:
    """Return nights and the first excessive rate. Zero nights means missing evidence."""
    nights = 0
    for item, kind in zip(invoice.items, facts.kinds, strict=True):
        if kind != "accommodation":
            continue
        count = re.search(r"\b(\d+)\s+nights?\b", item.label, re.IGNORECASE)
        if not count or int(count[1]) == 0:
            return 0, None
        duration = int(count[1])
        nights += duration
        if item.amount > duration * limit:
            return nights, item.amount / duration
    return nights, None


def has_client_name(name: str) -> bool:
    """A role or placeholder alone does not identify a client."""
    roles = {"client", "clients", "customer", "customers", "guest", "company"}
    placeholders = {"unknown", "unnamed", "name", "na", "n", "none", "unspecified"}
    context = {"lunch", "dinner", "breakfast", "meal", "with", "business", "meeting"}
    generic = roles | placeholders | context | {"a", "an", "the", "our", "my"}
    return any(word not in generic for word in re.findall(r"[^\W\d_]+", name.casefold()))


def decide(
    claim: Claim, invoice: Invoice, facts: Facts, limits: Limits, duplicates: list[str]
) -> Result:
    totals = category_totals(invoice, facts)
    category = max(totals, key=lambda key: abs(totals[key]))
    amount = invoice.total

    def result(decision: Decision, reason: str) -> Result:
        return Result(claim.id, category, f"{amount:.2f}", decision, reason)

    # Resolve document-level exceptions before any category can grant approval.
    if duplicates:
        others = ", ".join("#" + number for number in duplicates)
        return result(
            "MANUAL_REVIEW",
            f"Same document as {others}. Check which claim is valid and prevent double payment.",
        )
    if amount < 0 or invoice.reference.startswith("CREDIT NOTE"):
        return result(
            "MANUAL_REVIEW",
            f"Credit note for EUR {amount:.2f}. Match it to the original expense and reconcile the refund.",
        )
    if claim.amount != amount:
        return result(
            "REJECTED", f"Claimed EUR {claim.amount:.2f}, but the document shows EUR {amount:.2f}."
        )
    if "alcohol" in facts.kinds:
        return result(
            "REJECTED", "The receipt includes alcohol, which is excluded even for client meals."
        )
    if facts.purpose == "personal":
        return result("REJECTED", "The items are for personal use and cannot be reimbursed.")
    if facts.purpose == "conflict":
        return result(
            "REJECTED",
            "The items on the receipt conflict with the stated business purpose.",
        )
    public = all(kind == "public_transport" for kind in facts.kinds)
    if facts.purpose == "unclear" and not public:
        if "taxi" in facts.kinds:
            time = re.search(r"Time:\s*(\d{1,2}:\d{2})", invoice.date)
            when = f" at {time[1]}" if time else ""
            return result(
                "MANUAL_REVIEW",
                f"The purpose of the ride{when} is unclear. Verify the trip time and destination against the work itinerary.",
            )
        return result(
            "MANUAL_REVIEW",
            "The business purpose is unclear. Request an itemized description and the work activity it supported.",
        )
    if list(totals.values()).count(totals[category]) > 1:
        return result(
            "MANUAL_REVIEW",
            "Two categories share the largest total. Confirm the primary category and applicable limit.",
        )

    # Check actual components. A hotel dinner is not part of the nightly room rate.
    meal = totals.get("meal", Decimal(0))
    meal_limit = limits.client_meal if facts.client_meal else limits.meal
    meal_type = "Client meal" if facts.client_meal else "Meal"
    if meal and facts.client_meal and not has_client_name(facts.client_name):
        return result("REJECTED", "Client meal claims require the client's name.")
    if meal > meal_limit:
        return result(
            "REJECTED", f"{meal_type} of EUR {meal:.2f} exceeds the EUR {meal_limit} limit."
        )

    nights, excess_rate = room_check(invoice, facts, limits.per_night)
    if "accommodation" in totals and not nights:
        return result(
            "MANUAL_REVIEW",
            "Confirm the number of nights and the room rate against the nightly limit.",
        )
    if excess_rate is not None:
        return result(
            "REJECTED",
            f"Room rate of EUR {excess_rate:.2f} per night exceeds the EUR {limits.per_night} limit.",
        )

    if category in {"equipment", "software", "services"}:
        breakdown = ""
        if len(totals) > 1:
            breakdown = f"The largest category is {category} at EUR {totals[category]:.2f}. "
        if amount > limits.purchase:
            return result(
                "MANUAL_REVIEW",
                breakdown
                + f"Verify authorization for EUR {amount:.2f}, above the EUR {limits.purchase} approval limit.",
            )
        return result(
            "APPROVED",
            breakdown
            + f"The EUR {amount:.2f} business purchase falls within the EUR {limits.purchase} limit for {category}.",
        )
    if category == "meal":
        return result(
            "APPROVED", f"{meal_type} of EUR {meal:.2f} is within the EUR {meal_limit} limit."
        )
    if category == "accommodation":
        room = totals[category]
        extras = (
            f" Other charges of EUR {amount - room:.2f} are separate." if amount != room else ""
        )
        return result(
            "APPROVED",
            f"Room charges of EUR {room:.2f} for {nights} {'night' if nights == 1 else 'nights'} meet the EUR {limits.per_night} nightly cap.{extras}",
        )
    if public:
        return result("APPROVED", "Public transport is covered and the fare matches the claim.")
    if category == "transport" and "taxi" in facts.kinds:
        return result(
            "APPROVED",
            "The taxi fare matches the receipt and the trip has a stated business purpose.",
        )
    return result(
        "MANUAL_REVIEW",
        "No automatic approval rule applies. Verify the items and eligibility with the expense owner.",
    )
