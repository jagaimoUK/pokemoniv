"""Persist one owner-authored observation without using the simulation cache."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from pvpoke_match_record_csv import ID, MatchRecordError, normalize_record


class MatchRecordConflict(MatchRecordError):
    """The owner already saved a different record under this ID."""


class MatchRecordStatisticsLimit(Exception):
    """The owner has too many records for one synchronous summary."""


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

    def statistics_entries(self, owner, *, limit=5000):
        """Read one owner snapshot, or fail rather than report partial totals."""
        if not self.path.is_file():
            return []
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db, db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'match_records_v1'").fetchone():
                return []
            rows = db.execute(
                """SELECT record_json FROM match_records_v1
                   WHERE owner = ? ORDER BY battle_id LIMIT ?""",
                (owner, limit + 1),
            ).fetchall()
            if len(rows) > limit:
                raise MatchRecordStatisticsLimit()
            return [{"record": json.loads(row[0])} for row in rows]
