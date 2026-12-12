"""Pure owner-scoped opponent observation summary; intentionally not an API or a store."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re

from pvpoke_practice_pool_provenance import PracticePoolProvenance


FORMATS = frozenset(("gbl_gl_3v3", "tournament_gl_6to3"))
EVIDENCE_SOURCES = {
    "verified_observed": frozenset(("video", "public")),
    "unverified_manual": frozenset(("manual",)),
    "simulation": frozenset(("simulation",)),
}
MAX_RECORDS = 5_000
MAX_DAYS = 366
JST = timezone(timedelta(hours=9))
RECORD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_:.-]{0,79}")
SPECIES_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,99}")
WHEN = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


@dataclass(frozen=True)
class ScopedMatchRecord:
    """Envelope from a trusted caller; never construct from request/CSV fields."""

    owner_key: str
    battle_format: str
    evidence: str
    record: Mapping


def _lineup(lead, members):
    """Identity of the lead and unordered bench; unknown fields are not filled."""
    if not isinstance(members, (list, tuple)) or len(members) != 3:
        return None
    if any(type(item) is not str or not SPECIES_ID.fullmatch(item) for item in members):
        return None
    if type(lead) is not str or len(set(members)) != 3 or lead not in members:
        return None
    return (lead, *sorted(set(members) - {lead}))


def _project(row, owner_key, battle_format):
    if not isinstance(row, ScopedMatchRecord) or row.owner_key != owner_key or row.battle_format != battle_format:
        raise ValueError("observation scope mismatch")
    record = row.record
    if not isinstance(record, Mapping) or type(row.evidence) is not str or row.evidence not in EVIDENCE_SOURCES:
        raise ValueError("unrecognized observation evidence")
    record_id, source = record.get("battle_id"), record.get("source")
    if type(record_id) is not str or not RECORD_ID.fullmatch(record_id):
        raise ValueError("invalid observation identity")
    if type(source) is not str or source not in EVIDENCE_SOURCES[row.evidence]:
        raise ValueError("observation source and evidence disagree")

    if row.evidence != "verified_observed":
        return record_id, (row.evidence, source, None, None)

    league = record.get("league")
    if league not in ("スーパーリーグ", "great-league", "great_league"):
        raise ValueError("verified observation league mismatch")
    when = record.get("played_at")
    instant = None
    if type(when) is str and WHEN.fullmatch(when):
        try:
            instant = datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(timezone.utc)
        except (ValueError, OverflowError):
            raise ValueError("invalid observation timestamp") from None

    entries = record.get("opponent_roster")
    members = (
        [member.get("species_id") if isinstance(member, Mapping) else None for member in entries]
        if isinstance(entries, (list, tuple)) and len(entries) == 3 else None
    )
    lineup = _lineup(record.get("opponent_lead"), members)
    # Ignore unrelated record fields, in particular notes, identities, and
    # private moves. Deduplicate only an identical observation projection.
    return record_id, (row.evidence, source, instant, lineup)


def summarize_opponent_observations(rows, *, owner_key, battle_format, start, end, opponent_species):
    """Return provenance/counts for one trio; no identifiers leave this helper.

    Any verified record in the bounded sample with an unactionable scope or a
    conflict throws. Incomplete relevant observations yield unknown instead of
    an estimate over a selectively complete denominator.
    """
    if type(owner_key) is not str or not owner_key.strip() or len(owner_key) > 512:
        raise ValueError("owner scope required")
    if type(battle_format) is not str or battle_format not in FORMATS:
        raise ValueError("battle format required")
    if type(start) is not date or type(end) is not date or not 0 <= (end - start).days < MAX_DAYS:
        raise ValueError("invalid observation window")
    if not isinstance(opponent_species, (list, tuple)) or not opponent_species:
        raise ValueError("a candidate lead and bench are required")
    candidate = _lineup(opponent_species[0], opponent_species)
    if candidate is None:
        raise ValueError("invalid candidate lineup")

    seen = {}
    sample_size = matches = 0
    incomplete = False
    for number, row in enumerate(rows, 1):
        if number > MAX_RECORDS:
            raise ValueError("observation sample exceeds the limit")
        record_id, projection = _project(row, owner_key, battle_format)
        if record_id in seen:
            if seen[record_id] != projection:
                raise ValueError("conflicting observation identity")
            continue
        seen[record_id] = projection
        evidence, _, instant, lineup = projection
        if evidence != "verified_observed":
            continue
        if instant is None:
            incomplete = True
            continue
        try:
            local_date = instant.astimezone(JST).date()
        except OverflowError:
            raise ValueError("invalid observation timestamp") from None
        if not start <= local_date <= end:
            continue
        if lineup is None:
            incomplete = True
            continue
        sample_size += 1
        matches += lineup == candidate

    fields = {}
    if not incomplete and sample_size:
        fields = {"sample_size": sample_size, "observed_matches": matches,
                  "rate_ppm": (matches * 1_000_000 + sample_size // 2) // sample_size}
    return PracticePoolProvenance(
        "observed", "owner_verified_observations", "recorded_encounter_share",
        period_start=start.isoformat(), period_end=end.isoformat(), **fields)
