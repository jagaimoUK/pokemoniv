"""Private saved Vertex results. Does not invoke the provider or read its budget ledger."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import time
import unicodedata

from pvpoke_tournament_ai import REPORT_SCHEMA_EVENT, _analysis, _owner, _report_safe
from pvpoke_tournament_budget import Denied

ID = re.compile(r"[0-9a-f]{32}\Z")
EVENT_ID = re.compile(r"[A-Za-z0-9_-]{1,40}\Z")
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
            db.execute("""CREATE TABLE IF NOT EXISTS tournament_analysis_links_v1(
                owner TEXT NOT NULL,analysis TEXT NOT NULL,opponent_id TEXT NOT NULL,roster_id TEXT NOT NULL,
                PRIMARY KEY(owner,analysis))""")
            db.execute("CREATE INDEX IF NOT EXISTS tr_history_opponent ON tournament_analysis_links_v1(owner,opponent_id)")
            db.execute("""CREATE TABLE IF NOT EXISTS tournament_analysis_events_v1(
                owner TEXT NOT NULL,analysis TEXT NOT NULL,event_id TEXT NOT NULL,scope_opponent TEXT,
                PRIMARY KEY(owner,analysis))""")
            return db
        except Exception:
            db.close()
            raise

    def save_completed(self, actor, request_id, report, result, *, private_alias="", registry_link=None, event_link=None,
                       record_selection=False, priority_cards=None, verified_record_refs=None):
        owner, key = _owner(actor), _request_id(request_id)
        alias=validate_alias(private_alias)
        if registry_link is not None:
            if type(registry_link) is not tuple or len(registry_link)!=2:
                raise Denied("invalid_history_request",400)
            registry_link=tuple(_request_id(key) for key in registry_link)
        if type(result) is not dict or result.get("status") != "complete" or not _report_safe(report):
            raise Denied("invalid_history_result", 422)
        event_report = report["schema"] == REPORT_SCHEMA_EVENT
        if (type(record_selection) is not bool or (record_selection and (event_link is not None or registry_link is not None))
                or event_report != (event_link is not None or record_selection)):
            raise Denied("invalid_history_request",400)
        if event_link is not None:
            if (type(event_link) is not tuple or len(event_link)!=2 or type(event_link[0]) is not str
                    or not EVENT_ID.fullmatch(event_link[0])):
                raise Denied("invalid_history_request",400)
            event_link=(event_link[0],_request_id(event_link[1]) if event_link[1] is not None else None)
        obs = report["observations"]
        matches = [{k: row[k] for k in ("id", "series", "game", "lead", "bench", "outcome") if k in row}
                   for row in obs["matches"]]
        # Provider statements and server simulations stay distinguishable.
        calculations = []
        for c in result.get("calculations", []):
            ev = c["result"]
            calculations.append({"id": ev["id"], "case": c["case_id"],
                "rows": [{k: row[k] for k in ("candidate_id", "status", "outcome") if k in row}
                         for row in ev["rows"]]})
        valid_calcs = {c["id"] for c in calculations if any(row["status"] == "completed" for row in c["rows"])}
        # The snapshot already validated the anonymous static fact and counted
        # only completed shield scenarios. Keep referenced facts in paid history.
        if event_report and report["analysis"]["static"] is not None:
            valid_calcs.add(report["analysis"]["static"]["id"])
        analysis = _analysis(result["analysis"], {r["id"] for r in matches}, valid_calcs)
        opponents = ([] if event_report else [x for x in report["rosters"]["opponent"] if x is not None])
        counts = (dict(matches=obs["sample"]["games"],lead_known=obs["sample"]["lead_known"],trio_known=obs["sample"]["trio_known"])
                  if event_report else {k: obs["sample"][k] for k in ("matches", "lead_known", "trio_known")})
        payload = dict(model=result.get("model","gemini-4-hydrogen"), thinking=result.get("thinking","medium"), opponent=opponents,
                       sample=counts, observations=matches, analysis=analysis, calculations=calculations)
        if event_report:
            payload["event_report"]=report
            # Produced exclusively after provider response from the private
            # owner-scoped snapshot; never a provider or client input field.
            if priority_cards:
                payload["priority_cards"]=priority_cards
        if record_selection:
            payload["record_selection"]=True
            if verified_record_refs is not None:
                if (type(verified_record_refs) is not list or len(verified_record_refs) != len(matches)
                    or any(not isinstance(ref,str) or not re.fullmatch(r"[A-Za-z0-9_-]{64}",ref)
                           for ref in verified_record_refs)):
                    raise Denied("invalid_history_request",400)
                payload["verified_record_refs"]=verified_record_refs
        if "opponent_moves" in report:
            payload["opponent_moves"] = report["opponent_moves"]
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
                        link=db.execute("SELECT opponent_id,roster_id FROM tournament_analysis_links_v1 WHERE owner=? AND analysis=?", (owner,key)).fetchone()
                        event=db.execute("SELECT event_id,scope_opponent FROM tournament_analysis_events_v1 WHERE owner=? AND analysis=?",(owner,key)).fetchone()
                        if existing!=(alias,encoded) or link!=registry_link or event!=event_link:
                            raise Denied("history_conflict", 409)
                        return key
                    if db.execute("SELECT COUNT(*) FROM analyses WHERE owner=?", (owner,)).fetchone()[0] >= MAX_ROWS:
                        raise Denied("history_full", 409)
                    db.execute("INSERT INTO analyses VALUES(?,?,?,?,?,?,?)",
                               (owner, key, now, alias, json.dumps(opponents), counts["matches"], encoded))
                    if registry_link is not None:
                        db.execute("INSERT INTO tournament_analysis_links_v1 VALUES(?,?,?,?)",(owner,key,*registry_link))
                    if event_link is not None:
                        db.execute("INSERT INTO tournament_analysis_events_v1 VALUES(?,?,?,?)",(owner,key,*event_link))
        except (OSError, sqlite3.Error):
            raise Denied("history_unavailable", 503) from None
        return key

    @staticmethod
    def _summary(row, *, record_selection=False):
        result=dict(id=row[0], created_at=datetime.fromtimestamp(row[1], timezone.utc).isoformat(),
                    private_alias=row[2], opponent=json.loads(row[3]), observations=row[4])
        if row[5] is not None:
            result.update(opponent_id=row[5],roster_id=row[6])
        if row[7] is not None:
            result.update(event_id=row[7],scope_opponent_id=row[8])
        if record_selection:
            result["record_selection"]=True
        return result

    def list(self, actor, page, *, private_alias=None, opponent_id=None, event_id=None):
        owner = _owner(actor)
        if type(page) is not int or not 0 <= page <= MAX_ROWS // PAGE_SIZE:
            raise Denied("invalid_history_request", 400)
        alias=validate_alias(private_alias) if private_alias is not None else None
        opponent=_request_id(opponent_id) if opponent_id is not None else None
        if event_id is not None and (type(event_id) is not str or not EVENT_ID.fullmatch(event_id)):
            raise Denied("invalid_history_request",400)
        if not self.path.exists():
            return {"entries": [], "has_more": False}
        try:
            with closing(self._db()) as db:
                stmt="""SELECT a.id,a.created,a.alias,a.opponent,a.sample,l.opponent_id,l.roster_id,e.event_id,e.scope_opponent,
                    CASE WHEN json_valid(a.result) THEN json_extract(a.result,'$.record_selection') END
                  FROM analyses a LEFT JOIN tournament_analysis_links_v1 l ON l.owner=a.owner AND l.analysis=a.id
                  LEFT JOIN tournament_analysis_events_v1 e ON e.owner=a.owner AND e.analysis=a.id WHERE a.owner=?"""
                params=(owner,)
                if alias is not None:
                    stmt+=" AND a.alias=?"
                    params+=(alias,)
                if event_id is not None:
                    stmt+=" AND e.event_id=? AND e.scope_opponent IS ?"
                    params+=(event_id,opponent)
                elif opponent is not None:
                    stmt+=" AND (l.opponent_id=? OR e.scope_opponent=?)"
                    params+=(opponent,opponent)
                rows=db.execute(stmt+" ORDER BY a.created DESC,a.id DESC LIMIT ? OFFSET ?",
                                params+(PAGE_SIZE+1,page*PAGE_SIZE)).fetchall()
            return {"entries": [self._summary(r, record_selection=r[9]==1) for r in rows[:PAGE_SIZE]], "has_more": len(rows)>PAGE_SIZE}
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
                row = db.execute("""SELECT a.id,a.created,a.alias,a.opponent,a.sample,l.opponent_id,l.roster_id,e.event_id,e.scope_opponent,a.result
                    FROM analyses a LEFT JOIN tournament_analysis_links_v1 l ON l.owner=a.owner AND l.analysis=a.id
                    LEFT JOIN tournament_analysis_events_v1 e ON e.owner=a.owner AND e.analysis=a.id WHERE a.owner=? AND a.id=?""", (owner,key)).fetchone()
            if row is None:
                raise Denied("history_not_found", 404)
            result=json.loads(row[9])
            return {**self._summary(row, record_selection=result.get("record_selection") is True), "analysis_record": result}
        except Denied:
            raise
        except (OSError, sqlite3.Error, ValueError):
            raise Denied("history_unavailable", 503) from None
