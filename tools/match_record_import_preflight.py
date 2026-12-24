"""Compare two bounded match-record CSV inputs. Offline; never saves a record."""

import argparse
import json
import sys

from pvpoke_match_record_csv import MAX_BYTES, MatchRecordError, import_csv


def _parse(data, label):
    try:
        return import_csv(data)
    except MatchRecordError as exc:
        # CSV diagnostics contain no supplied cell values.
        raise MatchRecordError(f"{label}: {exc}") from None


def preflight(incoming_csv, owner_snapshot_csv):
    """Return counts only. The caller supplies a snapshot for one known owner."""
    incoming = _parse(incoming_csv, "input")
    snapshot = _parse(owner_snapshot_csv, "snapshot")
    if any(record["source"] != "manual" for record in snapshot):
        raise MatchRecordError("snapshot must contain only owner-authored manual records")
    by_id = {record["battle_id"]: record for record in snapshot}
    new = unchanged = conflicts = non_manual = 0
    for record in incoming:
        if record["source"] != "manual":
            non_manual += 1
            continue
        old = by_id.get(record["battle_id"])
        if old is None:
            new += 1
        elif old == record:
            unchanged += 1
        else:
            conflicts += 1
    blocked = bool(conflicts or non_manual)
    return {
        "schema": "match-record-import-preflight-v1",
        "status": "blocked" if blocked else "ready",
        "would_insert": 0 if blocked else new,
        "new_candidates": new,
        "unchanged": unchanged,
        "conflicts": conflicts,
        "non_manual": non_manual,
        "writes": 0,
    }


def main(argv=None, *, stdout=None, stderr=None, open_input=open):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("incoming", help="match-record-v1 CSV to check")
    parser.add_argument("owner_snapshot", help="match-record-v1 CSV for the intended owner, preferably synthetic")
    args = parser.parse_args(argv)
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    try:
        with open_input(args.incoming, "rb") as incoming, open_input(args.owner_snapshot, "rb") as snapshot:
            result = preflight(incoming.read(MAX_BYTES + 1), snapshot.read(MAX_BYTES + 1))
    except (OSError, MatchRecordError) as exc:
        message = "could not read input files" if isinstance(exc, OSError) else str(exc)
        print(f"match-record preflight: {message}", file=stderr)
        return 2
    print(json.dumps(result, separators=(",", ":")), file=stdout)
    return 3 if result["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
