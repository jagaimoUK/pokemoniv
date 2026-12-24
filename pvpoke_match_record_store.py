"""Persist one owner-authored observation without using the simulation cache."""

from contextlib import closing
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
import json
from pathlib import Path
import sqlite3

from pvpoke_match_record_csv import ID, MAX_ROWS, MatchRecordError, _json, export_csv, import_csv, normalize_record


class MatchRecordConflict(MatchRecordError):
    """The owner already saved a different record under this ID."""

def _validate_owner(owner):
    # The route must derive this from its verified authentication context.
    # Do not normalize or coerce opaque owner identifiers.
    if (type(owner) is not str or not owner.strip() or len(owner)>256
            or any(ord(c)<32 or 127<=ord(c)<160 or 0xD800<=ord(c)<=0xDFFF for c in owner)):
        raise MatchRecordError("authenticated owner required")


def _decode_stored(payload,battle_id):
    try:
        record=normalize_record(_json(payload))
    except (MatchRecordError,TypeError):
        raise MatchRecordError("invalid stored observation") from None
    if record["battle_id"] != battle_id or record["source"] != "manual":
        raise MatchRecordError("invalid stored observation")
    return record


class MatchRecordStore:
    def __init__(self, path):
        self.path = Path(path)

    @staticmethod
    def _ensure_schema(db):
        db.execute("""CREATE TABLE IF NOT EXISTS match_records_v1 (
            owner TEXT NOT NULL, battle_id TEXT NOT NULL, record_json TEXT NOT NULL,
            PRIMARY KEY (owner, battle_id)
        )""")

    def import_owned_csv(self, owner, data):
        """Atomically import bounded manual observations for a server-derived owner.

        Like the offline preflight, compare normalized records. Preserve any
        semantically identical legacy payload bytes. Single-save remains strict.
        """
        _validate_owner(owner)
        records = import_csv(data)
        if any(record["source"] != "manual" for record in records):
            raise MatchRecordError("manual observation required")
        if not records:
            return {"inserted": 0, "unchanged": 0}
        inserted = 0
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._ensure_schema(db)
            for record in records:
                battle_id = record["battle_id"]
                old = self._get(db, owner, battle_id)
                if old is not None:
                    if _decode_stored(old, battle_id) != record:
                        raise MatchRecordConflict("conflicting battle_id")
                    continue
                payload = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                db.execute("INSERT INTO match_records_v1(owner,battle_id,record_json) VALUES (?,?,?)",
                           (owner, battle_id, payload))
                inserted += 1
        return {"inserted": inserted, "unchanged": len(records) - inserted}

    def save(self, owner, record):
        _validate_owner(owner)
        record = normalize_record(record)
        if record["source"] != "manual":
            raise MatchRecordError("manual observation required")
        payload = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._ensure_schema(db)
            inserted = db.execute(
                """INSERT INTO match_records_v1 VALUES (?, ?, ?)
                   ON CONFLICT(owner, battle_id) DO NOTHING""",
                (owner, record["battle_id"], payload),
            ).rowcount == 1
            if not inserted and self._get(db, owner, record["battle_id"]) != payload:
                raise MatchRecordConflict("conflicting battle_id")
            return inserted

    @staticmethod
    def _get(db, owner, battle_id):
        row = db.execute(
            "SELECT record_json FROM match_records_v1 WHERE owner = ? AND battle_id = ?",
            (owner, battle_id),
        ).fetchone()
        return None if row is None else row[0]

    def get(self, owner, battle_id):
        _validate_owner(owner)
        if type(battle_id) is not str or not ID.fullmatch(battle_id):
            raise MatchRecordError("invalid battle_id")
        if not self.path.is_file():
            return None
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db, db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'match_records_v1'").fetchone():
                return None
            payload = self._get(db, owner, battle_id)
            return None if payload is None else _decode_stored(payload,battle_id)

    def export_owned_csv(self, owner, *, start_day=None, end_day=None, local_zone=timezone.utc):
        """Read one authenticated owner's original CSV snapshot; end day is exclusive.

        The route must pass its server-derived owner, never a field from a request.
        Date-only rows remain civil dates; missing dates only appear without a window.
        """
        _validate_owner(owner)
        if any(d is not None and type(d) is not date for d in (start_day, end_day)):
            raise MatchRecordError("date window requires dates")
        if start_day is not None and end_day is not None and start_day >= end_day:
            raise MatchRecordError("invalid date window")
        if not isinstance(local_zone, (ZoneInfo, timezone)):
            raise MatchRecordError("invalid export timezone")

        def in_window(when):
            if start_day is None and end_day is None:
                return True
            if when is None:
                return False
            try:
                day = date.fromisoformat(when) if len(when) == 10 else (
                    datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(local_zone).date()
                )
            except (ValueError, OverflowError):
                raise MatchRecordError("stored date cannot be converted to export timezone; export without date filter") from None
            return (start_day is None or start_day <= day) and (end_day is None or day < end_day)

        if not self.path.is_file():
            return export_csv([])
        uri = self.path.resolve().as_uri() + "?mode=ro"
        rows = []
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db, db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='match_records_v1'").fetchone():
                return export_csv([])
            for battle_id, payload in db.execute(
                "SELECT battle_id, record_json FROM match_records_v1 WHERE owner=? ORDER BY battle_id",
                (owner,),
            ):
                record = _decode_stored(payload,battle_id)
                if in_window(record["played_at"]):
                    rows.append(record)
                    if len(rows) > MAX_ROWS:
                        raise MatchRecordError("export row limit exceeded; narrow the period")
        return export_csv(rows)

