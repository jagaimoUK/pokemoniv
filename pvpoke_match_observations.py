"""Build study input from one owner's already-authorized match records."""

from collections import defaultdict
from datetime import date, datetime
import unicodedata
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pvpoke_match_record_csv import MatchRecordError, normalize_record

SCHEMA = "match-observation-window-v1"


def _boundary(value):
    if value is None:
        return None
    try:
        day = date.fromisoformat(value)
        if day.isoformat() == value:
            return day
    except (TypeError, ValueError):
        pass
    raise MatchRecordError("period bounds must be YYYY-MM-DD")


def _day(played_at, tz):
    if played_at is None:
        return None
    if len(played_at) == 10:
        # A calendar day supplied without a time stays the reported day.
        return date.fromisoformat(played_at)
    try:
        return datetime.fromisoformat(played_at.replace("Z", "+00:00")).astimezone(tz).date()
    except OverflowError:
        raise MatchRecordError("observation date is outside the period time zone range") from None


def _normalize(entries):
    by_id = {}
    for entry in entries:
        if type(entry) is not dict or not {"record"} <= entry.keys() <= {"record", "source_ref"}:
            raise MatchRecordError("invalid observation entry")
        source_ref = entry.get("source_ref")
        if source_ref is not None and (
                type(source_ref) is not str or not source_ref.strip() or len(source_ref) > 240
                or any(unicodedata.category(char) in ("Cc", "Cs") for char in source_ref)):
            raise MatchRecordError("invalid observation source reference")
        record = normalize_record(entry["record"])
        key = record["battle_id"]
        normalized = {"record": record, "source_ref": source_ref}
        if key in by_id and by_id[key] != normalized:
            raise MatchRecordError("conflicting observation ID")
        by_id[key] = normalized
    return by_id.values()


def _summarize_set(set_id, rows, included_ids):
    members = [entry["record"] for entry in rows]
    positions = [item["set_position"] for item in members if item["set_position"] is not None]
    if len(positions) != len(set(positions)):
        raise MatchRecordError("conflicting positions in the same set")
    missing = sorted(set(range(1, max(positions, default=0) + 1)) - set(positions))
    statuses = {item["set_status"] for item in members}
    if "incomplete" in statuses or missing:
        status = "incomplete"
    elif "complete" in statuses and len(positions) == len(members):
        status = "complete"
    else:
        status = "unknown"
    visible_ids = [item["battle_id"] for item in members if item["battle_id"] in included_ids]
    return {"set_id": set_id, "status": status, "battle_ids": visible_ids,
            "missing_positions": missing, "partial_window": len(visible_ids) != len(members)}


def build_window(entries, *, time_zone, start=None, end=None):
    """Group observed matches and simulations separately in a local-day window."""
    try:
        tz = ZoneInfo(time_zone)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        raise MatchRecordError("invalid period time zone") from None
    lower, upper = _boundary(start), _boundary(end)
    if lower is not None and upper is not None and lower >= upper:
        raise MatchRecordError("period end must follow start")
    result = {"schema": SCHEMA, "period": {"time_zone": time_zone, "start": start, "end": end}}
    sets = defaultdict(list)
    for kind in ("observed", "simulated"):
        result[kind] = {"records": [], "undated": [], "sets": []}
    for entry in _normalize(entries):
        record = entry["record"]
        kind = "simulated" if record["source"] == "simulation" else "observed"
        if record["set_id"] is not None:
            sets[kind, record["set_id"]].append(entry)
        day = _day(record["played_at"], tz)
        if day is None:
            result[kind]["undated"].append(entry)
        elif (lower is None or lower <= day) and (upper is None or day < upper):
            result[kind]["records"].append(entry)
    included = {
        kind: {entry["record"]["battle_id"] for entry in result[kind]["records"]}
        for kind in ("observed", "simulated")
    }
    for (kind, set_id), rows in sets.items():
        report = _summarize_set(set_id, rows, included[kind])
        if report["battle_ids"]:
            result[kind]["sets"].append(report)
    return result
