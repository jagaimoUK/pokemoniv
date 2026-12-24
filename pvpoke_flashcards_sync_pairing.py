"""Flashcards-only, revocable device link. Bearer values never enter the DB."""
import hashlib
import re
import secrets
import sqlite3
import time

from pvpoke_flashcards_sync_store import FlashcardsSyncError, _unavailable

OWNER = re.compile(r"[A-Za-z0-9_.:-]{1,196}")
PAIR = re.compile(r"fc1p\.[A-Za-z0-9_-]{43}")
DEVICE = re.compile(r"fc1d\.[A-Za-z0-9_-]{43}")
IDENT = re.compile(r"[a-f0-9]{64}")
SCHEMA = """CREATE TABLE IF NOT EXISTS flash_sync_links (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL,
    expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID"""


def matches(pattern, value):
    return isinstance(value, str) and len(value) <= 196 and pattern.fullmatch(value) is not None


def fingerprint(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class FlashcardsPairing:
    def __init__(self, store, clock=time.time):
        self.store, self.clock = store, clock

    def transact(self, action):
        db = None
        try:
            db = self.store._open()
            db.execute(SCHEMA)
            result = action(db, int(self.clock()))
            db.commit()
            return result
        except (OSError, sqlite3.Error) as exc:
            raise _unavailable() from exc
        finally:
            if db is not None:
                db.close()

    @staticmethod
    def create(db, owner, kind, now):
        count = db.execute("""SELECT count(*) FROM flash_sync_links
            WHERE owner=? AND kind=? AND expires>? AND revoked=0""", (owner, kind, now)).fetchone()[0]
        if count >= 8:
            raise FlashcardsSyncError("flashcards_connection_limit", 409)
        pair = kind == "pair"
        token = ("fc1p." if pair else "fc1d.") + secrets.token_urlsafe(32)
        expiry = now + (300 if pair else 30 * 86400)
        db.execute("INSERT INTO flash_sync_links VALUES (?,?,?,?,0)", (fingerprint(token), owner, kind, expiry))
        return {"pairing_code" if pair else "connection": token, "expires_at": expiry}

    def issue(self, owner):
        if not matches(OWNER, owner):
            raise FlashcardsSyncError("flashcards_sync_owner_required", 401)

        def create(db, now):
            db.execute("DELETE FROM flash_sync_links WHERE expires<=?", (now,))
            return self.create(db, owner, "pair", now)
        return self.transact(create)

    def redeem(self, code):
        if not matches(PAIR, code):
            return None

        def redeem(db, now):
            key = fingerprint(code)
            row = db.execute("""SELECT owner FROM flash_sync_links
                WHERE id=? AND kind='pair' AND expires>? AND revoked=0""", (key, now)).fetchone()
            if row is None:
                return None
            result = self.create(db, row[0], "device", now)
            db.execute("UPDATE flash_sync_links SET revoked=1 WHERE id=?", (key,))
            return (row[0], result)
        return self.transact(redeem)

    def owner(self, token):
        if not matches(DEVICE, token):
            return None

        def lookup(db, now):
            row = db.execute("""SELECT owner FROM flash_sync_links
                WHERE id=? AND kind='device' AND expires>? AND revoked=0""", (fingerprint(token), now)).fetchone()
            return row[0] if row else None
        return self.transact(lookup)

    def links(self, owner):
        if not matches(OWNER, owner):
            return []
        return self.transact(lambda db, now: [
            dict(id=i, expires_at=e) for i,e in db.execute("""SELECT id,expires FROM flash_sync_links
               WHERE owner=? AND kind='device' AND expires>? AND revoked=0
               ORDER BY expires,id""", (owner,now))])

    def revoke(self, owner, ident):
        if not matches(OWNER, owner) or not matches(IDENT, ident):
            return False
        return self.transact(lambda db, now: db.execute("""UPDATE flash_sync_links SET revoked=1
           WHERE owner=? AND id=? AND kind='device' AND revoked=0 AND expires>?""",
           (owner, ident, now)).rowcount == 1)
