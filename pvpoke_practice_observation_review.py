"""Join private, server-reviewed receipts to records; this has no web or file API."""
from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import hmac
import json
import re

from pvpoke_practice_observation import (
    EVIDENCE_SOURCES, FORMATS, MAX_RECORDS, RECORD_ID, ScopedMatchRecord,
)

_HEX = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class ServerObservationReceipt:
    """Construct only in the trusted review store; never decode this from imports."""

    owner_key: str
    battle_id: str
    battle_format: str
    source: str
    projection_sha256: str
    permitted: bool


def _review_projection(record: Mapping) -> dict:
    roster = record.get("opponent_roster")
    species = ([member.get("species_id") if isinstance(member, Mapping) else None
                for member in roster]
               if isinstance(roster, (list, tuple)) and len(roster) == 3 else None)
    values = {key: record.get(key) for key in
              ("battle_id", "source", "league", "played_at", "opponent_lead")}
    for value in (*values.values(), *(species or ())):
        if value is not None and (type(value) is not str or len(value) > 128):
            raise ValueError("invalid review projection")
    # The aggregation explicitly treats the bench as unordered.
    values["opponent_roster"] = (
        tuple({"species_id": value} for value in sorted(species, key=lambda v: (v is None, v or "")))
        if species is not None else None
    )
    return values


def _digest(values: dict) -> str:
    canonical = json.dumps({"v": 1, **values}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def reviewed_projection_sha256(record: Mapping) -> str:
    """Cover only fields that can affect the observation denominator or numerator."""
    return _digest(_review_projection(record))

def reviewed_observation_rows(records: Mapping, receipts, *, owner_key, battle_format):
    """Join only records already read for the authenticated owner.

    A missing or changed reviewed row is an error: dropping it would understate
    the denominator. Unreviewed rows and explicitly not-permitted rows are not
    a dataset of observed encounters. Nothing is saved or returned to clients.
    """
    if type(owner_key) is not str or not owner_key.strip() or len(owner_key) > 512:
        raise ValueError("owner scope required")
    if type(battle_format) is not str or battle_format not in FORMATS:
        raise ValueError("battle format required")
    if not isinstance(records, Mapping) or len(records) > MAX_RECORDS:
        raise ValueError("review records exceed the limit")

    seen = {}
    rows = []
    for index, receipt in enumerate(receipts, 1):
        if index > MAX_RECORDS:
            raise ValueError("review receipts exceed the limit")
        if (type(receipt) is not ServerObservationReceipt or receipt.owner_key != owner_key
                or receipt.battle_format != battle_format):
            raise ValueError("review receipt scope mismatch")
        if (type(receipt.battle_id) is not str or not RECORD_ID.fullmatch(receipt.battle_id)
                or type(receipt.source) is not str
                or receipt.source not in EVIDENCE_SOURCES["verified_observed"]
                or type(receipt.projection_sha256) is not str
                or not _HEX.fullmatch(receipt.projection_sha256)
                or type(receipt.permitted) is not bool):
            raise ValueError("invalid observation receipt")
        previous = seen.get(receipt.battle_id)
        if previous is not None:
            if receipt != previous:
                raise ValueError("conflicting observation receipts")
            continue
        seen[receipt.battle_id] = receipt
        if not receipt.permitted:
            continue
        record = records.get(receipt.battle_id)
        if not isinstance(record, Mapping):
            raise ValueError("reviewed observation is missing or changed")
        projected = _review_projection(record)
        if (projected["battle_id"] != receipt.battle_id or projected["source"] != receipt.source
                or not hmac.compare_digest(receipt.projection_sha256, _digest(projected))):
            raise ValueError("reviewed observation is missing or changed")
        rows.append(ScopedMatchRecord(owner_key, battle_format, "verified_observed", projected))
    return tuple(rows)
