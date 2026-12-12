"""Lossless versioned CSV for observed practice/GBL records (no storage or auth)."""

import argparse
import csv
from datetime import date, datetime
import io
import json
import re
import sys


SCHEMA = "match-record-v1"
FIELDS = (
    "battle_id", "source", "played_at", "league", "season", "set_id",
    "set_position", "set_status", "rating", "outcome", "own_lead",
    "opponent_lead", "own_roster", "opponent_roster", "notes",
)
HEADER = ("schema", *FIELDS)
MAX_BYTES = 1_048_576
MAX_ROWS = 5_000
ROSTER = {"species_id", "cp", "fast_move", "charged_move_1", "charged_move_2"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_:.-]{0,79}")
WHEN = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"(?:T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2}))?"
)


class MatchRecordError(ValueError):
    """Validation error. Messages never reproduce record data."""


def _json(raw):
    def distinct(items):
        result = {}
        for key, value in items:
            if key in result:
                raise MatchRecordError("duplicate JSON key")
            result[key] = value
        return result

    def reject_constant(_):
        raise MatchRecordError("non-finite JSON number")

    try:
        return json.loads(raw, object_pairs_hook=distinct, parse_constant=reject_constant)
    except (ValueError, RecursionError) as exc:
        raise MatchRecordError("invalid JSON") from exc


def _string(value, field, limit, *, multiline=False):
    if value is None:
        return None
    if type(value) is not str or not value.strip() or len(value) > limit:
        raise MatchRecordError(f"{field}: invalid or oversized text")
    for char in value:
        point = ord(char)
        if multiline and char in "\r\n\t":
            continue
        if point < 32 or 127 <= point < 160 or 0xD800 <= point <= 0xDFFF:
            raise MatchRecordError(f"{field}: unsupported control or invalid Unicode")
    return value


def _integer(value, field, lo, hi):
    if value is not None and (type(value) is not int or not lo <= value <= hi):
        raise MatchRecordError(f"{field}: integer outside accepted range")
    return value


def _enum(value, field, options):
    if value is not None and (type(value) is not str or value not in options):
        raise MatchRecordError(f"{field}: unknown value")
    return value


def _roster(value, field):
    if value is None:
        return None
    if type(value) is not list or len(value) > 3:
        raise MatchRecordError(f"{field}: expected up to three observed slots")
    result = []
    for member in value:
        if member is None:
            result.append(None)
            continue
        if type(member) is not dict or member.keys() - ROSTER:
            raise MatchRecordError(f"{field}: invalid observed slot")
        slot = {}
        for key in sorted(ROSTER):
            val = member.get(key)
            slot[key] = (_integer(val, field, 1, 99_999) if key == "cp"
                         else _string(val, field, 100))
        result.append(slot if any(v is not None for v in slot.values()) else None)
    return result


def normalize_record(record):
    if type(record) is not dict or record.keys() - set(FIELDS):
        raise MatchRecordError("unsupported record fields")
    raw = {field: record.get(field) for field in FIELDS}
    if type(raw["battle_id"]) is not str or not ID.fullmatch(raw["battle_id"]):
        raise MatchRecordError("battle_id: stable record identifier required")
    for field, options in (
        ("source", ("manual", "video", "public", "simulation")),
        ("outcome", ("win", "loss", "draw", "interrupted", "unknown")),
        ("set_status", ("complete", "incomplete")),
    ):
        _enum(raw[field], field, options)
    if raw["source"] is None:
        raise MatchRecordError("source: required to distinguish observed and simulated data")
    when = raw["played_at"]
    if when is not None:
        if type(when) is not str or not WHEN.fullmatch(when):
            raise MatchRecordError("played_at: expected date or offset-bearing ISO datetime")
        try:
            if len(when) == 10:
                date.fromisoformat(when)
            else:
                # Some datetime parsers accept noncanonical offsets by normalizing them.
                if not when.endswith("Z") and (int(when[-5:-3]) >= 24 or int(when[-2:]) >= 60):
                    raise ValueError
                datetime.fromisoformat(when[:-1] + "+00:00" if when.endswith("Z") else when)
        except ValueError:
            raise MatchRecordError("played_at: invalid date or time") from None
    for field in ("league", "season", "set_id", "own_lead", "opponent_lead"):
        _string(raw[field], field, 100)
    _string(raw["notes"], "notes", 4000, multiline=True)
    _integer(raw["set_position"], "set_position", 1, 99)
    _integer(raw["rating"], "rating", 0, 99_999)
    for field in ("own_roster", "opponent_roster"):
        raw[field] = _roster(raw[field], field)
    return raw


def _deduplicate(records):
    by_id = {}
    for index, record in enumerate(records, 1):
        if index > MAX_ROWS:
            raise MatchRecordError("too many records")
        try:
            record = normalize_record(record)
        except MatchRecordError as exc:
            raise MatchRecordError(f"record {index}: {exc}") from None
        key = record["battle_id"]
        if key in by_id and by_id[key] != record:
            raise MatchRecordError(f"record {index}: conflicting duplicate battle_id")
        by_id[key] = record
    return list(by_id.values())


def _formula_like(value):
    clean = value.strip(" \t\r\n\v\f\u00a0\u200b\u200c\u200d\u202f\u3000\ufeff")
    return value.startswith(("\t", "\r", "\n")) or clean.startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    )


def _escape_cell(value):
    # Double an existing leading apostrophe to make CSV round trips lossless.
    return "'" + value if value.startswith("'") or _formula_like(value) else value


def _plain_cell(value):
    if value.startswith("'") and (value[1:].startswith("'") or _formula_like(value[1:])):
        return value[1:]
    return value


def _decode(data):
    if type(data) is not bytes or len(data) > MAX_BYTES:
        raise MatchRecordError("input exceeds byte limit or is not bytes")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise MatchRecordError("expected UTF-8 text") from None


def _csv_records(reader):
    for line, row in enumerate(reader, 2):
        if len(row) != len(HEADER):
            raise MatchRecordError(f"CSV record {line}: wrong number of columns")
        if row[0] != SCHEMA:
            raise MatchRecordError(f"CSV record {line}: unsupported schema version")
        record = {}
        for name, value in zip(FIELDS, row[1:]):
            if not value:
                record[name] = None
            elif name in ("set_position", "rating"):
                if not re.fullmatch(r"[0-9]{1,5}", value):
                    raise MatchRecordError(f"CSV record {line}: invalid integer")
                record[name] = int(value)
            elif name in ("own_roster", "opponent_roster"):
                if len(value) > 10_000:
                    raise MatchRecordError(f"CSV record {line}: roster is too large")
                parsed = _json(value)
                if type(parsed) is not list:
                    raise MatchRecordError(f"CSV record {line}: roster must be a JSON array")
                record[name] = parsed
            else:
                record[name] = _plain_cell(value)
        yield record


def import_csv(data):
    """Decode bounded UTF-8 CSV. Exact duplicates collapse; conflicting IDs fail."""
    reader = csv.reader(io.StringIO(_decode(data), newline=""), strict=True)
    try:
        if tuple(next(reader, ())) != HEADER:
            raise MatchRecordError("CSV header does not match match-record-v1")
        return _deduplicate(_csv_records(reader))
    except csv.Error:
        raise MatchRecordError("malformed CSV") from None


def export_csv(records):
    """Encode canonical UTF-8 CSV with spreadsheet formula protection."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(HEADER)
    for record in _deduplicate(records):
        row = [SCHEMA]
        for name, value in record.items():
            if value is None:
                row.append("")
            elif name in ("own_roster", "opponent_roster"):
                row.append(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
            else:
                row.append(_escape_cell(str(value)))
        writer.writerow(row)
        # Every code point occupies at least one byte; bound allocation before encoding.
        if output.tell() > MAX_BYTES:
            raise MatchRecordError("CSV output exceeds byte limit")
    result = output.getvalue().encode("utf-8")
    if len(result) > MAX_BYTES:
        raise MatchRecordError("CSV output exceeds byte limit")
    return result


def main(argv=None, *, stdin=None, stdout=None, stderr=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("validate", "canonicalize", "from-json", "to-json"))
    command = parser.parse_args(argv).command
    stdin = sys.stdin.buffer if stdin is None else stdin
    stdout = sys.stdout.buffer if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    try:
        data = stdin.read(MAX_BYTES + 1)
        if command == "from-json":
            records = _json(_decode(data))
            if type(records) is not list:
                raise MatchRecordError("expected a JSON array of records")
            result = export_csv(records)
        else:
            records = import_csv(data)
            if command == "validate":
                result = f"{len(records)} record(s) validated\n".encode("ascii")
            elif command == "canonicalize":
                result = export_csv(records)
            else:
                result = (json.dumps(records, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
                if len(result) > MAX_BYTES:
                    raise MatchRecordError("JSON output exceeds byte limit")
        stdout.write(result)
        return 0
    except MatchRecordError as exc:
        print(f"match-record: {exc}", file=stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
