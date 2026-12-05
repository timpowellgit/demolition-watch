"""Language signals and the level rule.

The patterns are the ones validated in Phase 0.1 against the City's 174
approved rental demolitions. They are deliberately broad: this decides what a
reviewer looks at, not what the public is told.
"""

from __future__ import annotations

import re

# A description that refers to rental tenure.
RENTAL = re.compile(
    r"rental|tenant|rent-controlled|rent controlled|replacement rental|"
    r"purpose-built rental|rgi|social housing",
    re.IGNORECASE,
)

# A description that proposes removing or replacing what is there.
REDEVELOPMENT = re.compile(
    r"demoli|redevelop|replacement|convert|remove existing|reconstruct",
    re.IGNORECASE,
)

# A description that proposes homes, used only to recognise residential rezonings.
RESIDENTIAL = re.compile(
    r"residen|dwelling|apartment|rental|housing|units|storey|storeys|home",
    re.IGNORECASE,
)

LEVEL_1 = "application_detected"
LEVEL_2 = "possible_rental_displacement"
LEVEL_3 = "documented_demolition_proposal"

CLASSIFICATIONS = {
    1: LEVEL_1,
    2: LEVEL_2,
    3: LEVEL_3,
}


def text_signals(description: str | None) -> dict[str, bool]:
    text = description or ""
    return {
        "rental_language": bool(RENTAL.search(text)),
        "redevelopment_language": bool(REDEVELOPMENT.search(text)),
        "residential_language": bool(RESIDENTIAL.search(text)),
    }


# Application codes that propose a building or a change of use. Minor
# variances, consents to sever and part-lot control are excluded: they adjust
# an existing approval rather than proposing redevelopment.
PROPOSAL_CODES = {"OZ", "SA", "CD", "SB", "ZBA", "OPA", "SBD", "SP"}


def is_residential_rezoning(application_code: str | None, description: str | None) -> bool:
    """An official-plan or zoning application that proposes homes."""
    return (application_code or "").upper() == "OZ" and bool(
        RESIDENTIAL.search(description or "")
    )


def is_residential_proposal(application_code: str | None, description: str | None) -> bool:
    """A site plan, condominium or subdivision application proposing homes."""
    return (application_code or "").upper() in PROPOSAL_CODES and bool(
        RESIDENTIAL.search(description or "")
    )


def classify(
    *,
    application_code: str | None,
    description: str | None,
    rentsafe: bool,
    subsidized: bool,
    permit_count: int,
) -> tuple[int, dict[str, object], str]:
    """Return (evidence_level, signals, reason).

    Level 2 needs a redevelopment proposal and some reason to think the address
    houses renters. Nothing here can produce Level 3: that requires a reviewed
    document.
    """
    text = text_signals(description)
    residential_rezoning = is_residential_rezoning(application_code, description)
    residential_proposal = is_residential_proposal(application_code, description)

    signals: dict[str, object] = {
        "application_code": (application_code or "").upper() or None,
        "rentsafe": rentsafe,
        "subsidized": subsidized,
        "multi_unit_permit": permit_count > 0,
        "permit_count": permit_count,
        "rental_language": text["rental_language"],
        "redevelopment_language": text["redevelopment_language"],
        "residential_rezoning": residential_rezoning,
        "residential_proposal": residential_proposal,
    }

    redevelopment = (
        text["redevelopment_language"] or residential_rezoning or residential_proposal
    )
    rental_evidence = rentsafe or subsidized or permit_count > 0 or text["rental_language"]

    if redevelopment and rental_evidence:
        return 2, signals, _reason(2, signals)

    return 1, signals, _reason(1, signals)


def _reason(level: int, signals: dict[str, object]) -> str:
    parts: list[str] = []
    if signals.get("rentsafe"):
        parts.append("the address is a registered rental building")
    if signals.get("subsidized"):
        parts.append("the address is in the subsidized housing listings")
    if signals.get("multi_unit_permit"):
        parts.append("the address has a multi-unit building permit")
    if signals.get("rental_language"):
        parts.append("the description refers to rental housing")
    if signals.get("redevelopment_language"):
        parts.append("the description refers to demolition or redevelopment")
    if signals.get("residential_rezoning"):
        parts.append("it is a residential rezoning")
    elif signals.get("residential_proposal"):
        parts.append("it proposes a residential building")

    if level == 1:
        if signals.get("residential_rezoning"):
            return "Development application detected (residential rezoning). No rental evidence found yet."
        return "Development application detected. No rental evidence found yet."
    return "Possible rental displacement: " + "; ".join(parts) + "."
