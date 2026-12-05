"""Shared parsing and property resolution for ingestion."""

from __future__ import annotations

import datetime
import decimal
import hashlib
import json
import re

import psycopg

from demolition_watch.addresses import (
    AddressKey,
    address_key,
    anchor_key,
    parse_addresses_ordered,
)


def clean(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def to_int(value: object) -> int | None:
    text = clean(value)
    if text is None:
        return None
    match = re.search(r"-?\d+", text.replace(",", ""))
    if not match:
        return None
    return int(match.group(0))


def to_float(value: object) -> float | None:
    text = clean(value)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def to_decimal(value: object) -> decimal.Decimal | None:
    number = to_float(value)
    return None if number is None else decimal.Decimal(str(number))


def to_date(value: object) -> datetime.date | None:
    """Parse ISO dates, ISO datetimes and ArcGIS epoch milliseconds."""
    text = clean(value)
    if text is None:
        return None
    if re.fullmatch(r"-?\d{10,13}", text):
        millis = int(text)
        try:
            return datetime.datetime.fromtimestamp(millis / 1000, datetime.UTC).date()
        except (OverflowError, OSError, ValueError):
            return None
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if not match:
        return None
    try:
        return datetime.date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def normalise_application_number(value: object) -> str | None:
    text = clean(value)
    if text is None:
        return None
    return re.sub(r"\s+", "", text).upper()


def application_code(application_number: str | None) -> str | None:
    """The type code embedded in an application number, e.g. OZ, SA, CD."""
    if not application_number:
        return None
    match = re.search(r"([A-Z]+)$", application_number)
    return match.group(1) if match else None


def record_hash(*parts: object) -> str:
    payload = json.dumps([clean(part) for part in parts], sort_keys=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class PropertyStore:
    """Resolve address text to property rows, creating and merging as needed.

    A property is one canonical address. Every spelling that resolves to it
    is stored in property_address, so "181-183 GERRARD ST E" and
    "181 GERRARD ST E" point at the same row.
    """

    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn
        self._by_text: dict[str, list[int]] = {}

    def reset_cache(self) -> None:
        """Forget cached address resolutions after a savepoint rollback."""
        self._by_text.clear()

    def resolve(
        self,
        address_text: str | None,
        *,
        latitude: float | None = None,
        longitude: float | None = None,
        ward_name: str | None = None,
        display_address: str | None = None,
    ) -> list[int]:
        """Return property ids for *address_text*, creating them if required."""
        text = clean(address_text)
        if text is None:
            return []
        if text in self._by_text:
            return self._by_text[text]
        keys = parse_addresses_ordered(text)
        if not keys:
            self._by_text[text] = []
            return []

        anchor = anchor_key(text) or keys[0]
        ids = self._existing(keys)
        if ids:
            property_id = min(ids)
            self._attach(property_id, keys)
            self._touch(property_id, latitude, longitude, ward_name)
        else:
            property_id = self._create(
                anchor, keys, display_address or text, latitude, longitude, ward_name
            )
        self._by_text[text] = [property_id]
        return [property_id]

    def _existing(self, keys: list[AddressKey]) -> set[int]:
        with self.conn.cursor() as cursor:
            cursor.execute(
                "select distinct property_id from property_address "
                "where address_key = any(%s)",
                ([address_key(number, name) for number, name in keys],),
            )
            return {row[0] for row in cursor.fetchall()}

    def _attach(self, property_id: int, keys: list[AddressKey]) -> None:
        with self.conn.cursor() as cursor:
            cursor.executemany(
                "insert into property_address "
                "(property_id, address_key, street_number, street_name) "
                "values (%s, %s, %s, %s) on conflict (address_key) do nothing",
                [
                    (property_id, address_key(number, name), number, name)
                    for number, name in keys
                ],
            )

    def _touch(
        self,
        property_id: int,
        latitude: float | None,
        longitude: float | None,
        ward_name: str | None,
    ) -> None:
        with self.conn.cursor() as cursor:
            cursor.execute(
                "update property set "
                "latitude = coalesce(latitude, %s), "
                "longitude = coalesce(longitude, %s), "
                "ward_name = coalesce(ward_name, %s), "
                "updated_at = now() "
                "where id = %s",
                (to_decimal(latitude), to_decimal(longitude), ward_name, property_id),
            )

    def _create(
        self,
        anchor: AddressKey,
        keys: list[AddressKey],
        display_address: str,
        latitude: float | None,
        longitude: float | None,
        ward_name: str | None,
    ) -> int:
        with self.conn.cursor() as cursor:
            cursor.execute(
                "insert into property "
                "(canonical_key, street_number, street_name, display_address, "
                " latitude, longitude, ward_name) "
                "values (%s, %s, %s, %s, %s, %s, %s) "
                "on conflict (canonical_key) do update set updated_at = now() "
                "returning id",
                (
                    address_key(*anchor),
                    anchor[0],
                    anchor[1],
                    re.sub(r"\s+", " ", display_address).strip().upper(),
                    to_decimal(latitude),
                    to_decimal(longitude),
                    ward_name,
                ),
            )
            property_id = cursor.fetchone()[0]
        self._attach(property_id, keys)
        return property_id

    def link(
        self,
        entity_type: str,
        entity_id: int,
        property_ids: list[int],
        *,
        source: str,
    ) -> list[int]:
        """Link properties to an entity; return the ids that were new."""
        if not property_ids:
            return []
        with self.conn.cursor() as cursor:
            cursor.executemany(
                "insert into property_link "
                "(entity_type, entity_id, property_id, is_primary, source) "
                "values (%s, %s, %s, %s, %s) "
                "on conflict (entity_type, entity_id, property_id) do update "
                "set is_primary = property_link.is_primary or excluded.is_primary "
                "returning property_id, (xmax = 0) as inserted",
                [
                    (entity_type, entity_id, property_id, index == 0, source)
                    for index, property_id in enumerate(property_ids)
                ],
                returning=True,
            )
            rows = cursor.fetchall() or []
        return [row[0] for row in rows if row[1]]
