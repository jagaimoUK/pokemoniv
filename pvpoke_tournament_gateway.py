"""Admin-only transport for optional tournament analysis; disabled by default."""
from contextlib import contextmanager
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
from pvpoke_tournament_snapshots import TournamentSnapshots

PATH = "/app-api/tournament-analysis"
BODY_LIMIT = 24000
SETTINGS = "pokemoniv-tournament-ai-settings-v1"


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


def decode(raw):
    if type(raw) is not bytes or not 0<len(raw)<=BODY_LIMIT:
        raise Denied("invalid_input",413)
    try:
        args=json.loads(raw,object_pairs_hook=_record,parse_constant=_bad)
    except (ValueError,RecursionError):
        raise Denied("invalid_input",400) from None
    if type(args) is not dict:
        raise Denied("invalid_input",400)
    return args


def _exact(value, keys):
    if type(value) is not dict or set(value)!=set(keys):
        raise Denied("invalid_input",400)


def _parse_policy(env,prefs):
    # Emergency stop is local/durable, and policy is reloaded before each round.
    if env.get("PVP_TOURNAMENT_AI_ENABLED")!="1" or prefs.blocked():
        return Policy()
    try:
        x=json.loads(env["PVP_TOURNAMENT_AI_VERIFIED_POLICY"],object_pairs_hook=_record,parse_constant=_bad)
        _exact(x,("confirmed_until","prices","caps"))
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
        return Policy(True,x["confirmed_until"],rates,tuple(x["caps"]))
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
    def __init__(self,*,prefs,snapshots,service,catalog):
        self.prefs,self.snapshots,self.service,self.catalog=prefs,snapshots,service,catalog
        self.run_slot=Lock()

    def request(self,actor,args):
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
        if op!="run":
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
            refs=self.snapshots.capture(actor,args["report"],catalog_ids=catalog.keys(),approved_cases=cases)
            snap=self.snapshots.take(actor,refs["snapshot_id"],refs["input_digest"])
            return self.service.run(actor,{"schema":API_SCHEMA,"action":args["action"],
                 "consent":True,"request_id":args["request_id"],"input_digest":refs["input_digest"],
                 "model":model,"thinking":thinking},snap)
        finally:
            self.run_slot.release()


def live_gateway(backend,*,storage,environment=os.environ):
    """Explicitly approved server opt-in only. No default SDK install or calls."""
    from pvpoke_team_battle import API_PATH, CONTINUITY_OPERATION, SCOPE_HEADER
    from hashlib import sha256
    if (environment.get("PVP_TOURNAMENT_AI_ENABLED")!="1" or
            environment.get("PVP_TOURNAMENT_AI_PROVIDER_ENABLED")!="1" or
            not environment.get("PVP_TOURNAMENT_GEMINI_KEY")):
        raise Denied("disabled",503)
    if not isinstance(storage,Path) or not storage.is_absolute() or not storage.is_dir():
        raise Denied("budget_unavailable",503)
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
    service=AnalysisService(ledger=Ledger(storage/"tournament_ai_budget.sqlite3"),
        policy=lambda:_parse_policy(environment,prefs),
        vendor_factory=lambda:sdk_session(trusted_enable=True,api_key=environment.get("PVP_TOURNAMENT_GEMINI_KEY")),
        compare=compare)
    return Gateway(prefs=prefs,snapshots=TournamentSnapshots(),service=service,
                   catalog=lambda:backend._request("/api/catalog",timeout=8))
