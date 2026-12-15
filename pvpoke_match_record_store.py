"""Persist one owner-authored observation without using the simulation cache."""

from contextlib import closing
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
import json
from pathlib import Path
import sqlite3

from pvpoke_match_record_csv import ID, MAX_ROWS, MatchRecordError, export_csv, normalize_record


class MatchRecordConflict(MatchRecordError):
    """The owner already saved a different record under this ID."""


class MatchRecordStore:
    def __init__(self, path):
        self.path = Path(path)

    def save(self, owner, record):
        record = normalize_record(record)
        if record["source"] != "manual":
            raise MatchRecordError("manual observation required")
        payload = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS match_records_v1 (
                owner TEXT NOT NULL, battle_id TEXT NOT NULL, record_json TEXT NOT NULL,
                PRIMARY KEY (owner, battle_id)
            )""")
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
            return None if payload is None else json.loads(payload)

    def export_owned_csv(self, owner, *, start_day=None, end_day=None, local_zone=timezone.utc):
        """Read one authenticated owner's original CSV snapshot; end day is exclusive.

        The route must pass its server-derived owner, never a field from a request.
        Date-only rows remain civil dates; missing dates only appear without a window.
        """
        if not isinstance(owner, str) or not owner or len(owner) > 256:
            raise MatchRecordError("authenticated owner required")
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
            day = date.fromisoformat(when) if len(when) == 10 else (
                datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(local_zone).date()
            )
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
                try:
                    record = normalize_record(json.loads(payload))
                except (json.JSONDecodeError, MatchRecordError):
                    raise MatchRecordError("invalid stored observation") from None
                if record["battle_id"] != battle_id or record["source"] != "manual":
                    raise MatchRecordError("invalid stored observation")
                if in_window(record["played_at"]):
                    rows.append(record)
                    if len(rows) > MAX_ROWS:
                        raise MatchRecordError("export row limit exceeded; narrow the period")
        return export_csv(rows)
