"""Read a staff report and propose unit counts.

Deterministic on purpose: a regex over the report text is auditable, works
offline, and never invents a number. A reviewer confirms every value before it
is published, and nothing here writes to the database.

An optional language-model pass can be enabled with DW_LLM_ENDPOINT, but it is
not required and its output is never published unreviewed.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request

from pypdf import PdfReader

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}

DEMOLISHED = [
    re.compile(r"demolish\w*\s+(?:and\s+replace\s+)?(\d+)\s+rental", re.IGNORECASE),
    re.compile(r"(\d+)\s+rental\s+(?:dwelling\s+)?units?\s+(?:be\s+)?demolish", re.IGNORECASE),
]
EXISTING = [
    re.compile(r"existing\s+(\d+)\s+rental", re.IGNORECASE),
    re.compile(r"(\d+)\s+existing\s+rental", re.IGNORECASE),
]
REPLACED = [
    re.compile(r"(\d+)\s+replacement\s+rental", re.IGNORECASE),
    re.compile(r"replace\w*\s+(?:with\s+)?(\d+)\s+rental", re.IGNORECASE),
]

PASSAGE = re.compile(
    r"[^.]*\b(?:rental|tenant)\b[^.]*\b(?:demoli|replac|convert|redevelop)[^.]*\.",
    re.IGNORECASE,
)


def extract_text(path: str) -> str:
    reader = PdfReader(path)
    parts = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - one bad page should not lose the rest
            continue
    return "\n".join(parts)


def _first_match(patterns: list[re.Pattern], text: str) -> int | None:
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            return int(match.group(1))
    return None


def parse_units(text: str) -> dict:
    demolished = _first_match(DEMOLISHED, text)
    existing = _first_match(EXISTING, text)
    replaced = _first_match(REPLACED, text)

    affordability = None
    lowered = text.lower()
    if "affordable" in lowered:
        affordability = "affordable"
    elif "mid-range" in lowered or "mid range" in lowered:
        affordability = "mid-range"
    elif "high-end" in lowered or "high end" in lowered:
        affordability = "high-end"

    passages = [match.group(0).strip() for match in PASSAGE.finditer(text)][:5]
    return {
        "units_existing": existing,
        "units_demolished": demolished,
        "units_replaced": replaced,
        "affordability": affordability,
        "passages": passages,
    }


def llm_extract(text: str) -> dict | None:
    """Optional second opinion. Disabled unless DW_LLM_ENDPOINT is set."""
    endpoint = os.environ.get("DW_LLM_ENDPOINT")
    if not endpoint:
        return None
    prompt = (
        "Extract rental demolition figures from this City of Toronto staff report. "
        "Return JSON with keys units_existing, units_demolished, units_replaced and "
        "affordability. Use null when the report does not state a value. Text:\n\n"
        + text[:12000]
    )
    request = urllib.request.Request(
        endpoint,
        data=json.dumps({"prompt": prompt}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ.get('DW_LLM_API_KEY', '')}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.load(response)
    except Exception:  # noqa: BLE001 - an optional helper must never break review
        return None
    return payload if isinstance(payload, dict) else None


def analyse(path: str) -> dict:
    text = extract_text(path)
    result = parse_units(text)
    result["characters"] = len(text)
    result["llm"] = llm_extract(text)
    return result
