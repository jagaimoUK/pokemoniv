"""Read-only provenance for opponent practice pools; mere metadata is not permission."""

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
import re


_MEASURES = {
    "observed": {"recorded_encounter_share"},
    "manual": {None},
    "external_estimated": {"population_encounter_estimate", "adoption_share", "submission_share"},
    "generated": {None},
}


def _source_date(value):
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError("invalid provenance date")
    try:
        converted = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("invalid provenance date") from error
    if converted.isoformat() != value:
        raise ValueError("invalid provenance date")
    return converted


@dataclass(frozen=True)
class PracticePoolProvenance:
    kind: str
    source_key: str
    metric: str | None = None
    published_on: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    sample_size: int | None = None
    observed_matches: int | None = None
    rate_ppm: int | None = None

    def __post_init__(self):
        if (type(self.kind) is not str or self.kind not in _MEASURES
                or (self.metric is not None and type(self.metric) is not str)
                or self.metric not in _MEASURES[self.kind]):
            raise ValueError("source and metric disagree")
        # Registry-style tag only: no links, record IDs added by the draw, or
        # personal data. Authoritativeness is decided outside this contract.
        if type(self.source_key) is not str or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", self.source_key):
            raise ValueError("invalid provenance source key")
        _source_date(self.published_on)
        start, end = _source_date(self.period_start), _source_date(self.period_end)
        if (start is None) != (end is None) or (start is not None and end < start):
            raise ValueError("invalid provenance date range")
        if self.metric is None and (self.sample_size is not None or self.rate_ppm is not None):
            raise ValueError("practice-only sources do not carry encounter statistics")
        if (self.sample_size is not None
                and (type(self.sample_size) is not int or self.sample_size <= 0)):
            raise ValueError("invalid provenance sample size")
        if (self.rate_ppm is not None
                and (type(self.rate_ppm) is not int or not 0 <= self.rate_ppm <= 1_000_000)):
            raise ValueError("invalid provenance rate")
        if self.observed_matches is not None and (
                self.kind != "observed" or type(self.observed_matches) is not int
                or self.sample_size is None or not 0 <= self.observed_matches <= self.sample_size):
            raise ValueError("invalid observed numerator")
        if self.kind == "observed" and self.rate_ppm is not None:
            if self.observed_matches is None or start is None:
                raise ValueError("an observed rate needs counts and a date range")
            # Nearest ppm, with ties rounded up; never inject assumed counts.
            expected = (self.observed_matches * 1_000_000 + self.sample_size // 2) // self.sample_size
            if self.rate_ppm != expected:
                raise ValueError("observed rate disagrees with sample counts")


SAVED_PRACTICE_PROVENANCE = PracticePoolProvenance("manual", "saved_party_selection")


def pick_saved_practice_id(candidate_sources, seed):
    """Reject mixed provenance rather than turning it into encounter weights."""
    if not candidate_sources or any(source != SAVED_PRACTICE_PROVENANCE for source in candidate_sources.values()):
        raise ValueError("saved-practice draw requires saved-party selection provenance")
    if type(seed) is not int or not 0 <= seed <= 0xffffffff:
        raise ValueError("invalid saved-practice seed")
    # Keep the existing v1 ordering stable across application restarts.
    return min(candidate_sources, key=lambda pid: (sha256(
        json.dumps(["saved-3v3-v1", seed, pid], separators=(",", ":")).encode("ascii")
    ).digest(), pid))
