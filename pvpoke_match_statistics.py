"""Describe one owner's observed and simulated results in separate groups."""

from collections import Counter

from pvpoke_match_observations import build_window

SCHEMA = "match-outcome-statistics-v1"


def _outcomes(records):
    counts = Counter(record["outcome"] for record in records)
    wins, losses, draws = (counts[value] for value in ("win", "loss", "draw"))
    completed = wins + losses + draws
    return {
        "records": sum(counts.values()),
        "wins": wins, "losses": losses, "draws": draws,
        "interrupted": counts["interrupted"],
        "unknown_outcome": counts["unknown"] + counts[None],
        "completed_denominator": completed,
        "win_rate": wins / completed if completed else None,
    }


def summarize_matches(entries, *, time_zone, start=None, end=None):
    """Apply the observation window without reading or updating saved data."""
    window = build_window(entries, time_zone=time_zone, start=start, end=end)
    result = {"schema": SCHEMA, "period": window["period"]}
    for kind in ("observed", "simulated"):
        group = window[kind]
        records = {entry["record"]["battle_id"]: entry["record"] for entry in group["records"]}
        sets = []
        for summary in group["sets"]:
            rows = [records[battle_id] for battle_id in summary["battle_ids"]]
            recorded_status = summary["status"]
            status = "incomplete" if summary["partial_window"] and recorded_status == "complete" else recorded_status
            sets.append({**summary, "status": status, "recorded_status": recorded_status,
                         "outcomes": _outcomes(rows)})
        result[kind] = {
            "in_period": _outcomes(records.values()),
            "undated_records": len(group["undated"]),
            "sets": sets,
        }
    return result
