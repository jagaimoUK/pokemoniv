"""Private saved Vertex results. Does not invoke the provider or read its budget ledger."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import time
import unicodedata

from pvpoke_tournament_ai import _analysis, _owner, _report_safe
from pvpoke_tournament_budget import Denied

ID = re.compile(r"[0-9a-f]{32}\Z")
MAX_ROWS = 500
PAGE_SIZE = 30
MAX_BYTES = 32_000


def _request_id(value):
    if type(value) is not str or not ID.fullmatch(value):
        raise Denied("invalid_history_request", 400)
    return value


def validate_alias(value):
    if type(value) is not str:
        raise Denied("invalid_history_alias", 400)
    normalized=unicodedata.normalize("NFC",value.strip())
    if len(normalized)>40 or any(unicodedata.category(c).startswith("C") for c in normalized) or any(x in normalized for x in ("@","://")):
        raise Denied("invalid_history_alias", 400)
    return normalized


class TournamentHistory:
    def __init__(self, storage, *, wall=time.time):
        if not isinstance(storage, Path) or not storage.is_absolute() or not storage.is_dir():
            raise Denied("history_unavailable", 503)
        self.path = storage / "tournament_analysis_history.sqlite3"
        self.wall = wall

    def _db(self):
        if self.path.is_symlink():
            raise Denied("history_unavailable", 503)
        db = sqlite3.connect(self.path, timeout=2)
        try:
            db.execute("""CREATE TABLE IF NOT EXISTS analyses(
                owner TEXT NOT NULL, id TEXT NOT NULL, created INTEGER NOT NULL,
                alias TEXT NOT NULL, opponent TEXT NOT NULL, sample INTEGER NOT NULL, result TEXT NOT NULL,
                PRIMARY KEY(owner,id))""")
            db.execute("CREATE INDEX IF NOT EXISTS analyses_owner_time ON analyses(owner,created DESC,id DESC)")
            return db
        except Exception:
            db.close()
            raise

    def save_completed(self, actor, request_id, report, result, *, private_alias=""):
        owner, key = _owner(actor), _request_id(request_id)
        alias=validate_alias(private_alias)
        if type(result) is not dict or result.get("status") != "complete" or not _report_safe(report):
            raise Denied("invalid_history_result", 422)
        obs = report["observations"]
        matches = [{k: row[k] for k in ("id", "series", "game", "lead", "bench") if k in row}
                   for row in obs["matches"]]
        # Provider statements and server simulations stay distinguishable.
        calculations = []
        for c in result.get("calculations", []):
            ev = c["result"]
            calculations.append({"id": ev["id"], "case": c["case_id"],
                "rows": [{k: row[k] for k in ("candidate_id", "status", "outcome") if k in row}
                         for row in ev["rows"]]})
        valid_calcs = {c["id"] for c in calculations if any(row["status"] == "completed" for row in c["rows"])}
        analysis = _analysis(result["analysis"], {r["id"] for r in matches}, valid_calcs)
        opponents = [x for x in report["rosters"]["opponent"] if x is not None]
        counts = {k: obs["sample"][k] for k in ("matches", "lead_known", "trio_known")}
        payload = dict(model="gemini-4-hydrogen", thinking="medium", opponent=opponents,
                       sample=counts, observations=matches, analysis=analysis, calculations=calculations)
        encoded = json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        if len(encoded) > MAX_BYTES:
            raise Denied("history_result_too_large", 422)
        now = int(self.wall())
        try:
            with closing(self._db()) as db:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    existing = db.execute("SELECT alias,result FROM analyses WHERE owner=? AND id=?", (owner, key)).fetchone()
                    if existing:
                        if existing!=(alias,encoded):
                            raise Denied("history_conflict", 409)
                        return key
                    if db.execute("SELECT COUNT(*) FROM analyses WHERE owner=?", (owner,)).fetchone()[0] >= MAX_ROWS:
                        raise Denied("history_full", 409)
                    db.execute("INSERT INTO analyses VALUES(?,?,?,?,?,?,?)",
                               (owner, key, now, alias, json.dumps(opponents), counts["matches"], encoded))
        except (OSError, sqlite3.Error):
            raise Denied("history_unavailable", 503) from None
        return key

    @staticmethod
    def _summary(row):
        return dict(id=row[0], created_at=datetime.fromtimestamp(row[1], timezone.utc).isoformat(),
                    private_alias=row[2], opponent=json.loads(row[3]), observations=row[4])

    def list(self, actor, page, *, private_alias=None):
        owner = _owner(actor)
        if type(page) is not int or not 0 <= page <= MAX_ROWS // PAGE_SIZE:
            raise Denied("invalid_history_request", 400)
        alias=validate_alias(private_alias) if private_alias is not None else None
        if not self.path.exists():
            return {"entries": [], "has_more": False}
        try:
            with closing(self._db()) as db:
                stmt="SELECT id,created,alias,opponent,sample FROM analyses WHERE owner=?"
                params=(owner,)
                if alias is not None:
                    stmt+=" AND alias=?"
                    params+=(alias,)
                rows=db.execute(stmt+" ORDER BY created DESC,id DESC LIMIT ? OFFSET ?",
                                params+(PAGE_SIZE+1,page*PAGE_SIZE)).fetchall()
            return {"entries": [self._summary(r) for r in rows[:PAGE_SIZE]], "has_more": len(rows)>PAGE_SIZE}
        except Denied:
            raise
        except (OSError, sqlite3.Error, ValueError):
            raise Denied("history_unavailable", 503) from None

    def read(self, actor, key):
        owner, key = _owner(actor), _request_id(key)
        if not self.path.exists():
            raise Denied("history_not_found", 404)
        try:
            with closing(self._db()) as db:
                row = db.execute("SELECT id,created,alias,opponent,sample,result FROM analyses WHERE owner=? AND id=?",
                                 (owner, key)).fetchone()
            if row is None:
                raise Denied("history_not_found", 404)
            return {**self._summary(row), "analysis_record": json.loads(row[5])}
        except Denied:
            raise
        except (OSError, sqlite3.Error, ValueError):
            raise Denied("history_unavailable", 503) from None
