"""Admin-only transport for optional tournament analysis; disabled by default."""
from contextlib import contextmanager
from hashlib import sha256
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from threading import Lock

from pvpoke_tournament_ai import API_SCHEMA, DEFAULT, MODEL_IDS, THINKING, AnalysisService, Policy, Rate, _owner
from pvpoke_tournament_budget import Denied, Ledger
from pvpoke_tournament_gemini_sdk import sdk_session
from pvpoke_tournament_vertex_sdk import metadata_vertex_session, valid_runtime_identity
from pvpoke_tournament_snapshots import TournamentSnapshots

PATH = "/app-api/tournament-analysis"
BODY_LIMIT = 24000
VIDEO_BODY_LIMIT = 288_000
SETTINGS = "pokemoniv-tournament-ai-settings-v1"
VERTEX_GRANT = "PVP_TOURNAMENT_AI_VERTEX_SMOKE"
VERTEX_REVIEW_GRANT = "PVP_TOURNAMENT_AI_VERTEX_REVIEW"
REVIEW_OP = "run-vertex-review"
PAID_CAP_MODE = "vertex-admin-review-paid-cap-v3"
MAX_APPROVED_PAID_CAP_MICROUSD = 1_600_000
DEVELOPER_GRANT = "PVP_TOURNAMENT_AI_FREE_SMOKE"
PROVIDER = "PVP_TOURNAMENT_AI_PROVIDER"
VERTEX_PROJECT = "PVP_TOURNAMENT_AI_VERTEX_PROJECT"
VERTEX_IDENTITY = "PVP_TOURNAMENT_AI_VERTEX_IDENTITY"


class Preferences:
    """Owner-scoped model choices, with a global deny-only latch."""

    def __init__(self, path):
        self.path=path

    @contextmanager
    def db(self):
        try:
            c=sqlite3.connect(self.path,timeout=1)
            try:
                with c:
                    c.execute("CREATE TABLE IF NOT EXISTS tournament_settings(owner TEXT PRIMARY KEY, model TEXT NOT NULL, thinking TEXT NOT NULL)")
                    c.execute("CREATE TABLE IF NOT EXISTS tournament_stop (id INTEGER PRIMARY KEY CHECK(id=1))")
                    c.execute("CREATE TABLE IF NOT EXISTS tournament_free_smoke(project TEXT, digest TEXT, PRIMARY KEY(project,digest))")
                    yield c
            finally:
                c.close()
        except (OSError,sqlite3.Error):
            raise Denied("budget_unavailable",503) from None

    def blocked(self):
        with self.db() as db:
            return db.execute("SELECT 1 FROM tournament_stop WHERE id=1").fetchone() is not None

    def stop(self,actor):
        _owner(actor)
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO tournament_stop(id) VALUES (1)")
        return {"status":"stopped","manual_available":True}

    def claim_smoke(self,project,digest):
        with self.db() as db:
            row=db.execute("INSERT OR IGNORE INTO tournament_free_smoke VALUES(?,?)",(project,digest))
            if row.rowcount != 1:
                raise Denied("synthetic_smoke_consumed",409)

    def read(self,actor):
        owner=_owner(actor)
        with self.db() as db:
            row=db.execute("SELECT model,thinking FROM tournament_settings WHERE owner=?",(owner,)).fetchone()
        return row or DEFAULT

    def save(self,actor,model,thinking,choices):
        owner=_owner(actor)
        if (type(model) is not str or model not in MODEL_IDS or type(thinking) is not str
                or thinking not in choices.get(model,())):
            raise Denied("model_or_thinking_not_allowed",422)
        with self.db() as db:
            db.execute("""INSERT INTO tournament_settings VALUES(?,?,?)
                          ON CONFLICT(owner) DO UPDATE SET model=excluded.model,thinking=excluded.thinking""",
                       (owner,model,thinking))
        return {"model":model,"thinking":thinking,"manual_available":True}


def _record(pairs):
    value={}
    for k,v in pairs:
        if k in value:
            raise ValueError("duplicate key")
        value[k]=v
    return value


def _bad(_):
    raise ValueError("non-finite")


def decode(raw, *, video=False):
    if type(raw) is not bytes or not 0<len(raw)<=(VIDEO_BODY_LIMIT if video else BODY_LIMIT):
        raise Denied("invalid_input",413)
    try:
        args=json.loads(raw,object_pairs_hook=_record,parse_constant=_bad)
    except (ValueError,RecursionError):
        raise Denied("invalid_input",400) from None
    if type(args) is not dict:
        raise Denied("invalid_input",400)
    # The formal wrapper uses the same bounded v2 body limit, never a general API enlargement.
    review = args.get("review") if args.get("operation") == "save-video-review" else None
    if args.get("operation") == "save-formal-video-review" and type(args.get("import")) is dict:
        review = args["import"].get("review")
    if len(raw) > BODY_LIMIT and not (type(review) is dict and review.get("schema") == "battle_video_review_v2"):
        raise Denied("invalid_input", 413)
    return args


def _exact(value, keys):
    if type(value) is not dict or set(value)!=set(keys):
        raise Denied("invalid_input",400)



def provider_mode(env):
    mode=env.get(PROVIDER,"developer")
    if mode == "vertex":
        if (env.get(DEVELOPER_GRANT) or env.get("PVP_TOURNAMENT_GEMINI_KEY")
                or (env.get(VERTEX_REVIEW_GRANT) and any(env.get(k) for k in
                    (VERTEX_GRANT, "PVP_TOURNAMENT_AI_SYNTHETIC_PAYLOAD")))):
            raise Denied("conflicting_provider_configuration",503)
    elif mode != "developer" or any(env.get(key) for key in (VERTEX_GRANT,VERTEX_REVIEW_GRANT,VERTEX_PROJECT,VERTEX_IDENTITY)):
        raise Denied("invalid_provider_configuration",503)
    return mode


def release_admission(env):
    """An operator attestation is not independently verified billing evidence."""
    mode=provider_mode(env)
    grant=VERTEX_GRANT if mode=="vertex" else DEVELOPER_GRANT
    grant_mode="vertex-synthetic-hydrogen-v1" if mode=="vertex" else "synthetic-hydrogen-v1"
    try:
        value=json.loads(env[grant],object_pairs_hook=_record,parse_constant=_bad)
        fields=("mode","project_id","confirmed_until","payload_sha256")
        _exact(value,fields+("service_account",) if mode=="vertex" else fields)
        if (value["mode"]!=grant_mode
                or (mode=="vertex" and (value["project_id"]!=env.get(VERTEX_PROJECT)
                    or value["service_account"]!=env.get(VERTEX_IDENTITY)
                    or not valid_runtime_identity(value["project_id"],value["service_account"])))
                or not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]",value["project_id"])
                or type(value["confirmed_until"]) is not int
                or not 0<value["confirmed_until"]-int(time.time())<=3600
                or not re.fullmatch(r"[a-f0-9]{64}",value["payload_sha256"])):
            raise ValueError()
        return value
    except (KeyError,TypeError,ValueError,Denied,RecursionError):
        raise Denied("vertex_smoke_not_configured" if mode=="vertex" else "free_smoke_not_configured",503) from None


def runtime_admission(env):
    """Separate, explicit grants; ordinary review can never reuse a smoke grant."""
    if provider_mode(env)!="vertex" or not env.get(VERTEX_REVIEW_GRANT):
        return False,release_admission(env)
    try:
        value=json.loads(env[VERTEX_REVIEW_GRANT],object_pairs_hook=_record,parse_constant=_bad)
        common=("mode","project_id","service_account")
        if value.get("mode")=="vertex-admin-review-allocated-v2":
            _exact(value,common+("existing_credit_allocation_microusd","existing_credit_expires_at",
                                "exclusive_eligible_credit_allocation_verified"))
            allocation=value["existing_credit_allocation_microusd"]
            expiry=value["existing_credit_expires_at"]
            # This operator attestation is not a live Cloud Billing balance.
            if (value["exclusive_eligible_credit_allocation_verified"] is not True
                    or type(allocation) is not int or not 0<allocation<=1_000_000_000
                    or type(expiry) is not int or expiry<=int(time.time())):
                raise ValueError()
        elif value.get("mode")==PAID_CAP_MODE:
            _exact(value,common+("operator_approved_total_microusd",))
            cap=value["operator_approved_total_microusd"]
            if type(cap) is not int or not 0<cap<=MAX_APPROVED_PAID_CAP_MICROUSD:
                raise ValueError()
        else:
            _exact(value,common+("confirmed_until",))
            if (value["mode"]!="vertex-admin-review-v1"
                    or type(value["confirmed_until"]) is not int
                    or not 0<value["confirmed_until"]-int(time.time())<=3600):
                raise ValueError()
        if (value["project_id"]!=env.get(VERTEX_PROJECT)
                or value["service_account"]!=env.get(VERTEX_IDENTITY)
                or not valid_runtime_identity(value["project_id"],value["service_account"])
                or not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]",value["project_id"])):
            raise ValueError()
        return True,value
    except (AttributeError,TypeError,ValueError,Denied,RecursionError):
        raise Denied("vertex_review_not_configured",503) from None


def release_payload(env,args):
    ordinary,release=runtime_admission(env)
    if ordinary:
        if args.get("operation") in ("run","run-synthetic"):
            raise Denied("separate_review_grant_required",403)
        return
    if args.get("operation")==REVIEW_OP:
        raise Denied("separate_review_grant_required",403)
    if args.get("operation")=="run":
        payload={k:args[k] for k in ("report","action","fixed_case") if k in args}
        raw=json.dumps(payload,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")
        if sha256(raw).hexdigest()!=release["payload_sha256"]:
            raise Denied("synthetic_smoke_only",403)


def release_sdk_available():
    try:
        return find_spec("google.genai") is not None
    except (ImportError,ValueError):
        return False


def synthetic_browser_payload(env,args):
    """Browser sends consent and request ID, never reports, roster, or history."""
    if runtime_admission(env)[0]:
        raise Denied("synthetic_smoke_not_available",403)
    _exact(args,("operation","request_id","consent"))
    if args["consent"] is not True or type(args["request_id"]) is not str or not re.fullmatch(r"[a-f0-9]{32}",args["request_id"]):
        raise Denied("invalid_input",400)
    try:
        raw=env["PVP_TOURNAMENT_AI_SYNTHETIC_PAYLOAD"].encode("utf8")
    except (KeyError,AttributeError):
        raise Denied("synthetic_fixture_unavailable",503) from None
    fixture=decode(raw)
    _exact(fixture,("report","action","fixed_case"))
    body={**fixture,"operation":"run","request_id":args["request_id"],"consent":True}
    release_payload(env,body)
    return body


def configured_provider(env):
    if (env.get("PVP_TOURNAMENT_AI_ENABLED")!="1" or
            env.get("PVP_TOURNAMENT_AI_PROVIDER_ENABLED")!="1"):
        raise Denied("disabled",503)
    mode=provider_mode(env)
    if mode=="developer" and not env.get("PVP_TOURNAMENT_GEMINI_KEY"):
        raise Denied("disabled",503)
    return mode


def synthetic_menu_available(env):
    try:
        configured_provider(env)
        if not release_sdk_available():
            return False
        synthetic_browser_payload(env,{"operation":"run-synthetic","request_id":"0"*32,"consent":True})
    except (Denied,ValueError,RecursionError):
        return False
    return True


def vertex_review_menu_available(env):
    try:
        return configured_provider(env)=="vertex" and runtime_admission(env)[0] and release_sdk_available()
    except (Denied,ValueError,RecursionError):
        return False


def _parse_policy(env,prefs):
    # Emergency stop is local/durable, and policy is reloaded before each round.
    if env.get("PVP_TOURNAMENT_AI_ENABLED")!="1" or prefs.blocked():
        return Policy()
    ordinary,grant=runtime_admission(env)
    try:
        x=json.loads(env["PVP_TOURNAMENT_AI_VERIFIED_POLICY"],object_pairs_hook=_record,parse_constant=_bad)
        paid=ordinary and grant.get("mode")==PAID_CAP_MODE
        _exact(x,("prices","caps") if paid else ("confirmed_until","prices","caps"))
        if type(x["prices"]) is not dict or type(x["caps"]) is not list:
            raise ValueError()
        rates={}
        for name,item in x["prices"].items():
            _exact(item,("input_microusd_per_million","output_microusd_per_million","input_token_upper_bound","output_tokens","thinking"))
            if (type(item["output_tokens"]) is not int or not 256<=item["output_tokens"]<=8192
                    or item["input_token_upper_bound"]<1_048_576 or type(item["thinking"]) is not list
                    or not all(t in THINKING for t in item["thinking"])):
                raise ValueError()
            rates[name]=Rate(**{**item,"thinking":tuple(item["thinking"])})
        hydrogen=rates.get("gemini-4-hydrogen")
        if hydrogen is None or "medium" not in hydrogen.thinking:
            raise ValueError()
        if ordinary and (hydrogen.input_microusd_per_million<1_500_000
                         or hydrogen.output_microusd_per_million<7_500_000):
            raise ValueError()
        from dataclasses import replace
        cap=(grant["operator_approved_total_microusd"] if paid else
             grant.get("existing_credit_allocation_microusd") if ordinary else None)
        if paid and (any(type(n) is not int or n>cap for n in x["caps"]) or hydrogen.reservation>cap):
            raise ValueError()
        return Policy(True,0 if paid else x["confirmed_until"],
                      {"gemini-4-hydrogen":replace(hydrogen,thinking=("medium",))},tuple(x["caps"]),
                      lifetime_cap=cap,no_time_limit=paid)
    except (KeyError,TypeError,ValueError,Denied,RecursionError):
        raise Denied("budget_unavailable",503) from None


def _candidate_catalog(catalog):
    if type(catalog) is not dict or catalog.get("ready") is not True or type(catalog.get("species")) is not dict:
        raise Denied("catalog_unavailable",503)
    return catalog["species"]


def _cases(request,catalog):
    if request is None:
        return {}
    # One explicit, bounded user-selected comparison. Native validates own &
    # opponent membership, rules, IVs, PL and actual cap before the calculation.
    _exact(request,("own_a","own_b","opponent"))
    for trio in request.values():
        if type(trio) is not list or len(trio)!=3:
            raise Denied("case_unavailable",422)
        for card in trio:
            _exact(card,("species","fast","charged1","charged2","atk","def","hp","level_override"))
            if any(type(card[k]) is not str for k in ("species","fast","charged1","charged2")):
                raise Denied("case_unavailable",422)
            entry=catalog.get(card["species"],{})
            if card["fast"] not in entry.get("fastMoves",()) or any(card[k] not in entry.get("chargedMoves",())
                    for k in ("charged1","charged2")) or card["charged1"]==card["charged2"]:
                raise Denied("case_unavailable",422)
            if any(type(card[v]) is not int or not 0<=card[v]<=15 for v in ("atk","def","hp")):
                raise Denied("case_unavailable",422)
            pl=card["level_override"]
            if pl is not None and (type(pl) not in (int,float) or not 1<=pl<=50 or pl*2%1):
                raise Denied("case_unavailable",422)
    return {"R001":{"quick_three":True,"ruleset_id":"cp1500-lv50-v1","policy":"native-standard-both-v1",
        "candidates":[{"id":"A","members":request["own_a"]},{"id":"B","members":request["own_b"]}],
        "cases":[{"id":"X","members":request["opponent"]}]}}


class Gateway:
    def __init__(self,*,prefs,snapshots,service,catalog,before_run=None,ordinary_review=False):
        self.prefs,self.snapshots,self.service,self.catalog=prefs,snapshots,service,catalog
        self.run_slot=Lock()
        self.before_run=before_run
        self.ordinary_review=ordinary_review

    def request(self,actor,args,*,verified_analysis=None):
        _owner(actor)
        op=args.get("operation")
        if op=="get-settings":
            _exact(args,("operation",))
            choices=self.service.choices(actor)
            model,thinking=self.prefs.read(actor)
            return {"schema":SETTINGS,"model":model,"thinking":thinking,"choices":choices,"manual_available":True}
        if op=="save-settings":
            _exact(args,("operation","model","thinking"))
            return self.prefs.save(actor,args["model"],args["thinking"],self.service.choices(actor))
        if op=="stop":
            _exact(args,("operation",))
            return self.prefs.stop(actor)
        if op=="cancel":
            _exact(args,("operation","request_id"))
            return self.service.cancel(actor,args["request_id"])
        from pvpoke_tournament_document_vertex import OPERATION, run_document_review
        if op==OPERATION:
            if not self.ordinary_review:
                raise Denied("separate_review_grant_required",403)
            self.service.choices(actor)
            model,thinking=self.prefs.read(actor)
            if not self.run_slot.acquire(blocking=False):
                raise Denied("concurrent_limit",429)
            try:
                if self.before_run is not None:
                    self.before_run(args)
                return run_document_review(self.service,actor,args,_candidate_catalog(self.catalog()),
                                           model=model,thinking=thinking)
            finally:
                self.run_slot.release()
        if op!=(REVIEW_OP if self.ordinary_review else "run"):
            raise Denied("invalid_input",400)
        _exact(args,("operation","report","request_id","action","consent","fixed_case"))
        if args["consent"] is not True or args["action"] not in ("commentary","hypotheses"):
            raise Denied("invalid_input",400)
        choices=self.service.choices(actor)
        model,thinking=self.prefs.read(actor)
        if thinking not in choices.get(model,()):
            raise Denied("model_or_thinking_not_allowed",422)
        if args["action"]=="commentary" and args["fixed_case"] is not None:
            raise Denied("invalid_input",400)
        if args["action"]=="hypotheses" and args["fixed_case"] is None:
            raise Denied("case_unavailable",422)
        if not self.run_slot.acquire(blocking=False):
            raise Denied("concurrent_limit",429)
        try:
            catalog=_candidate_catalog(self.catalog())
            cases=_cases(args["fixed_case"],catalog)
            refs=self.snapshots.capture(actor,args["report"],catalog_ids=catalog.keys(),approved_cases=cases,
                                        catalog=catalog,verified_analysis=verified_analysis)
            snap=self.snapshots.take(actor,refs["snapshot_id"],refs["input_digest"])
            if self.before_run is not None:
                self.before_run(args)
            answer=self.service.run(actor,{"schema":API_SCHEMA,"action":args["action"],
                 "consent":True,"request_id":args["request_id"],"input_digest":refs["input_digest"],
                 "model":model,"thinking":thinking},snap)
            from pvpoke_tournament_ai import REPORT_SCHEMA_EVENT
            if args["report"]["schema"]==REPORT_SCHEMA_EVENT:
                return {**answer,"model":model,"thinking":thinking}
            return answer
        finally:
            self.run_slot.release()


def live_gateway(backend,*,storage,environment=os.environ):
    """Explicitly approved server opt-in only. No default SDK install or calls."""
    from pvpoke_team_battle import API_PATH, CONTINUITY_OPERATION, SCOPE_HEADER
    from hashlib import sha256
    mode=configured_provider(environment)
    if not isinstance(storage,Path) or not storage.is_absolute() or not storage.is_dir():
        raise Denied("budget_unavailable",503)
    ordinary,pinned_grant=runtime_admission(environment)
    if not release_sdk_available():
        raise Denied("provider_sdk_unavailable",503)
    prefs=Preferences(storage/"tournament_ai_preferences.sqlite3")
    if not callable(getattr(backend,"_request",None)) or not callable(getattr(backend,"_token",None)):
        raise Denied("catalog_unavailable",503)
    def compare(payload):
        try:
            key=backend._token()
            # Existing private backend route has its own exact legality and CPU
            # scope checks; neither endpoint nor headers are model controlled.
            scope=sha256(("tournament-analysis-compute:"+key).encode()).hexdigest()
            return backend._request(API_PATH+CONTINUITY_OPERATION,payload,
                headers={"X-PvPoke-Token":key,SCOPE_HEADER:scope},timeout=16)
        except Exception:
            raise Denied("case_unavailable",422) from None
    def unchanged_grant():
        active_ordinary,active_grant=runtime_admission(environment)
        if (configured_provider(environment)!=mode or active_ordinary!=ordinary
                or active_grant!=pinned_grant):
            raise Denied("provider_configuration_changed",503)
        return active_grant

    def active_policy():
        unchanged_grant()
        return _parse_policy(environment,prefs)

    def session():
        grant=unchanged_grant()
        if mode=="vertex":
            return metadata_vertex_session(trusted_enable=True,project=grant["project_id"],
                                          service_account=grant["service_account"])
        return sdk_session(trusted_enable=True,api_key=environment.get("PVP_TOURNAMENT_GEMINI_KEY"))

    budget_path=storage/"tournament_ai_budget.sqlite3"
    service=AnalysisService(ledger=Ledger(budget_path, require_existing=
        ordinary and ("existing_credit_allocation_microusd" in pinned_grant
                      or pinned_grant.get("mode")==PAID_CAP_MODE)),
        policy=active_policy,
        vendor_factory=session,
        compare=compare)
    def admit_run(args):
        release_payload(environment,args)
        grant=unchanged_grant()
        if not ordinary:
            prefs.claim_smoke(grant["project_id"],grant["payload_sha256"])
    return Gateway(prefs=prefs,snapshots=TournamentSnapshots(),service=service,before_run=admit_run,ordinary_review=ordinary,
                   catalog=lambda:backend._request("/api/catalog",timeout=8))
