"""Owner-scoped, manually copied consultation packets and external answers."""
from contextlib import closing
import json
import re
import secrets
import time

import pvpoke_tournament_cp_projection as cp
import pvpoke_tournament_event_analysis as events
from pvpoke_tournament_ai import CALC_ID, MATCH_ID, REDACT_TOKEN, REQUEST_ID, _atom, _json, _owner, digest
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_history import EVENT_ID, PAGE_SIZE
from pvpoke_tournament_registry import FIELDS, ID
from pvpoke_tournament_rehearsal import _snapshot

ISSUE = "issue-consultation"
PRIOR = "register-prior-consultation"
SAVE = "save-consultation-answer"
LIST = "list-consultations"
READ = "read-consultation"
REVOKE = "revoke-consultation"
PRACTICE = "consultation-practice"
OPERATIONS = (ISSUE, PRIOR, SAVE, LIST, READ, REVOKE, PRACTICE)
SCHEMA = "tournament-chatgpt-consultation-v1"
PRIOR_SCHEMA = "tournament-chatgpt-prior-v1"
MAX_RAW_BYTES = 24_000
RECORD_REF = re.compile(r"[A-Za-z0-9_-]{64}\Z")
ROLE_TOKEN = re.compile(r"[A-Za-z0-9_-]{32}\Z")
ITEMS = {"teams", "games", "summary", "cp", "roles"}
M_FIELDS = {"selected", "lead", "outcome", "own_selected", "own_lead"}
KINDS = {"selection", "roles", "matchup", "battle_decision", "practice", "uncertainty"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tournament_consultations_v1(
    owner TEXT NOT NULL, id TEXT NOT NULL, version TEXT NOT NULL, created INTEGER NOT NULL,
    scope_key TEXT NOT NULL, binding TEXT NOT NULL, packet TEXT NOT NULL,
    prior_id TEXT, revoked INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(owner,id), UNIQUE(owner,prior_id));
CREATE TABLE IF NOT EXISTS tournament_consultation_matches_v1(
    owner TEXT NOT NULL, consultation TEXT NOT NULL, alias TEXT NOT NULL, ref TEXT NOT NULL,
    record_id TEXT NOT NULL, event_id TEXT, PRIMARY KEY(owner,consultation,alias),
    UNIQUE(owner,consultation,record_id),
    FOREIGN KEY(owner,consultation) REFERENCES tournament_consultations_v1(owner,id));
CREATE INDEX IF NOT EXISTS tournament_consultation_match_record
    ON tournament_consultation_matches_v1(owner,record_id,consultation);
CREATE INDEX IF NOT EXISTS tournament_consultation_match_event
    ON tournament_consultation_matches_v1(owner,event_id,consultation);
CREATE TABLE IF NOT EXISTS tournament_external_answers_v1(
    owner TEXT NOT NULL, consultation TEXT NOT NULL, version INTEGER NOT NULL, created INTEGER NOT NULL,
    digest TEXT NOT NULL, request_ids TEXT NOT NULL, answer TEXT NOT NULL,
    PRIMARY KEY(owner,consultation,version), UNIQUE(owner,consultation,digest),
    FOREIGN KEY(owner,consultation) REFERENCES tournament_consultations_v1(owner,id));
"""


def _kind_version(stamp, kind):
    keys = ("catalog", "engine", f"{kind}_revision")
    if kind == "roles":
        keys += ("roles_catalog",)
    if isinstance(stamp, dict) and all(isinstance(stamp.get(key), str) and stamp[key] for key in keys):
        return {key: stamp[key] for key in keys}
    return None


def _version_matches(stored, current):
    return bool(stored) and isinstance(current, dict) and all(
        isinstance(version, str) and version and current.get(key) == version
        for key, version in stored.items())


def _invalid():
    return Denied("invalid_consultation_input", 400)


def _keys(value, required, optional=()):
    if type(value) is not dict or not set(required) <= value.keys() <= set(required) | set(optional):
        raise _invalid()


def _text(value, *, limit=None):
    if type(value) is not str or not value.strip():
        raise _invalid()
    try:
        length = len(value.encode("utf-8"))
    except UnicodeEncodeError:
        raise _invalid() from None
    if limit is not None and length > limit:
        raise _invalid()
    return value


def _page(value):
    if type(value) is not int or not 0 <= value <= 1_000_000:
        raise _invalid()
    return value


def _members(slots):
    return [{k: slot[k] for k in FIELDS} for slot in slots]


def _source(db, owner, scope):
    if "refs" in scope:
        return events._selected(db, owner, scope["refs"])
    if db is None:
        raise Denied("tournament_event_not_found", 404)
    rows = list(events._records(db, owner, event=scope["event_id"], opponent=scope.get("opponent_id")))
    if not rows:
        raise Denied("tournament_event_not_found", 404)
    if len(rows) > events.MAX_GAMES:
        raise Denied("tournament_event_too_large", 422)
    return rows


def _roster_versions(db, owner, scope):
    if "event_id" not in scope or not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='tournament_workflow_event_rosters_v1'").fetchone():
        return []
    return [list(row) for row in db.execute("""
        SELECT r.id,r.slots FROM tournament_workflow_event_rosters_v1 e
        JOIN tournament_rosters_v1 r ON r.owner=e.owner AND r.id=e.roster
        WHERE e.owner=? AND e.event_id=? AND (? IS NULL OR r.opponent=?)
        ORDER BY r.id LIMIT ?""", (owner, scope["event_id"], scope.get("opponent_id"),
                                    scope.get("opponent_id"), events.MAX_GAMES+1))]


def _named(rows, owner, match_refs, db):
    names = {}
    has_events = db.execute("SELECT 1 FROM sqlite_master WHERE name='tournament_workflow_events_v1'").fetchone()
    for ref in match_refs.values():
        row = rows[ref]
        if row.event not in names:
            data = db.execute("SELECT name FROM tournament_workflow_events_v1 WHERE owner=? AND event_id=?",
                              (owner, row.event)).fetchone() if has_events and row.event else None
            names[row.event] = data[0] if data else None
    return {alias: {"trainer": rows[ref].name, "event": names[rows[ref].event],
                    "set": rows[ref].set_number, "game": rows[ref].game}
            for alias, ref in match_refs.items()}


def _role_roster(rows, *, own):
    optional = {"atk", "def", "hp", "level_override"} if own else {"cp"}
    if type(rows) is not list or len(rows) != 6:
        return False
    for row in rows:
        if (type(row) is not dict or not set(FIELDS) <= row.keys() <= set(FIELDS) | optional
                or any(type(row[key]) is not str or len(row[key]) > 100 for key in FIELDS)):
            return False
        for key in row.keys() & {"atk", "def", "hp", "cp"}:
            limit = 1500 if key == "cp" else 15
            if type(row[key]) is not int or not 0 <= row[key] <= limit:
                return False
        if "level_override" in row:
            level = row["level_override"]
            if type(level) not in (int, float) or not 1 <= level <= 50 or level * 2 % 1:
                return False
    return True


def _packet(projected, rows, match_refs, items, facts, missing, catalog):
    report = projected["report"]
    packet = {"schema": SCHEMA, "items": items, "match_count": len(match_refs),
              "unverified_count": projected["summary"]["unverified"],
              "matches": [], "calculations": facts, "uncomputed": missing}
    for match in report["observations"]["matches"]:
        row = rows[match_refs[match["id"]]]
        game = events._read_game(row)
        own = game.get("own_pgtm")
        manual = json.loads(row.own) if row.own else None
        if own and not all(events._member(m, catalog) for m in _members(own["slots"])):
            own = None
        if (manual is not None and (type(manual) is not list or len(manual) != 3
                                    or not all(events._member(m, catalog) for m in manual))):
            manual = None
        result = {k: match[k] for k in ("id", "roster", "series", "game")}
        if "games" in items:
            result.update({k: match[k] for k in ("lead", "bench", "selected", "outcome")})
            result.update(own_selected=sorted(m["species"] for m in manual) if manual else
                          sorted(own["slots"][i]["species"] for i in own["picks"]) if own and own["picks"] else None,
                          own_lead=manual[0]["species"] if manual else None)
        if "teams" in items:
            result["registered_own"] = _members(own["slots"]) if own else None
        packet["matches"].append(result)
    if "teams" in items:
        packet["teams"] = {"current_own": report["own"], "opponents": report["opponents"]}
    if "summary" in items:
        packet["summary"] = {k: report["observations"][k] for k in ("sample", "frequencies")}
    return packet


def _structure(value, packet):
    if type(value) is not list or not 1 <= len(value) <= 30:
        raise _invalid()
    matches = {match["id"]: match for match in packet["matches"]}
    calculations = {fact["id"]: fact for fact in packet["calculations"]}
    for item in value:
        _keys(item, ("kind", "matches", "evidence", "hypothesis"), ("counterexample", "next", "practice"))
        if type(item["kind"]) is not str or item["kind"] not in KINDS:
            raise _invalid()
        targets = item["matches"]
        evidence = item["evidence"]
        if (type(targets) is not list or not 1 <= len(targets) <= len(matches)
                or any(not _atom(m, MATCH_ID) or m not in matches for m in targets)
                or len(set(targets)) != len(targets)
                or type(evidence) is not list or not 1 <= len(evidence) <= 40):
            raise Denied("invalid_consultation_evidence", 422)
        covered, computed = set(), set()
        method = {"matchup": "cp", "roles": "roles"}.get(item["kind"])
        for entry in evidence:
            _keys(entry, ("match",), ("field", "calc"))
            match_id = entry["match"]
            if not _atom(match_id, MATCH_ID) or match_id not in targets or len(entry) != 2:
                raise Denied("invalid_consultation_evidence", 422)
            if "calc" in entry:
                calc = entry["calc"]
                fact = calculations.get(calc) if _atom(calc, CALC_ID) else None
                if (not fact or match_id not in fact["matches"]
                        or (method is not None and fact["kind"] != method)):
                    raise Denied("invalid_consultation_evidence", 422)
                computed.add(match_id)
            else:
                field = entry["field"]
                if (type(field) is not str or field not in M_FIELDS
                        or matches[match_id].get(field) in (None, [])):
                    raise Denied("invalid_consultation_evidence", 422)
            covered.add(match_id)
        if covered != set(targets) or (method is not None and computed != covered):
            raise Denied("invalid_consultation_evidence", 422)
        for key in ("hypothesis", "counterexample", "next"):
            if key in item:
                _text(item[key], limit=4800)
        if "practice" in item and item["practice"] != "selection":
            raise _invalid()
    return value


def _role_fact(alias, review):
    """Only paired, completed outcomes, with slot positions and conditions."""
    if not review or not review.get("rows"):
        return None
    baseline, *variants = review["rows"]
    results = []
    attempted = sum(len(v["cells"]) for v in variants)
    completed = 0
    primary = review["info"]["primary"]
    outcomes = {"self_ko_win": "win", "opponent_ko_win": "loss", "simultaneous_ko": "draw"}
    for variant in variants:
        if not variant["paired"]["common"]:
            continue
        cases = []
        for index, (control, candidate) in enumerate(zip(baseline["cells"], variant["cells"])):
            if not all(c["status"] == "completed" and c.get("outcome") in outcomes
                       for c in (control, candidate)):
                continue
            cases.append({"opposition": review["cases"][index], "condition": "primary" if index < primary else "cp_variant",
                          "baseline": outcomes[control["outcome"]], "candidate": outcomes[candidate["outcome"]],
                          "baseline_turns": control["turns"], "candidate_turns": candidate["turns"]})
        if cases:
            results.append(dict(plan=variant["plan"], kind=variant["kind"], mode=variant["mode"], cases=cases))
            completed += len(cases)
    if not results:
        return None
    info = review["info"]
    return dict(kind="roles", matches=[alias], method=info["version"], side=review["side"],
                engine=info["engine"], data=info["data"], seed=info["seed"],
                rules="great_league_full_hp", shields=[2, 2],
                baseline=baseline["plan"], results=results, completed_cells=completed, attempted_cells=attempted)


class Consultations:
    def __init__(self, registry, *, catalog_version=lambda: None, role_lookup=lambda *_: {}, cp_catalog=lambda: None, wall=time.time):
        self.registry = registry
        self.catalog_version = catalog_version
        self.role_lookup = role_lookup
        self.cp_catalog = cp_catalog
        self.wall = wall

    def _write(self, *, create=False):
        db = self.registry.history._db()
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if create:
                db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA)
            else:
                db.execute("BEGIN IMMEDIATE")
            return db
        except Exception:
            db.close()
            raise

    def request(self, actor, args):
        owner = _owner(actor)
        op = args["operation"]
        payload = {k: v for k, v in args.items() if k != "operation"}
        if op in (ISSUE, PRIOR):
            return self.issue(owner, payload, prior=op == PRIOR)
        if op == LIST:
            return self.list(owner, payload)
        if op == READ:
            return self.read(owner, payload)
        if op == SAVE:
            return self.save(owner, payload)
        if op == REVOKE:
            return self.revoke(owner, payload)
        if op == PRACTICE:
            return self.practice(owner, payload)
        raise _invalid()

    def _find(self, db, owner, key):
        if not _atom(key, REQUEST_ID):
            raise _invalid()
        if db is not None and db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='tournament_consultations_v1'").fetchone():
            row = db.execute("""SELECT version,created,binding,packet,revoked FROM tournament_consultations_v1
                                WHERE owner=? AND id=?""", (owner, key)).fetchone()
            if row:
                version, created, binding, packet, revoked = row
                refs = dict(db.execute("""SELECT alias,ref FROM tournament_consultation_matches_v1
                                          WHERE owner=? AND consultation=? ORDER BY alias""", (owner, key)))
                return dict(version=version, created=created, binding=json.loads(binding), packet=json.loads(packet),
                            revoked=bool(revoked), refs=refs)
        raise Denied("consultation_not_found", 404)

    def _current(self, db, owner, binding):
        try:
            rows = _source(db, owner, binding["scope"])
            if ([row.ref(owner) for row in rows] != binding["refs"]
                    or digest(_roster_versions(db, owner, binding["scope"])) != binding["event_rosters"]):
                raise Denied("stale_input", 409)
        except Denied as exc:
            if exc.status in (404, 409, 422):
                raise Denied("stale_consultation", 409) from None
            raise
        return {row.ref(owner): row for row in rows}

    def _verified(self, db, owner, item):
        if item["revoked"]:
            raise Denied("consultation_revoked", 409)
        rows = self._current(db, owner, item["binding"])
        stamp = item["binding"]["calculation_version"]
        if stamp is not None:
            current = self.catalog_version()
            if not isinstance(current, dict):
                raise Denied("consultation_verification_unavailable", 503)
            if not _version_matches(stamp, current):
                raise Denied("stale_consultation", 409)
        return rows

    def _packet_output(self, db, owner, item, rows, key, display):
        packet = dict(item["packet"], consultation_id=key, version=item["version"])
        if display == "named":
            packet["display"] = "personal_named"
            packet["names"] = _named(rows, owner, item["refs"], db)
        return packet

    def issue(self, owner, args, *, prior=False):
        _keys(args, ("own", "items"), ("event_id", "opponent_id", "refs", "display", "cp_receipt", "role_receipt", "role_receipts", "prior"))
        if prior != ("prior" in args):
            raise _invalid()
        scope = {k: args[k] for k in ("event_id", "opponent_id", "refs") if k in args}
        if (set(scope) not in ({"refs"}, {"event_id"}, {"event_id", "opponent_id"})
                or ("event_id" in scope and not _atom(scope["event_id"], EVENT_ID))
                or ("opponent_id" in scope and not _atom(scope["opponent_id"], ID))):
            raise _invalid()
        items, display = args["items"], args.get("display", "anonymous")
        if (type(items) is not list or not items or any(type(i) is not str or i not in ITEMS for i in items)
                or len(set(items)) != len(items) or display not in ("anonymous", "named")
                or ("cp_receipt" in args and "cp" not in items)
                or (args.keys() & {"role_receipt", "role_receipts"} and "roles" not in items)
                or {"role_receipt", "role_receipts"} <= args.keys()):
            raise _invalid()
        items = sorted(items)
        with _snapshot(self.registry) as db:
            source = _source(db, owner, scope)
            roster_versions = digest(_roster_versions(db, owner, scope))
            refs = [row.ref(owner) for row in source]
            rows = dict(zip(refs, source))
            if "event_id" in scope:
                projected = events.prepare_event(self.registry, db, owner, own=args["own"], **scope)
            else:
                projected = events._project(self.registry, owner, source, args["own"])
        match_refs = {m["match_id"]: m["ref"] for m in projected["timeline"]}
        stamp = self.catalog_version() if args.keys() & {"cp_receipt", "role_receipt", "role_receipts"} else None
        facts, missing = self._calculations(owner, args, projected, match_refs, stamp)
        calculation_version = None
        if facts:
            calculation_version = {}
            for kind in {fact["kind"] for fact in facts}:
                calculation_version.update(_kind_version(stamp, kind))
        packet = _packet(projected, rows, match_refs, items, facts, missing, self.registry.load_catalog()["species"])
        binding = dict(scope=scope if "event_id" in scope else {"refs": refs}, refs=refs,
                       event_rosters=roster_versions, calculation_version=calculation_version)
        version = digest([packet, binding])
        prior_id = self._prior(args.get("prior"), binding, packet) if prior else None
        scope_key = digest([scope.get("event_id"), scope.get("opponent_id"),
                            sorted(ref[:40] for ref in refs) if "refs" in scope else None])
        with closing(self._write(create=True)) as db, db:
            rows = self._current(db, owner, binding)
            if calculation_version is not None and not _version_matches(calculation_version, self.catalog_version()):
                raise Denied("stale_consultation", 409)
            existing = db.execute("""SELECT id,revoked FROM tournament_consultations_v1
                                     WHERE owner=? AND scope_key=? AND version=? AND prior_id IS ? AND revoked=0""",
                                  (owner, scope_key, version, prior_id)).fetchone()
            if existing:
                key = existing[0]
            else:
                if prior_id and db.execute("SELECT 1 FROM tournament_consultations_v1 WHERE owner=? AND prior_id=?",
                                           (owner, prior_id)).fetchone():
                    raise Denied("stale_prior_consultation", 409)
                key = secrets.token_hex(16)
                if prior_id is None:
                    db.execute("""UPDATE tournament_consultations_v1 SET revoked=1
                                  WHERE owner=? AND scope_key=? AND prior_id IS NULL AND revoked=0""",
                               (owner, scope_key))
                db.execute("""INSERT INTO tournament_consultations_v1
                              (owner,id,version,created,scope_key,binding,packet,prior_id) VALUES (?,?,?,?,?,?,?,?)""",
                           (owner, key, version, int(self.wall()), scope_key, _json(binding), _json(packet), prior_id))
                db.executemany("""INSERT INTO tournament_consultation_matches_v1
                                  (owner,consultation,alias,ref,record_id,event_id) VALUES (?,?,?,?,?,?)""",
                               [(owner, key, alias, ref, ref[:40], rows[ref].event) for alias, ref in match_refs.items()])
            result = self._packet_output(db, owner, dict(packet=packet, refs=match_refs, version=version), rows, key, display)
            return dict(packet=result, state="current", **self._answers(db, owner, key))

    def _prior(self, manifest, binding, packet):
        _keys(manifest, ("schema", "id", "version", "packet_digest", "refs"))
        if (manifest["schema"] != PRIOR_SCHEMA or not _atom(manifest["id"], REQUEST_ID)
                or not _atom(manifest["version"], REDACT_TOKEN)
                or "event_id" not in binding["scope"] or packet["unverified_count"]
                or manifest["refs"] != binding["refs"]
                or manifest["packet_digest"] != digest(packet)
                or manifest["version"] != digest([manifest["id"], binding["refs"], packet])):
            raise Denied("stale_prior_consultation", 409)
        return manifest["id"]

    def _calculations(self, owner, args, projected, match_refs, stamp):
        facts, missing = [], []
        if "cp" in args["items"]:
            fact = None
            if "cp_receipt" in args:
                receipt = args["cp_receipt"]
                _keys(receipt, ("token", "own_builds", "ruleset"))
                if receipt["ruleset"] != "cp1500-lv50" or not _atom(receipt["token"], REQUEST_ID):
                    raise _invalid()
                own = cp.own_builds(receipt["own_builds"], projected["report"]["own"])
                version = _kind_version(stamp, "cp")
                if version is not None:
                    try:
                        fact = cp.CACHE.get(owner, receipt["token"], cp.CACHE.binding(projected, own, self.cp_catalog()),
                                            calculation_version=version)
                    except Denied as exc:
                        if exc.reason != "stale_cp_evidence":
                            raise
            if fact:
                for row in fact["rows"]:
                    applies = [m["id"] for m in projected["report"]["observations"]["matches"]
                               if m["roster"] == row["roster"]]
                    if not applies:
                        continue
                    for condition in row["conditions"]:
                        facts.append(dict(kind="cp", matches=applies, method=fact["method"], rules=fact["rules"],
                                          data=stamp["catalog"], engine=stamp["engine"],
                                          calculation_revision=stamp["cp_revision"], roster=row["roster"],
                                          own_slot=row["own_slot"], opponent_slot=row["opponent_slot"],
                                          candidates=row["candidate_count"], completed=row["sampled_count"],
                                          total_pairs=fact["total_pairs"], **condition))
            if not facts:
                missing.append(dict(kind="cp", reason="no_verified_matchup"))
            elif any(row["status"] != "computed" for row in fact["rows"]) or len(fact["rows"]) < fact["total_pairs"]:
                missing.append(dict(kind="cp", reason="incomplete_conditions_or_pairs"))
        if "roles" in args["items"]:
            receipts = [args["role_receipt"]] if "role_receipt" in args else args.get("role_receipts", [])
            if type(receipts) is not list or len(receipts) > 3:
                raise _invalid()
            reviews, submitted = {}, set()
            selected_records = {ref[:40] for ref in match_refs.values()}
            current_refs = set(match_refs.values())
            version = _kind_version(stamp, "roles")
            for receipt in receipts:
                _keys(receipt, ("review_refs", "own", "enemy", "plans", "ruleset", "shields"))
                refs, plans = receipt["review_refs"], receipt["plans"]
                if (type(refs) is not list or not 1 <= len(refs) <= 3
                        or any(not _atom(ref, RECORD_REF) or ref[:40] not in selected_records
                               or ref[:40] in submitted for ref in refs)
                        or len({ref[:40] for ref in refs}) != len(refs)
                        or type(plans) is not list or len(plans) != len(refs)
                        or receipt["ruleset"] != "cp1500-lv50-v1"
                        or receipt["shields"] != [2, 2] or any(type(n) is not int for n in receipt["shields"])
                        or not _role_roster(receipt["own"], own=True)
                        or not _role_roster(receipt["enemy"], own=False)):
                    raise _invalid()
                submitted.update(ref[:40] for ref in refs)
                for plan in plans:
                    _keys(plan, ("side", "base", "observed", "lead", "ticket"))
                    if (plan["side"] not in ("own", "enemy") or not _atom(plan["ticket"], ROLE_TOKEN)
                            or (plan["lead"] is not None and (type(plan["lead"]) is not int or plan["lead"] not in range(6)))
                            or any(type(plan[k]) is not list or len(plan[k]) > 3
                                   or any(type(i) is not int or i not in range(6) for i in plan[k])
                                   or len(set(plan[k])) != len(plan[k]) for k in ("base", "observed"))
                            or len(plan["base"]) != 3):
                        raise _invalid()
                eligible = [(ref, plan) for ref, plan in zip(refs, plans) if ref in current_refs]
                if version is not None and eligible and all(
                        member is not None and all((row.get(k) or None) == member[k] for k in FIELDS)
                        for row, member in zip(receipt["own"], projected["report"]["own"])):
                    active_refs, active_plans = map(list, zip(*eligible))
                    reviews.update(self.role_lookup(dict(receipt, review_refs=active_refs, plans=active_plans), stamp))
            for alias, ref in match_refs.items():
                comparison = _role_fact(alias, reviews.get(ref))
                if comparison:
                    facts.append(dict(comparison, calculation_revision=stamp["roles_revision"]))
                if not comparison or comparison["completed_cells"] < comparison["attempted_cells"]:
                    missing.append(dict(kind="roles", match=alias, reason="comparison_incomplete" if comparison
                                        else "no_verified_comparison"))
        for index, fact in enumerate(facts, 1):
            fact["id"] = f"C{index:03d}"
        return facts, missing

    def list(self, owner, args):
        _keys(args, (), ("event_id", "opponent_id", "ref", "refs", "offset"))
        event, ref, opponent = args.get("event_id"), args.get("ref"), args.get("opponent_id")
        offset = _page(args.get("offset", 0))
        unassigned = "event_id" in args and event is None
        if ((event is not None and not _atom(event, EVENT_ID))
                or (ref is not None and not _atom(ref, RECORD_REF))
                or (opponent is not None and not _atom(opponent, ID))
                or ("refs" in args and args.keys() & {"ref", "event_id", "opponent_id"})):
            raise _invalid()
        with _snapshot(self.registry) as db:
            if db is None or not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='tournament_consultations_v1'").fetchone():
                return {"items": [], "more": False}
            ids = None
            if ref is not None or "refs" in args:
                selected = events._selected(db, owner, [ref] if ref is not None else args["refs"])
                ids = _json([row.ref(owner)[:40] for row in selected])
            elif opponent is not None:
                selected = events._records(db, owner, event=event, opponent=opponent,
                                           unassigned_only=unassigned, limit=-1)
                ids = _json([row.ref(owner)[:40] for row in selected])
            rows = db.execute("""
                SELECT c.id,c.version,c.created,c.revoked,c.packet,
                       (SELECT count(*) FROM tournament_external_answers_v1 a
                        WHERE a.owner=c.owner AND a.consultation=c.id)
                FROM tournament_consultations_v1 c WHERE c.owner=:owner
                 AND ((:event IS NULL AND NOT :unassigned AND :ids IS NULL) OR EXISTS(
                    SELECT 1 FROM tournament_consultation_matches_v1 m
                    WHERE m.owner=c.owner AND m.consultation=c.id
                    AND (:event IS NULL OR m.event_id=:event) AND (NOT :unassigned OR m.event_id IS NULL)
                    AND (:ids IS NULL OR m.record_id IN (SELECT value FROM json_each(:ids)))))
                ORDER BY c.created DESC,c.rowid DESC LIMIT :limit OFFSET :offset
            """, dict(owner=owner,event=event,unassigned=unassigned,ids=ids,limit=PAGE_SIZE+1,offset=offset)).fetchall()
        return {"items": [dict(id=k, version=v, created=t, revoked=bool(r), match_count=json.loads(p)["match_count"],
                               answer_count=n) for k, v, t, r, p, n in rows[:PAGE_SIZE]],
                "more": len(rows) > PAGE_SIZE}

    def read(self, owner, args):
        _keys(args, ("id",), ("answer_version", "display"))
        key = args["id"]
        display = args.get("display", "anonymous")
        if display not in ("anonymous", "named"):
            raise _invalid()
        requested = _page(args["answer_version"]) if "answer_version" in args else None
        with _snapshot(self.registry) as db:
            item = self._find(db, owner, key)
            try:
                rows = self._verified(db, owner, item)
                state = "current"
            except Denied as exc:
                if exc.status != 409 and exc.reason != "consultation_verification_unavailable":
                    raise
                rows, state = None, exc.reason
            packet = self._packet_output(db, owner, item, rows, key, display if rows is not None else "anonymous")
            return dict(packet=packet, state=state, **self._answers(db, owner, key, requested))

    @staticmethod
    def _answers(db, owner, key, requested=None):
        versions = [dict(version=v, created=t) for v, t in db.execute("""
            SELECT version,created FROM tournament_external_answers_v1 WHERE owner=? AND consultation=?
            ORDER BY version DESC""", (owner, key))]
        version = requested if requested is not None else versions[0]["version"] if versions else 0
        answer = db.execute("""SELECT answer FROM tournament_external_answers_v1
                               WHERE owner=? AND consultation=? AND version=?""", (owner, key, version)).fetchone()
        if requested is not None and not answer:
            raise Denied("consultation_answer_not_found", 404)
        return dict(answers=versions, answer_version=version, answer=json.loads(answer[0]) if answer else None)

    def save(self, owner, args):
        _keys(args, ("id", "version", "request_id", "previous_version", "raw"), ("structure", "model", "generated_at"))
        key, request_id, previous = args["id"], args["request_id"], _page(args["previous_version"])
        if not _atom(key, REQUEST_ID) or not _atom(args["version"], REDACT_TOKEN) or not _atom(request_id, REQUEST_ID):
            raise _invalid()
        with _snapshot(self.registry) as db:
            self._find(db, owner, key)
        answer = dict(source="external_ai", raw=_text(args["raw"], limit=MAX_RAW_BYTES))
        for field in ("model", "generated_at"):
            if field in args:
                answer[field] = _text(args[field], limit=160)
        with closing(self._write()) as db, db:
            item = self._find(db, owner, key)
            if args["version"] != item["version"]:
                raise Denied("stale_consultation", 409)
            self._verified(db, owner, item)
            if "structure" in args:
                answer["structure"] = _structure(args["structure"], item["packet"])
            fingerprint = digest(answer)
            saved = db.execute("""SELECT version,digest,request_ids FROM tournament_external_answers_v1
                                   WHERE owner=? AND consultation=? ORDER BY version DESC""", (owner, key)).fetchall()
            for version, existing, requests in saved:
                if request_id in json.loads(requests):
                    if fingerprint != existing:
                        raise Denied("consultation_request_conflict", 409)
                    return dict(duplicate=True, **self._answers(db, owner, key, version))
            for version, existing, requests in saved:
                if fingerprint == existing:
                    db.execute("""UPDATE tournament_external_answers_v1 SET request_ids=?
                                  WHERE owner=? AND consultation=? AND version=?""",
                               (_json([*json.loads(requests), request_id]), owner, key, version))
                    return dict(duplicate=True, **self._answers(db, owner, key, version))
            latest = saved[0][0] if saved else 0
            if previous != latest:
                raise Denied("consultation_answer_conflict", 409)
            version = latest+1
            db.execute("INSERT INTO tournament_external_answers_v1 VALUES (?,?,?,?,?,?,?)",
                       (owner, key, version, int(self.wall()), fingerprint, _json([request_id]), _json(answer)))
            return dict(duplicate=False, **self._answers(db, owner, key, version))

    def revoke(self, owner, args):
        _keys(args, ("id",))
        key = args["id"]
        with _snapshot(self.registry) as db:
            self._find(db, owner, key)
        with closing(self._write()) as db, db:
            self._find(db, owner, key)
            db.execute("UPDATE tournament_consultations_v1 SET revoked=1 WHERE owner=? AND id=?", (owner, key))
        return {"revoked": True, "state": "consultation_revoked"}

    def practice(self, owner, args):
        _keys(args, ("id", "match"))
        with _snapshot(self.registry) as db:
            item = self._find(db, owner, args["id"])
            alias = args["match"]
            if not _atom(alias, MATCH_ID) or alias not in item["refs"]:
                raise Denied("consultation_match_not_found", 404)
            ref = item["refs"][alias]
            # A revoked consultation can still supply a link to its original
            # match, provided this exact record version remains current.
            events._selected(db, owner, [ref])
        return {"ref": ref}
