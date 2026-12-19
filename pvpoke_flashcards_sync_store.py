"""Owner-scoped SQLite flashcard progress. The route authenticates the owner."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat


MAX_REV = 2**53 - 1
MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_VALUE_BYTES = 512 * 1024
PAGE_BYTES = 2 * 1024 * 1024
MAX_BATCH = PAGE_ROWS = 128
MAX_RECEIPTS = 250_000
MAX_OWNER_BYTES = 96 * 1024 * 1024

_TOKEN = r"[a-zA-Z0-9_-]{1,100}"
_PART = re.compile(_TOKEN)
_CARD = re.compile(rf"{_TOKEN}\|{_TOKEN}\|(?:{_TOKEN}|sequence:{_TOKEN}(?:>{_TOKEN}){{3}})")
_DECK = re.compile(r"custom:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
_OP = re.compile(r"[a-zA-Z0-9_-]{16,128}")
_OWNER = re.compile(r"[a-zA-Z0-9_.:-]{1,196}")
_REVIEW_FIELDS = {"id", "signature", "reps", "ease", "interval", "due", "lapses", "seen"}
_DECK_FIELDS = {"id", "name", "source", "rows"}
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS flash_sync_owners (
        owner TEXT PRIMARY KEY, revision INTEGER NOT NULL, operations INTEGER NOT NULL,
        bytes INTEGER NOT NULL) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS flash_sync_entries (
        owner TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, rev INTEGER NOT NULL,
        payload BLOB, PRIMARY KEY(owner, kind, id), UNIQUE(owner, rev)) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS flash_sync_receipts (
        owner TEXT NOT NULL, op_id TEXT NOT NULL, digest TEXT NOT NULL, kind TEXT NOT NULL,
        id TEXT NOT NULL, rev INTEGER NOT NULL, accepted INTEGER NOT NULL,
        rejected BLOB, PRIMARY KEY(owner, op_id)) WITHOUT ROWID""",
)


class FlashcardsSyncError(ValueError):
    def __init__(self, code, status):
        super().__init__(code)
        self.code = code
        self.status = status


def _invalid():
    return FlashcardsSyncError("invalid_flashcards_sync", 400)


def _unavailable():
    return FlashcardsSyncError("flashcards_sync_unavailable", 503)


def _dump(value):
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise _invalid() from exc


def _rev(value):
    return type(value) is int and 0 <= value <= MAX_REV


def _number(value):
    return type(value) in (int, float) and 0 <= value <= MAX_REV and math.isfinite(value)


def _string(value, maximum):
    return type(value) is str and 0 < len(value) <= maximum


def _matches(pattern, value):
    return type(value) is str and len(value) <= 768 and pattern.fullmatch(value) is not None


def _tokens(items, maximum=256):
    return type(items) is list and len(items) <= maximum and all(_matches(_PART, x) for x in items)


def _valid_row(row):
    if (type(row) is not dict or not {"species", "fast", "charged"} <= row.keys()
            or row.keys() - {"species", "fast", "charged", "sequences"}):
        return False
    if not (_matches(_PART, row["species"]) and _tokens(row["fast"]) and _tokens(row["charged"])):
        return False
    if "sequences" not in row:
        return True
    seq = row["sequences"]
    return (type(seq) is list and 1 <= len(seq) <= 256
            and all(_tokens(path, 4) and len(path) == 4 for path in seq))


def _valid_review(value, ident):
    if (type(value) is not dict or value.get("id") != ident or not _REVIEW_FIELDS <= value.keys()
            or value.keys() - (_REVIEW_FIELDS | {"last", "lastCorrect"})):
        return False
    if not all(_number(value[key]) for key in ("reps", "ease", "interval", "due", "lapses", "seen")):
        return False
    if "last" in value and not _number(value["last"]):
        return False
    if "lastCorrect" in value and type(value["lastCorrect"]) is not bool:
        return False
    if not _string(value["signature"], 128):
        return False
    try:
        signature = json.loads(value["signature"])
    except (ValueError, RecursionError):
        return False
    return (type(signature) is list and len(signature) in (2, 5)
            and all(type(v) in (int, float) and 0 < v <= 100 for v in signature))


def _valid_deck(value, ident):
    if (type(value) is not dict or value.get("id") != ident or value.get("source") != "custom"
            or not _DECK_FIELDS <= value.keys() or value.keys() - (_DECK_FIELDS | {"extra", "excluded"})
            or not _string(value["name"], 300)):
        return False
    for key in ("rows", "extra"):
        rows = value.get(key, [])
        if type(rows) is not list or len(rows) > 12_000 or not all(_valid_row(r) for r in rows):
            return False
    excluded = value.get("excluded", [])
    return (type(excluded) is list and len(excluded) <= 20_000
            and all(_matches(_CARD, card) for card in excluded))


def _parse(request):
    if (type(request) is not dict or set(request) != {"since", "changes"} or not _rev(request["since"])
            or type(request["changes"]) is not list or len(request["changes"]) > MAX_BATCH):
        raise _invalid()
    ops, seen, bytes_total = [], set(), 64
    common = {"kind", "id", "base_rev", "op_id"}
    for op in request["changes"]:
        if type(op) is not dict or set(op) not in (common | {"value"}, common | {"delete"}):
            raise _invalid()
        kind, ident, base, op_id = (op[k] for k in ("kind", "id", "base_rev", "op_id"))
        if (kind not in ("review", "deck") or not _matches(_CARD if kind == "review" else _DECK, ident)
                or not _rev(base) or not _matches(_OP, op_id) or op_id in seen):
            raise _invalid()
        seen.add(op_id)
        if "value" in op:
            value = op["value"]
            if not (_valid_review if kind == "review" else _valid_deck)(value, ident):
                raise _invalid()
            payload = _dump(value)
            if len(payload) > MAX_VALUE_BYTES:
                raise FlashcardsSyncError("flashcards_sync_value_too_large", 413)
        else:
            if op["delete"] is not True or base == 0:
                raise _invalid()
            payload = None
        original = _dump(op)
        bytes_total += len(original) + 1
        if bytes_total > MAX_REQUEST_BYTES:
            raise FlashcardsSyncError("flashcards_sync_request_too_large", 413)
        ops.append((kind, ident, base, op_id, payload, hashlib.sha256(original).hexdigest(), original))
    return request["since"], ops


class FlashcardsSyncStore:
    """Explicit protected SQLite file. Device timestamps are data, not ordering."""

    def __init__(self, path):
        if not path or not Path(path).is_absolute():
            raise _unavailable()
        self.path = Path(path)

    def _open(self):
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise _unavailable()
        finally:
            os.close(fd)
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        try:
            db.execute("BEGIN IMMEDIATE")
            for stmt in _SCHEMA:
                db.execute(stmt)
            return db
        except BaseException:
            db.close()
            raise

    def sync(self, owner, request):
        if not _matches(_OWNER, owner):
            raise FlashcardsSyncError("flashcards_sync_owner_required", 401)
        since, ops = _parse(request)
        db = None
        try:
            db = self._open()
            result = self._sync(db, owner, since, ops)
            db.commit()
            return result
        except (OSError, sqlite3.Error, UnicodeError, json.JSONDecodeError) as exc:
            raise _unavailable() from exc
        finally:
            if db is not None:
                db.close()

    def _sync(self, db, owner, since, ops):
        selected = db.execute(
            "SELECT revision, operations, bytes FROM flash_sync_owners WHERE owner=?",
            (owner,)).fetchone()
        revision, count, byte_count = selected or (0, 0, 0)
        if since > revision:
            raise FlashcardsSyncError("flashcards_sync_cursor_ahead", 409)
        accepted, conflicts = [], []
        for kind, ident, base, op_id, payload, digest, original in ops:
            cached = db.execute(
                "SELECT digest, rev, accepted FROM flash_sync_receipts WHERE owner=? AND op_id=?",
                (owner, op_id)).fetchone()
            if cached is not None:
                prev_digest, result_rev, success = cached
                if prev_digest != digest:
                    raise FlashcardsSyncError("flashcards_sync_operation_reused", 409)
            else:
                old = db.execute(
                    "SELECT rev, length(payload) FROM flash_sync_entries WHERE owner=? AND kind=? AND id=?",
                    (owner, kind, ident)).fetchone()
                current, old_size = old or (0, 0)
                success = base == current and (payload is not None or old_size is not None)
                result_rev = revision + 1 if success else current
                rejected = None if success else original
                byte_count += 160 + len(op_id) + len(ident) + len(rejected or b"")
                if success:
                    byte_count += len(payload or b"") - (old_size or 0)
                    if old is None:
                        byte_count += 96 + len(ident)
                if count >= MAX_RECEIPTS or byte_count > MAX_OWNER_BYTES or result_rev > MAX_REV:
                    raise FlashcardsSyncError("flashcards_sync_storage_full", 507)
                count += 1
                db.execute("INSERT INTO flash_sync_receipts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           (owner, op_id, digest, kind, ident, result_rev, success, rejected))
                if success:
                    revision = result_rev
                    db.execute(
                        """INSERT INTO flash_sync_entries VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT(owner, kind, id) DO UPDATE
                           SET rev=excluded.rev, payload=excluded.payload""",
                        (owner, kind, ident, revision, payload))
            if success:
                accepted.append(dict(op_id=op_id, rev=result_rev))
            else:
                conflicts.append(dict(op_id=op_id, kind=kind, id=ident, current_rev=result_rev))
        if ops:
            db.execute(
                """INSERT INTO flash_sync_owners VALUES (?, ?, ?, ?)
                   ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,
                   operations=excluded.operations, bytes=excluded.bytes""",
                (owner, revision, count, byte_count))
        changes, page_bytes, cursor = [], 0, since
        rows = db.execute(
            """SELECT kind, id, rev, payload FROM flash_sync_entries
               WHERE owner=? AND rev>? ORDER BY rev LIMIT ?""",
            (owner, since, PAGE_ROWS + 1))
        for kind, ident, rev, payload in rows:
            size = len(payload or b"") + len(ident) + 128
            if len(changes) >= PAGE_ROWS or (changes and page_bytes + size > PAGE_BYTES):
                break
            page_bytes += size
            cursor = rev
            entry = dict(kind=kind, id=ident, rev=rev)
            if payload is None:
                entry["delete"] = True
            else:
                entry["value"] = json.loads(payload)
            changes.append(entry)
        return dict(revision=revision, cursor=cursor, more=cursor < revision, changes=changes,
                    accepted=accepted, conflicts=conflicts)
