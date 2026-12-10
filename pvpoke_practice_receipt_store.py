"""Private observation receipt repository. No HTTP/import or production binding."""
from collections.abc import Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import sqlite3
import stat

from pvpoke_practice_observation import (
    EVIDENCE_SOURCES, FORMATS, MAX_RECORDS, RECORD_ID, ScopedMatchRecord,
)
from pvpoke_practice_observation_review import (
    ServerObservationReceipt, reviewed_observation_rows, reviewed_projection_sha256,
)

_APP_ID = 0x50565243  # Dedicated SQLite receipt file, not an application DB.
_SCHEMA_VERSION = 1
_SCHEMA = """
CREATE TABLE observation_receipts (
    owner_key TEXT NOT NULL,
    battle_format TEXT NOT NULL,
    battle_id TEXT NOT NULL,
    source TEXT NOT NULL,
    projection_sha256 TEXT NOT NULL CHECK(length(projection_sha256)=64),
    permitted INTEGER NOT NULL CHECK(permitted IN (0, 1)),
    PRIMARY KEY(owner_key, battle_format, battle_id)
) WITHOUT ROWID
"""


@dataclass(frozen=True, slots=True)
class ApprovedObservation:
    """A decision from a trusted server verifier, never a request/CSV schema."""

    observation: ScopedMatchRecord
    reuse_permitted: bool


def _validate_scope(owner_key, battle_format):
    # These values must come from server-side authorization and format review;
    # validation is only a defensive contract check, not authorization.
    if type(owner_key) is not str or not owner_key.strip() or len(owner_key) > 512:
        raise ValueError("owner scope required")
    if type(battle_format) is not str or battle_format not in FORMATS:
        raise ValueError("battle format required")


def _validate_battle_id(battle_id):
    if type(battle_id) is not str or not RECORD_ID.fullmatch(battle_id):
        raise ValueError("battle ID required")


class PrivateObservationReceiptStore:
    def __init__(self, path: Path, *, resolve_approved):
        """Bind an operator-controlled path and a trusted review authority once."""
        if not isinstance(path, Path) or not callable(resolve_approved):
            raise TypeError("private receipt path and trusted verifier required")
        self._path = path
        self._resolve_approved = resolve_approved
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            if not stat.S_ISREG(path.lstat().st_mode):
                raise ValueError("private receipt database must be a regular file") from None
        else:
            os.close(fd)
        with self._connect() as db, self._write(db):
            app_id, = db.execute("PRAGMA application_id").fetchone()
            version, = db.execute("PRAGMA user_version").fetchone()
            # Refuse to stamp or migrate another database, even with app_id=0.
            if (app_id, version) == (0, 0):
                if db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                    raise ValueError("receipt store requires a dedicated database")
                db.execute(_SCHEMA)
                db.execute(f"PRAGMA application_id = {_APP_ID}")
                db.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
            elif (app_id, version) != (_APP_ID, _SCHEMA_VERSION):
                raise ValueError("unsupported private receipt database")

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self._path, isolation_level=None)) as db:
            yield db

    @staticmethod
    @contextmanager
    def _write(db):
        db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            db.rollback()
            raise
        else:
            db.commit()

    def issue(self, *, owner_key, battle_format, battle_id):
        """Ask the bound verifier; callers cannot submit a record or a verdict."""
        _validate_scope(owner_key, battle_format)
        _validate_battle_id(battle_id)
        approved = self._resolve_approved(owner_key, battle_format, battle_id)
        if type(approved) is not ApprovedObservation or approved.reuse_permitted is not True:
            raise ValueError("approved observation unavailable")
        row = approved.observation
        if (type(row) is not ScopedMatchRecord or row.owner_key != owner_key or
                row.battle_format != battle_format or row.evidence != "verified_observed"):
            raise ValueError("approved observation unavailable")
        record = row.record
        if not isinstance(record, Mapping) or record.get("battle_id") != battle_id:
            raise ValueError("approved observation unavailable")
        source = record.get("source")
        if type(source) is not str or source not in EVIDENCE_SOURCES["verified_observed"]:
            raise ValueError("approved observation unavailable")
        digest = reviewed_projection_sha256(record)

        with self._connect() as db, self._write(db):
            existing = db.execute(
                """SELECT source, projection_sha256, permitted FROM observation_receipts
                   WHERE owner_key=? AND battle_format=? AND battle_id=?""",
                (owner_key, battle_format, battle_id),
            ).fetchone()
            if existing is None:
                row_count = db.execute(
                    "SELECT COUNT(*) FROM observation_receipts WHERE owner_key=? AND battle_format=?",
                    (owner_key, battle_format),
                ).fetchone()[0]
                if row_count >= MAX_RECORDS:
                    raise ValueError("review receipts exceed the limit")
                db.execute("INSERT INTO observation_receipts VALUES (?, ?, ?, ?, ?, 1)",
                           (owner_key, battle_format, battle_id, source, digest))
            elif existing != (source, digest, 1):
                # Do not replace the immutable witness or revive a withdrawal.
                raise ValueError("reviewed observation cannot be replaced or reissued")
        return ServerObservationReceipt(owner_key, battle_id, battle_format, source, digest, True)

    def withdraw(self, *, owner_key, battle_format, battle_id):
        """Withdraw permission without deleting an approved receipt."""
        _validate_scope(owner_key, battle_format)
        _validate_battle_id(battle_id)
        with self._connect() as db, self._write(db):
            result = db.execute(
                """UPDATE observation_receipts SET permitted=0
                   WHERE owner_key=? AND battle_format=? AND battle_id=? AND permitted=1""",
                (owner_key, battle_format, battle_id),
            )
            return result.rowcount == 1

    def joined_rows(self, *, owner_key, battle_format, records):
        """Join the whole bounded receipt scope, not a caller-selected subset.

        The records mapping comes from the trusted loader for the same owner;
        this verifies reviewed rows but does not certify a complete real-world
        observation window. Missing approved records are reported by the join.
        """
        _validate_scope(owner_key, battle_format)
        if not isinstance(records, Mapping) or len(records) > MAX_RECORDS:
            raise ValueError("review records exceed the limit")
        scoped_records = {}
        for battle_id, row in records.items():
            _validate_battle_id(battle_id)
            if (type(row) is not ScopedMatchRecord or row.owner_key != owner_key or
                    row.battle_format != battle_format or not isinstance(row.record, Mapping) or
                    row.record.get("battle_id") != battle_id):
                raise ValueError("review record scope mismatch")
            scoped_records[battle_id] = row.record
        with self._connect() as db:
            receipts = [
                ServerObservationReceipt(owner_key, battle_id, battle_format, source, digest, bool(permitted))
                for battle_id, source, digest, permitted in db.execute(
                    """SELECT battle_id, source, projection_sha256, permitted FROM observation_receipts
                       WHERE owner_key=? AND battle_format=? ORDER BY battle_id LIMIT ?""",
                    (owner_key, battle_format, MAX_RECORDS + 1),
                )
            ]
        if len(receipts) > MAX_RECORDS:
            raise ValueError("review receipts exceed the limit")
        return reviewed_observation_rows(scoped_records, receipts, owner_key=owner_key, battle_format=battle_format)
