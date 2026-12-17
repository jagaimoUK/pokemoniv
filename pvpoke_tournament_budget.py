"""Durable spend admission for optional tournament analysis. No SDK or credentials."""
from contextlib import contextmanager
from datetime import datetime, timezone
import sqlite3
from pathlib import Path


class Denied(ValueError):
    def __init__(self, reason, status):
        super().__init__(reason)
        self.reason, self.status = reason, status


class Ledger:
    def __init__(self, path, *, require_existing=False):
        if not path or str(path) == ":memory:":
            raise ValueError("Persistent budget path required")
        self.path = path
        self.existing_uri = Path(path).resolve().as_uri()+"?mode=rw" if require_existing else None
        with self._write() as db:
            if require_existing:
                # Never replace an absent or empty standing grant ledger with
                # a fresh database, including after a lost mount or restore.
                db.execute("SELECT owner,request_id,sequence,started,charge,settled FROM tournament_ai_call LIMIT 0")
                db.execute("SELECT owner,request_id,fingerprint,started,state FROM tournament_ai_run LIMIT 0")
                db.execute("SELECT reason FROM tournament_ai_stop LIMIT 0")
                return
            db.execute("""CREATE TABLE IF NOT EXISTS tournament_ai_run(
                owner TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
                started INTEGER NOT NULL, state TEXT NOT NULL,
                PRIMARY KEY(owner,request_id), UNIQUE(owner,fingerprint))""")
            db.execute("""CREATE TABLE IF NOT EXISTS tournament_ai_call(
                owner TEXT NOT NULL, request_id TEXT NOT NULL, sequence INTEGER NOT NULL,
                started INTEGER NOT NULL, charge INTEGER NOT NULL, settled INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(owner,request_id,sequence))""")
            db.execute("CREATE INDEX IF NOT EXISTS tournament_ai_call_period ON tournament_ai_call(started)")
            db.execute("CREATE TABLE IF NOT EXISTS tournament_ai_stop(reason TEXT PRIMARY KEY)")

    @staticmethod
    def _not_stopped(db):
        if db.execute("SELECT 1 FROM tournament_ai_stop LIMIT 1").fetchone():
            raise Denied("budget_unavailable",503)

    @contextmanager
    def _write(self):
        try:
            db=sqlite3.connect(self.existing_uri or self.path, uri=self.existing_uri is not None,
                               timeout=2, isolation_level=None)
            try:
                db.execute("BEGIN IMMEDIATE")
                yield db
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.rollback()
                raise
            finally:
                db.close()
        except (sqlite3.Error, OSError):
            raise Denied("budget_unavailable",503) from None

    def start(self, owner, request_id, fingerprint, now, *, owner_slots, global_slots, minute):
        with self._write() as db:
            self._not_stopped(db)
            if db.execute("SELECT 1 FROM tournament_ai_run WHERE owner=? AND (request_id=? OR fingerprint=?)",
                          (owner,request_id,fingerprint)).fetchone():
                raise Denied("duplicate_request",409)
            active = db.execute("SELECT COUNT(*),COALESCE(SUM(owner=?),0) FROM tournament_ai_run WHERE state IN ('active','cancelled')",
                                (owner,)).fetchone()
            if active[0] >= global_slots or active[1] >= owner_slots:
                raise Denied("concurrent_limit",429)
            recent=db.execute("SELECT COUNT(*),COALESCE(SUM(owner=?),0) FROM tournament_ai_run WHERE started>?",
                              (owner,now-60)).fetchone()
            if recent[0] >= minute[0] or recent[1] >= minute[1]:
                raise Denied("rate_limit",429)
            db.execute("INSERT INTO tournament_ai_run VALUES(?,?,?,?,'active')",(owner,request_id,fingerprint,now))

    def _active(self, db, owner, request_id):
        row=db.execute("SELECT state FROM tournament_ai_run WHERE owner=? AND request_id=?",(owner,request_id)).fetchone()
        if row != ("active",):
            raise Denied("cancelled" if row==("cancelled",) else "not_found",409 if row else 404)

    def ensure_active(self, owner, request_id):
        with self._write() as db:
            self._active(db,owner,request_id)

    def reserve(self, owner, request_id, sequence, now, cost, caps, *, lifetime_cap=None):
        if type(cost) is not int or cost<=0 or not 0<=sequence<=3:
            raise Denied("budget_unavailable",503)
        stamp=datetime.fromtimestamp(now,timezone.utc)
        day=int(stamp.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
        month=int(stamp.replace(day=1,hour=0,minute=0,second=0,microsecond=0).timestamp())
        with self._write() as db:
            self._not_stopped(db)
            self._active(db,owner,request_id)
            if lifetime_cap is not None:
                used=db.execute("SELECT COALESCE(SUM(charge),0) FROM tournament_ai_call").fetchone()[0]
                if used+cost>lifetime_cap:
                    raise Denied("budget_limit",429)
            for bound,global_limit,owner_limit in ((day,caps[0],caps[1]),(month,caps[2],caps[3])):
                used,personal=db.execute(
                    "SELECT COALESCE(SUM(charge),0),COALESCE(SUM(CASE WHEN owner=? THEN charge ELSE 0 END),0) "
                    "FROM tournament_ai_call WHERE started>=?",(owner,bound)).fetchone()
                if used+cost>global_limit or personal+cost>owner_limit:
                    raise Denied("budget_limit",429)
            db.execute("INSERT INTO tournament_ai_call(owner,request_id,sequence,started,charge) VALUES(?,?,?,?,?)",
                       (owner,request_id,sequence,now,cost))

    def settle(self, owner, request_id, sequence, actual, *, in_policy=True):
        if type(actual) is not int or actual<0:
            raise Denied("budget_unavailable",503)
        with self._write() as db:
            row=db.execute("SELECT charge FROM tournament_ai_call WHERE owner=? AND request_id=? AND sequence=? AND settled=0",
                           (owner,request_id,sequence)).fetchone()
            if row is None:
                raise Denied("budget_unavailable",503)
            # Even a reported overrun is recorded at the real reported cost.
            db.execute("UPDATE tournament_ai_call SET charge=?,settled=1 WHERE owner=? AND request_id=? AND sequence=?",
                       (actual,owner,request_id,sequence))
            within=(in_policy is True and actual<=row[0])
            if not within:
                # A verified usage-contract failure needs explicit operational
                # review. Neither a restart nor a new owner clears this latch.
                db.execute("INSERT OR IGNORE INTO tournament_ai_stop VALUES('usage_overrun')")
        return within

    def cancel(self, owner, request_id):
        with self._write() as db:
            row=db.execute("SELECT state FROM tournament_ai_run WHERE owner=? AND request_id=?",(owner,request_id)).fetchone()
            if not row:
                raise Denied("not_found",404)
            if row==("active",):
                db.execute("UPDATE tournament_ai_run SET state='cancelled' WHERE owner=? AND request_id=?",
                           (owner,request_id))
            return row in (("active",),("cancelled",))

    def close(self, owner, request_id):
        # No time-based lease resurrection. A crash leaves held quota and an
        # occupied slot for explicit isolated ops review, not another paid try.
        with self._write() as db:
            db.execute("UPDATE tournament_ai_run SET state='closed' WHERE owner=? AND request_id=?",
                       (owner,request_id))
