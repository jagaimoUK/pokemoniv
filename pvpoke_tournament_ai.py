"""Optional owner tournament analysis. No network, SDK import, or vendor credentials.

Caller must provide the existing server authentication result, one authoritative
input snapshot, an offline vendor factory for CI, and a trusted ledger/policy.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
import hmac
import json
import re
import time

from pvpoke_tournament_budget import Denied

REPORT_SCHEMA = "pokemoniv-tournament-analysis-v1"
REPORT_SCHEMA_REGISTERED = "pokemoniv-tournament-analysis-v2"
REPORT_SCHEMA_EVENT = "pokemoniv-tournament-event-analysis-v1"
REPORT_SCHEMAS = (REPORT_SCHEMA, REPORT_SCHEMA_REGISTERED, REPORT_SCHEMA_EVENT)
API_SCHEMA = "pokemoniv-tournament-ai-v1"
MODEL_IDS = ("gemini-4-hydrogen","gemini-4-neon")
THINKING = ("low","medium","high")
DEFAULT = ("gemini-4-hydrogen","medium")
ACTORS = object()
TOOL = "compare_registered_trio"
REASONS = ("lead_pressure","shield_draw","switch_timing")
KINDS = (*REASONS,"limited_evidence")
MAX_TOOL_CALLS = 3
ENGINE_SECONDS = 15
MAX_REPORT_BYTES = 16 * 1024
REDACT_TOKEN = re.compile(r"[0-9a-f]{64}\Z")
REQUEST_ID = re.compile(r"[0-9a-f]{32}\Z")
MATCH_ID = re.compile(r"M[0-9]{3}\Z")
CALC_ID = re.compile(r"C[0-9]{3}\Z")
CASE_ID = re.compile(r"R[0-9]{3}\Z")
SPECIES = re.compile(r"[a-z][a-z0-9_]{0,55}\Z")


def _json(value):
    return json.dumps(value, ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)


def digest(value):
    return sha256(_json(value).encode("ascii")).hexdigest()


def _body(value,limit=MAX_REPORT_BYTES):
    encoded=_json(value)
    if len(encoded)>limit:
        raise Denied("input_too_large",413)
    return encoded


def _atom(v,matcher):
    return isinstance(v,str) and bool(matcher.fullmatch(v))


@dataclass(frozen=True)
class Actor:
    owner: str
    _marker: object


def server_actor(*, private_root_key=False, verified_subject=None, authorized_admin_subject=None):
    """Server auth only; do not pass request body flags, APP_ACCESS or cookies."""
    if private_root_key is True:
        return Actor(digest(["tournament-ai-owner","private-root-key"]),ACTORS)
    if (type(verified_subject) is str and type(authorized_admin_subject) is str
            and verified_subject and authorized_admin_subject
            and hmac.compare_digest(verified_subject.encode(),authorized_admin_subject.encode())):
        return Actor(digest(["tournament-ai-owner","verified-owner",verified_subject]),ACTORS)
    return None


def _owner(actor):
    if not isinstance(actor,Actor) or actor._marker is not ACTORS or not _atom(actor.owner,REDACT_TOKEN):
        raise Denied("admin_required",403)
    return actor.owner


@dataclass(frozen=True)
class Rate:
    input_microusd_per_million: int
    output_microusd_per_million: int
    # Full provider-validated input-context bound, not a byte-to-token guess.
    input_token_upper_bound: int
    output_tokens: int
    thinking: tuple

    def validate(self):
        numbers=(self.input_microusd_per_million,self.output_microusd_per_million,
                 self.input_token_upper_bound,self.output_tokens)
        if any(type(n) is not int or not 0<n<=1_000_000_000 for n in numbers):
            raise Denied("budget_unavailable",503)
        if (self.input_token_upper_bound>2_000_000 or self.output_tokens>8192
                or type(self.thinking) is not tuple or not self.thinking
                or any(v not in THINKING for v in self.thinking)):
            raise Denied("budget_unavailable",503)
        return self

    def estimate(self, inputs, output):
        return (inputs*self.input_microusd_per_million+
                output*self.output_microusd_per_million+999_999)//1_000_000

    @property
    def reservation(self):
        return self.estimate(self.input_token_upper_bound,self.output_tokens)

    def budgeted_commentary(self, available):
        # Keep the complete configured input-context bound and verified rates.
        # If the preferred output will not fit, use the largest output budget
        # that still fits, but never start an intentionally tiny generation.
        minimum=min(self.output_tokens,1800)
        remainder=available*1_000_000-self.input_token_upper_bound*self.input_microusd_per_million
        output=min(self.output_tokens,remainder//self.output_microusd_per_million)
        return (self.estimate(self.input_token_upper_bound,output),output) if output>=minimum else None


@dataclass(frozen=True)
class Policy:
    enabled: bool = False
    confirmed_until: int = 0
    prices: dict | None = None
    # Verified owner/global UTC budgets, separate daily and monthly; default unknown.
    caps: tuple = ()
    global_slots: int = 1
    owner_slots: int = 1
    minute: tuple = (3,2)
    seconds: int = 45
    lifetime_cap: int | None = None
    no_time_limit: bool = False

    def validate(self,now):
        if self.enabled is not True:
            raise Denied("disabled",503)
        if (type(self.no_time_limit) is not bool or type(self.confirmed_until) is not int
                or (self.no_time_limit and (self.confirmed_until!=0 or self.lifetime_cap is None))
                or (not self.no_time_limit and self.confirmed_until<=now)
                or type(self.prices) is not dict or not self.prices
                or any(k not in MODEL_IDS or not isinstance(v,Rate) for k,v in self.prices.items())
                or type(self.caps) is not tuple or len(self.caps)!=4
                or any(type(n) is not int or not 0<n<=1_000_000_000 for n in self.caps)
                or self.caps[1]>self.caps[0] or self.caps[3]>self.caps[2]
                or self.caps[0]>self.caps[2] or self.caps[1]>self.caps[3]
                or (self.lifetime_cap is not None and
                    (type(self.lifetime_cap) is not int or not 0<self.lifetime_cap<=1_000_000_000))
                or type(self.global_slots) is not int or type(self.owner_slots) is not int
                or not 1<=self.owner_slots<=self.global_slots<=4
                or type(self.minute) is not tuple or len(self.minute)!=2
                or any(type(n) is not int or not 0<n<=30 for n in self.minute)
                or self.minute[1]>self.minute[0]
                or type(self.seconds) is not int or not 5<=self.seconds<=60):
            raise Denied("budget_unavailable",503)
        for rate in self.prices.values():
            rate.validate()
        return self

    def allowed(self,model,thinking,now):
        self.validate(now)
        rate=self.prices.get(model)
        if rate is None or thinking not in rate.thinking:
            raise Denied("model_or_thinking_not_allowed",422)
        return rate


@dataclass(frozen=True)
class Snapshot:
    """Created by trusted owner data service, never deserialized from HTTP input."""
    owner: str
    version: str
    report: dict
    # Each case payload contains only exact existing Native vectors; model sees IDs.
    legal_cases: dict
    current: object  # recheck authoritative input revision/owner before every action


def _request(body):
    fields={"schema","action","request_id","input_digest","consent"}
    optional={"model","thinking"}
    if (type(body) is not dict or not fields<=set(body)<=fields|optional
            or body["schema"]!=API_SCHEMA or body["action"] not in ("commentary","hypotheses")
            or body["consent"] is not True or not _atom(body["request_id"],REQUEST_ID)
            or not _atom(body["input_digest"],REDACT_TOKEN)):
        raise Denied("invalid_input",400)
    model=body.get("model",DEFAULT[0])
    thinking=body.get("thinking",DEFAULT[1])
    if model not in MODEL_IDS or thinking not in THINKING:
        raise Denied("model_or_thinking_not_allowed",422)
    return body["action"],body["request_id"],body["input_digest"],model,thinking


def _refs(value,valid,*,minimum=0):
    if type(value) is not list or not minimum<=len(value)<=8 or any(type(v) is not str or v not in valid for v in value):
        raise Denied("analysis_unverified",422)
    if len(set(value))!=len(value):
        raise Denied("analysis_unverified",422)
    return list(value)


def _analysis(value,matches,calculations):
    if type(value) is not dict or set(value)!={"observations","calculation_facts","hypotheses"}:
        raise Denied("analysis_unverified",422)
    observations=_refs(value["observations"],matches)
    facts=_refs(value["calculation_facts"],calculations)
    hypotheses=value["hypotheses"]
    if type(hypotheses) is not list or len(hypotheses)>6:
        raise Denied("analysis_unverified",422)
    validated=[]
    for item in hypotheses:
        if (type(item) is not dict or set(item)!={"kind","evidence","counterexamples","confidence"}
                or item["kind"] not in KINDS or item["confidence"] not in ("unconfirmed","limited")):
            raise Denied("analysis_unverified",422)
        evidence=_refs(item["evidence"],matches|calculations,minimum=int(item["kind"]!="limited_evidence"))
        counterexamples=_refs(item["counterexamples"],matches|calculations)
        if set(evidence)&set(counterexamples):
            raise Denied("analysis_unverified",422)
        validated.append(dict(kind=item["kind"],confidence=item["confidence"],evidence=evidence,counterexamples=counterexamples))
    return dict(observations=observations,calculation_facts=facts,hypotheses=validated)


def _usage(item,rate):
    if (type(item) is not dict or set(item)!={"input_tokens","visible_output_tokens","thinking_tokens"}
            or any(type(n) is not int or not 0<=n<=2_000_000 for n in item.values())
            or item["input_tokens"]==0):
        return None
    output=item["visible_output_tokens"]+item["thinking_tokens"]
    return rate.estimate(item["input_tokens"],output), (item["input_tokens"]<=rate.input_token_upper_bound and output<=rate.output_tokens)


def _known_snapshot(snapshot,owner,expected):
    if not isinstance(snapshot,Snapshot) or snapshot.owner!=owner:
        raise Denied("not_found",404)
    if not callable(snapshot.current) or not _atom(snapshot.version,REDACT_TOKEN):
        raise Denied("stale_input",409)
    value=snapshot.report
    if type(value) is not dict or value.get("schema") not in REPORT_SCHEMAS:
        raise Denied("invalid_input",400)
    try:
        encoded=_body(value)
    except Denied:
        raise
    except (UnicodeError,ValueError,TypeError,RecursionError):
        raise Denied("invalid_input",400) from None
    if not hmac.compare_digest(sha256(encoded.encode("ascii")).hexdigest(),expected):
        raise Denied("stale_input",409)
    if type(snapshot.legal_cases) is not dict or len(snapshot.legal_cases)>8 or any(not _atom(k,CASE_ID) for k in snapshot.legal_cases):
        raise Denied("invalid_input",400)
    report=json.loads(encoded)
    if not _report_safe(report):
        raise Denied("invalid_input",400)
    observations=report.get("observations")
    calculations=report.get("analysis")
    if type(observations) is not dict or type(calculations) is not dict or type(observations.get("matches")) is not list:
        raise Denied("invalid_input",400)
    matches=set()
    for row in observations["matches"]:
        if type(row) is not dict or not _atom(row.get("id"),MATCH_ID) or row["id"] in matches:
            raise Denied("invalid_input",400)
        matches.add(row["id"])
    facts=set()
    for key,row in calculations.items():
        if key not in ("static","dynamic"):
            raise Denied("invalid_input",400)
        if row is None:
            continue
        if type(row) is not dict or not _atom(row.get("id"),CALC_ID) or row["id"] in facts:
            raise Denied("invalid_input",400)
        if row.get("status")!="uncomputed":
            facts.add(row["id"])
    return report,matches,facts


def _dict_keys(v,*keys):
    return type(v) is dict and set(v)==set(keys)


def _num(v,lower,upper):
    return type(v) is int and lower<=v<=upper


def _nullable(v,func):
    return v is None or func(v)


def _list(v,n,func):
    return type(v) is list and len(v)<=n and all(func(x) for x in v)


def _species(v):
    return _atom(v,SPECIES)


def _trio(v):
    return _list(v,3,_species) and len(v)==3 and len(set(v))==3


def _own_rating(v,opponent=False):
    fields=("selection","relative_floor","lead_rating_2_2") if opponent else ("selection","relative_floor")
    return (_dict_keys(v,*fields) and _trio(v["selection"])
            and _nullable(v["relative_floor"],lambda x:type(x) in (int,float) and -1<=x<=1)
            and (not opponent or _nullable(v["lead_rating_2_2"],lambda x:_num(x,0,1000))))


def _report_safe(report):
    """Typed allowlist for vendor privacy, not proof of browser provenance."""
    if type(report) is not dict or report.get("schema") not in REPORT_SCHEMAS:
        return False
    if report["schema"]==REPORT_SCHEMA_EVENT:
        from pvpoke_tournament_event_analysis import valid_report
        return valid_report(report)
    registered=report["schema"]==REPORT_SCHEMA_REGISTERED
    extra=("opponent_moves",) if registered else ()
    if not _dict_keys(report,"schema","scope","rosters","observations","analysis",*extra):
        return False
    scope,rosters,o,a=(report[key] for key in ("scope","rosters","observations","analysis"))
    if not _dict_keys(scope,"rules","meta","source") or scope["source"]!="manual_pre_tournament_review":
        return False
    rules,meta=scope["rules"],scope["meta"]
    if (not _dict_keys(rules,"kind","max_megas_in_three","max_megas_in_six")
            or rules["kind"] not in (None,"cp1500-lv50","great_mega","mega_edition","custom_party_rule")
            or not _nullable(rules["max_megas_in_three"],lambda n:_num(n,0,3))
            or not _nullable(rules["max_megas_in_six"],lambda n:_num(n,0,6))
            or not _dict_keys(meta,"kind","public_preset")
            or meta["kind"] not in ("public_preset","configured","unknown")
            or meta["public_preset"] not in (None,"pvpoke:great","pvpoke:fantasy","pvpoke:ultra","pvpoke:master")
            or (meta["kind"]=="public_preset")!=(meta["public_preset"] is not None)):
        return False
    if (not _dict_keys(rosters,"own","opponent") or any(not _list(v,6,lambda x:_nullable(x,_species))
                                                       or len(v)!=6 for v in rosters.values())
            or not _dict_keys(o,"matches","sample","frequencies","co_picks","bo3_changes")
            or not _dict_keys(a,"static","dynamic")):
        return False
    if registered:
        move_id=re.compile(r"[A-Z0-9_]{1,100}\Z")
        def move_row(entry):
            return _dict_keys(entry,"fast","charged1","charged2") and all(
                _nullable(value,lambda x:_atom(x,move_id)) for value in entry.values()) and (
                entry["charged1"] is None or entry["charged1"]!=entry["charged2"])
        moves=report["opponent_moves"]
        if (not _list(moves,6,move_row) or len(moves)!=6 or
                any(sid is None and any(row.values()) for sid,row in zip(rosters["opponent"],moves))):
            return False
    count=lambda n:_num(n,0,64)
    series=re.compile(r"S[0-9]{2}\Z")
    def match(m):
        return (_dict_keys(m,"id","series","game","lead","bench",*(("outcome",) if registered else ()))
                and (not registered or m["outcome"] in (None,"win","loss","draw")) and _atom(m["id"],MATCH_ID)
                and _nullable(m["series"],lambda x:_atom(x,series))
                and _nullable(m["game"],lambda x:_num(x,1,3)) and _nullable(m["lead"],_species)
                and _list(m["bench"],2,lambda x:_nullable(x,_species)) and len(m["bench"])==2)
    def freq(f):
        return (_dict_keys(f,"species","lead","selected","seen_in_partial") and _species(f["species"])
                and count(f["seen_in_partial"]) and all(_dict_keys(f[k],"observed","known") and
                    all(count(n) for n in f[k].values()) and f[k]["observed"]<=f[k]["known"] for k in ("lead","selected")))
    def co(p):
        return (_dict_keys(p,"species","observed","known","seen_in_partial") and _list(p["species"],2,_species)
                and len(p["species"])==2 and all(count(p[k]) for k in ("observed","known","seen_in_partial"))
                and p["observed"]<=p["known"])
    def bo(c):
        return (_dict_keys(c,"previous","current","lead_changed","trio_changed")
                and all(_atom(c[k],MATCH_ID) for k in ("previous","current"))
                and all(_nullable(c[k],lambda x:type(x) is bool) for k in ("lead_changed","trio_changed")))
    if (not _list(o["matches"],64,match) or not _list(o["frequencies"],198,freq)
            or not _list(o["co_picks"],192,co) or not _list(o["bo3_changes"],64,bo)
            or not _dict_keys(o["sample"],"matches","lead_known","trio_known","lead_unknown","trio_unknown")
            or not all(count(n) for n in o["sample"].values())):
        return False
    for i,m in enumerate(o["matches"],1):
        if m["id"]!=f"M{i:03d}":
            return False
    match_ids={m["id"] for m in o["matches"]}
    sample=o["sample"]
    if (sample["matches"]!=len(o["matches"])
            or sample["lead_known"]+sample["lead_unknown"]!=sample["matches"]
            or sample["trio_known"]+sample["trio_unknown"]!=sample["matches"]
            or any(c["previous"] not in match_ids or c["current"] not in match_ids for c in o["bo3_changes"])):
        return False
    s,d=a["static"],a["dynamic"]
    if s is not None and (not _dict_keys(s,"id","method","backline_order_scored","selected","alternatives","opponent_patterns")
            or s["id"]!="C001" or s["method"]!="static_relative_not_probability"
            or s["backline_order_scored"] is not False or not _own_rating(s["selected"])
            or not _list(s["alternatives"],5,_own_rating)
            or not _list(s["opponent_patterns"],120,lambda x:_own_rating(x,True))):
        return False
    if d is None:
        return True
    if type(d) is not dict or d.get("id")!="C002" or d.get("method")!="one_opponent_charge_same_prefix":
        return False
    if d.get("status")=="uncomputed":
        return (_dict_keys(d,"id","method","status","reason") and d["reason"] in
                (None,"no_legal_alternate","native_timeout","time_budget","decision_budget","unsupported_rules"))
    if (not _dict_keys(d,"id","method","status","turn","same_prefix_decisions","opponent",
                       "own","own_hp_before","original","variant") or d["status"]!="verified_comparison"
            or not _species(d["opponent"]) or not _species(d["own"])
            or not all(_num(d[k],0,10000) for k in ("turn","same_prefix_decisions","own_hp_before"))):
        return False
    move=re.compile(r"[A-Z0-9_]{1,100}\Z")
    return all(_dict_keys(d[k],"move","own_hp_after","outcome") and _atom(d[k]["move"],move)
               and _num(d[k]["own_hp_after"],0,d["own_hp_before"])
               and d[k]["outcome"] in ("self_ko_win","opponent_ko_win","simultaneous_ko") for k in ("original","variant"))


def _native_input(payload,report):
    """Check exact compiled case scope before existing Native legality validation."""
    from pvpoke_party_continuity import POLICIES, validate
    from pvpoke_team_battle import BattleRequestError,RULESET
    rules=report["scope"]["rules"]
    if (rules!={"kind":"cp1500-lv50","max_megas_in_three":0,"max_megas_in_six":0}
            or type(payload) is not dict or payload.get("ruleset_id")!=RULESET
            or payload.get("policy")!=POLICIES[0]
            or set(payload)!={"quick_three","ruleset_id","policy","candidates","cases"}):
        raise Denied("case_unavailable",422)
    try:
        own,foe=validate(payload)
    except (BattleRequestError,TypeError,KeyError):
        raise Denied("case_unavailable",422) from None
    if [r["id"] for r in own]!=["A","B"] or [r["id"] for r in foe]!=["X"]:
        raise Denied("case_unavailable",422)
    for rows,side in ((own,"own"),(foe,"opponent")):
        known={v for v in report["rosters"][side] if v is not None}
        registered_moves = dict(zip(report["rosters"]["opponent"],report["opponent_moves"])) if side=="opponent" and report["schema"]==REPORT_SCHEMA_REGISTERED else {}
        for row in rows:
            roster=row["members"]
            if any(set(card)!={"species","fast","charged1","charged2","atk","def","hp","level_override"}
                    or type(card["species"]) is not str or card["species"] not in known
                    or not all(_num(card[key],0,15) for key in ("atk","def","hp"))
                    or (card["level_override"] is not None and type(card["level_override"]) not in (int,float)) for card in roster):
                raise Denied("case_unavailable",422)
            if any(move is not None and card[slot]!=move for card in roster
                   for slot,move in registered_moves.get(card["species"],{}).items()):
                raise Denied("case_unavailable",422)
            if len({card["species"] for card in roster})!=3:
                raise Denied("case_unavailable",422)
    return payload


def native_runner(*, game_master,catalog,cpms,engine,reserve_compute,release_compute):
    """Reuse the existing worker lock; do not compete with ordinary calculations."""
    from pvpoke_party_continuity import request
    from pvpoke_team_battle import BattleRequestError
    def compare(payload):
        token=reserve_compute("team_battle")
        if token is None:
            raise Denied("compute_busy",409)
        try:
            return request(payload,game_master=game_master,catalog=catalog,cpms=cpms,engine=engine)
        except BattleRequestError:
            raise Denied("case_unavailable",422) from None
        finally:
            release_compute(token)
    return compare


def _native_output(result,calc_id):
    allowed=("self_ko_win","opponent_ko_win","simultaneous_ko")
    reasons=("timeout","time_budget","decision_budget","native_unavailable")
    if (type(result) is not dict or result.get("comparison")!="fixed_native_scenarios_not_probability"
            or not isinstance(result.get("rows"),list) or len(result["rows"])!=2):
        raise Denied("case_unavailable",422)
    safe=[]
    for row,expected in zip(result["rows"],("A","B")):
        if type(row) is not dict or row.get("candidate_id")!=expected or row.get("case_id")!="X":
            raise Denied("case_unavailable",422)
        if row.get("status")=="completed" and row.get("outcome") in allowed:
            safe.append(dict(candidate_id=expected,status="completed",outcome=row["outcome"]))
        elif row.get("status")=="uncomputed":
            reason=row.get("reason")
            safe.append(dict(candidate_id=expected,status="uncomputed",reason=reason if reason in reasons else "unavailable"))
        else:
            raise Denied("case_unavailable",422)
    return dict(id=calc_id,method="fixed_native_scenarios_not_probability",rows=safe)


class AnalysisService:
    def __init__(self,*,ledger=None,policy=lambda:Policy(),vendor_factory=None,compare=None,
                 wall=time.time,monotonic=time.monotonic):
        self.ledger,self.policy,self.vendor_factory,self.compare=ledger,policy,vendor_factory,compare
        self.wall,self.monotonic=wall,monotonic

    def choices(self,actor):
        _owner(actor)
        policy=self.policy().validate(int(self.wall()))
        if self.ledger is None or not callable(self.vendor_factory):
            raise Denied("disabled",503)
        return {model:list(rate.thinking) for model,rate in policy.prices.items()}

    def cancel(self,actor,request_id):
        owner=_owner(actor)
        if not _atom(request_id,REQUEST_ID):
            raise Denied("invalid_input",400)
        if self.ledger is None:
            raise Denied("disabled",503)
        return {"cancel_requested":self.ledger.cancel(owner,request_id),"manual_available":True}

    def run(self,actor,body,snapshot):
        owner=_owner(actor)
        action,request_id,expected,model,thinking=_request(body)
        now=int(self.wall())
        policy=self.policy()
        rate=policy.allowed(model,thinking,now)
        if self.ledger is None or not callable(self.vendor_factory):
            raise Denied("disabled",503)
        report,matches,facts=_known_snapshot(snapshot,owner,expected)
        try:
            legal=json.loads(_body(snapshot.legal_cases,16*1024))
        except Denied:
            raise
        except (ValueError,TypeError,RecursionError):
            raise Denied("invalid_input",400) from None
        deadline=self.monotonic()+policy.seconds
        def active(*,engine=False):
            updated=self.policy()
            next_rate=updated.allowed(model,thinking,int(self.wall()))
            if updated!=policy or next_rate!=rate:
                raise Denied("policy_changed",503)
            try:
                current=snapshot.current() == snapshot.version
            except Exception:
                current=False
            if not current:
                raise Denied("stale_input",409)
            if self.monotonic()>=deadline-(ENGINE_SECONDS if engine else 0):
                raise Denied("time_budget",408)

        active()
        fingerprint=digest([action,model,thinking,expected,snapshot.version,legal])
        adaptive=(policy.no_time_limit and model=="gemini-4-hydrogen" and
                  action=="commentary" and not legal)
        kwargs=dict(owner_slots=policy.owner_slots,global_slots=policy.global_slots,minute=policy.minute)
        if adaptive:
            kwargs.update(first_call=(policy.caps,policy.lifetime_cap,rate.budgeted_commentary),
                          retry_fingerprint=digest(["retry-unsent-once",fingerprint]))
        try:
            booked_at=int(self.wall()) if adaptive else now
            booked_output=self.ledger.start(owner,request_id,fingerprint,booked_at,**kwargs)
        except Denied as err:
            if not adaptive or err.reason!="budget_limit":
                raise
            return dict(status="partial",reason="budget_limit",calculations=[],analysis=None,manual_available=True)
        run_rate=replace(rate,output_tokens=booked_output) if adaptive else rate
        calc=[]
        history=[]
        run_vendor=None
        vendor_started=False
        used=set()
        used_payloads=set()
        def partial(reason):
            return dict(status="partial",reason=reason,calculations=calc,analysis=None,manual_available=True)
        try:
            for i in range(MAX_TOOL_CALLS+1 if action=="hypotheses" else 1):
                active()
                # Cost and cancellation are checked inside the same transaction
                # before each attempted call, including every tool follow-up.
                if not (adaptive and i==0):
                    self.ledger.reserve(owner,request_id,i,int(self.wall()),run_rate.reservation,policy.caps,
                                        lifetime_cap=policy.lifetime_cap)
                self.ledger.ensure_active(owner,request_id)
                allow=(action=="hypotheses" and i<MAX_TOOL_CALLS and callable(self.compare) and bool(set(legal)-used))
                try:
                    if run_vendor is None:
                        run_vendor=self.vendor_factory()
                    remaining=deadline-self.monotonic()
                    if not callable(run_vendor) or remaining<=0:
                        return partial("vendor_unavailable")
                    request=dict(model=model,thinking=thinking,output_tokens=run_rate.output_tokens,
                        timeout_seconds=remaining,report=json.loads(_json(report)),
                        history=tuple(json.loads(_json(history))),allow_functions=allow,
                        case_ids=tuple(sorted(set(legal)-used)) if allow else ())
                    vendor_started=True
                    reply=run_vendor(**request)
                except Exception:
                    # An SDK timeout/transport ambiguity may already have cost
                    # money. Preserve reservation; never automatically retry.
                    return partial("vendor_unavailable")
                charge=_usage(reply.get("usage") if type(reply) is dict else None,run_rate)
                if charge is None:
                    return partial("usage_unavailable")
                actual,in_bounds=charge
                within_reservation=self.ledger.settle(owner,request_id,i,actual,in_policy=in_bounds)
                if not within_reservation:
                    return partial("usage_limit")
                active()
                self.ledger.ensure_active(owner,request_id)
                if not _dict_keys(reply,"usage","calls","analysis") or type(reply["calls"]) is not list:
                    return partial("analysis_unverified")
                if reply["calls"]:
                    if not allow or len(reply["calls"])!=1 or reply["analysis"] is not None:
                        return partial("tool_limit" if not allow else "tool_unverified")
                    call=reply["calls"][0]
                    if (not _dict_keys(call,"name","case_id","reason") or call["name"]!=TOOL
                            or not _atom(call["case_id"],CASE_ID) or call["reason"] not in REASONS
                            or call["case_id"] not in legal):
                        return partial("tool_unverified")
                    cid=call["case_id"]
                    if cid in used:
                        return partial("tool_duplicate")
                    # Fail before spending compute; never translate model IDs
                    # into arbitrary files, requests, or unregistered rosters.
                    verified=_native_input(legal[cid],report)
                    condition=digest(verified)
                    if condition in used_payloads:
                        return partial("tool_duplicate")
                    active(engine=True)
                    self.ledger.ensure_active(owner,request_id)
                    used.add(cid)
                    used_payloads.add(condition)
                    try:
                        evidence=_native_output(self.compare(verified),f"C{3+len(calc):03d}")
                    except Denied as error:
                        if error.reason!="case_unavailable":
                            raise
                        evidence=dict(id=f"C{3+len(calc):03d}",method="fixed_native_scenarios_not_probability",
                            rows=[dict(candidate_id=side,status="uncomputed",reason="unavailable") for side in ("A","B")])
                    active()
                    self.ledger.ensure_active(owner,request_id)
                    event=dict(case_id=cid,reason=call["reason"],result=evidence)
                    calc.append(event)
                    if any(row["status"]=="completed" for row in evidence["rows"]):
                        facts.add(evidence["id"])
                    history.append(event)
                    continue
                try:
                    analysis=_analysis(reply["analysis"],matches,facts)
                except Denied:
                    return partial("analysis_unverified")
                return dict(status="complete",reason=None,calculations=calc,analysis=analysis,manual_available=True,
                            **({"budgeted_output":True} if run_rate.output_tokens<rate.output_tokens else {}))
            return partial("tool_limit")
        except Denied as err:
            if err.reason in ("stale_input","cancelled"):
                # Do not return prior results after changed/revoked input or cancellation.
                return dict(status="partial",reason=err.reason,calculations=[],analysis=None,manual_available=True)
            return partial(err.reason)
        finally:
            try:
                if adaptive and not vendor_started:
                    # We did not invoke the provider, so preserve the audit row
                    # but release this exact hold. Once the call is attempted,
                    # even an exception or missing reply retains its reservation.
                    try:
                        self.ledger.settle(owner,request_id,0,0)
                    except Denied:
                        # Remain closed to new spending if the ledger cannot be
                        # verified. An unsettled row is never ignored.
                        pass
            finally:
                self.ledger.close(owner,request_id)
