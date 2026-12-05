"""Address normalisation shared by ingestion and detection.

Municipal datasets spell the same address in incompatible ways:

    75 MUTUAL ST            (rental demolition register, IBMS anchor)
    75, 77, 83 MUTUAL ST    (rental demolition register, full address)
    563-565                 (development applications, STREET_NUM range)
    1996, 1998 and 2000 Bathurst Street

parse_addresses() turns a free-text address into a set of
(number, STREET NAME) keys. Compare keys rather than strings.
"""

from __future__ import annotations

import re

STREET_TYPES = {
    "STREET", "ST", "AVENUE", "AVE", "ROAD", "RD", "DRIVE", "DR",
    "BOULEVARD", "BLVD", "CRESCENT", "CRES", "COURT", "CRT", "WAY",
    "PLACE", "PL", "LANE", "CIRCLE", "CRCL", "TERRACE", "TER",
    "GARDENS", "GDNS", "TRAIL", "TRL", "SQUARE", "SQ", "GATE", "GT",
    "GROVE", "GRV", "PARKWAY", "PKWY", "HEIGHTS", "HTS", "LINE",
    "WOOD", "MEWS", "PARK", "PK", "PATH", "ACRES", "HILL", "QUAY",
    "GARDEN", "GDN",
}

DIRECTIONS = {"W", "E", "N", "S", "WEST", "EAST", "NORTH", "SOUTH"}

# words that appear between a number and the street name
NOISE = {"TO"}

MAX_RANGE = 200

AddressKey = tuple[int, str]


def _segments(text: str) -> list[str]:
    text = text.upper().replace("&", ",")
    text = re.sub(r"\bAND\b", ",", text)
    text = text.replace(".", " ")
    return [segment for segment in re.split(r",", text) if segment.strip()]


def _segment_parts(segment: str) -> tuple[list[int], str | None]:
    tokens = re.findall(r"\d+|[A-Z]+", segment)
    numbers = [int(token) for token in tokens if token.isdigit()]
    words = [token for token in tokens if not token.isdigit()]
    # drop single-letter unit suffixes such as "1828A"
    words = [word for word in words if not (len(word) == 1 and word not in DIRECTIONS)]
    while words and words[-1] in DIRECTIONS:
        words.pop()
    if len(words) > 1 and words[-1] in STREET_TYPES:
        words.pop()
    while words and words[0] in NOISE:
        words.pop(0)
    return numbers, (" ".join(words) if words else None)


def parse_addresses_ordered(text: str | None) -> list[AddressKey]:
    """Every (street number, street name) key implied by *text*, in text order.

    Ranges are expanded, so "871-873 SHEPPARD AVE W" yields 871, 872, 873.
    """
    if not text:
        return []
    keys: list[AddressKey] = []
    seen: set[AddressKey] = set()

    def add(key: AddressKey) -> None:
        if key not in seen:
            seen.add(key)
            keys.append(key)

    carried: list[int] = []
    for segment in _segments(text):
        numbers, name = _segment_parts(segment)
        if name:
            for number in carried + numbers:
                add((number, name))
            carried = []
        else:
            carried.extend(numbers)
    # expand numeric ranges such as "871-873 SHEPPARD AVE W"
    for segment in _segments(text):
        numbers, name = _segment_parts(segment)
        if not name or len(numbers) < 2:
            continue
        low, high = min(numbers[0], numbers[-1]), max(numbers[0], numbers[-1])
        if 0 < high - low <= MAX_RANGE:
            for number in range(low, high + 1):
                add((number, name))
    return keys


def parse_addresses(text: str | None) -> set[AddressKey]:
    """Return every (street number, street name) key implied by *text*."""
    return set(parse_addresses_ordered(text))


def address_key(number: int, street_name: str) -> str:
    """Stable text form of a key, stored in the database."""
    return f"{number}|{street_name}"


def split_address_key(key: str) -> AddressKey:
    number, _, name = key.partition("|")
    return int(number), name


def anchor_key(text: str | None) -> AddressKey | None:
    """The first (lowest-level) key in *text*; identifies a property.

    "75, 77, 83 MUTUAL ST" anchors on 75; ranges anchor on the first number.
    """
    keys = parse_addresses_ordered(text)
    return keys[0] if keys else None


def development_key(street_number: str, street_name: str) -> AddressKey | None:
    """Key for a Development Applications row (number + street name columns)."""
    match = re.match(r"^(\d+)", (street_number or "").strip())
    if not match:
        return None
    name = re.sub(r"\s+", " ", (street_name or "").upper().strip())
    return int(match.group(1)), name
