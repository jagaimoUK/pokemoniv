"""One ephemeral opponent-choice contrast using the existing Native route."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from pvpoke_child_env import child_environment
from pvpoke_data_snapshot import FILES
from pvpoke_calculation_version import calculation_version
import pvpoke_team_battle as battle
import pvpoke_tactical_history as history


TACTICS = "opponent-tactics-once-v1"
KINDS = ("save_shield", "charge", "catch", "farm")
MODE = "second-opponent-charge-once-v1"
ROOT = Path(__file__).resolve().parent
WORKER = ROOT / "pvpoke_opponent_paired_analysis.cjs"
EXPECTED_ENGINE = "232ec3678a7a56ef8115dfaf589b2caca4c98942"
REQUEST = {"quick_three", "ruleset_id", "mode", "contrast"}
MODELS = {"selected": "selected", "built_in": "fixed-A/Y"}
OUTCOMES = {"self_ko_win", "opponent_ko_win", "simultaneous_ko"}
UNKNOWN = {"version_mismatch", "time_budget", "native_unavailable", "native_timeout", "incomplete_match",
           "decision_budget", "no_legal_alternate", "illegal_action", "invalid_public_view",
           "event_history_gap", "divergent_prefix", "divergent_choice", "no_resolved_public_move",
           "not_comparable", "no_confirmed_move_difference", "terminal_unverified", "invalid_prepared_roster"}


def _canonical(value):
    # Sort maps recursively, never arrays (slots and moves are ordered).
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def tactics_revision(version):
    """Bind static preview and selected Native result to the same installed build."""
    if not version:
        return None
    files = (WORKER, ROOT / "pvpoke_b05_step_worker.js", ROOT / "pvpoke_party_continuity.js", ROOT / "pvpoke_switch_catch_observer.js",
             ROOT / "pvpoke_team_battle.py", Path(__file__), ROOT / "pvpoke_party_selection_practice.py",
             ROOT / "pvpoke_party_core.py")
    try:
        return sha256(_canonical(["opponent-tactics-v2", version, EXPECTED_ENGINE,
                                  [sha256(p.read_bytes()).hexdigest() for p in files]])).hexdigest()
    except OSError:
        return None


def is_contrast(payload):
    return "contrast" in payload


def validate(payload):
    variant = payload.get("contrast")
    if (not isinstance(variant, str) or variant not in MODELS or payload.get("mode") not in (MODE, TACTICS)
            or payload.get("quick_three") is not True
            or set(payload) != (REQUEST | {"own_members", "opponent_members"} if variant == "selected" else REQUEST)):
        raise battle.BattleRequestError(400, "Invalid opponent move contrast")
    if payload["ruleset_id"] != battle.RULESET:
        raise battle.BattleRequestError(422, "Only standard Great League is supported")
    if variant == "selected" and any(type(payload[k]) is not list or len(payload[k]) != 3
                                     or any(type(x) is not dict for x in payload[k])
                                     for k in ("own_members","opponent_members")):
        raise battle.BattleRequestError(400, "Expected exactly one trio per side")
    return variant


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _id(value, match):
    return isinstance(value,str) and re.fullmatch(match,value) is not None


def _resources(raw):
    if (type(raw) is not dict or set(raw) != {"turn","elapsed_ms","species","hp","energy","shields","switch_clock_ms"}
            or not _id(raw["species"],"[a-z0-9_]{1,80}")
            or not all(_integer(raw[k],0,max_) for k,max_ in (
                ("turn",501),("elapsed_ms",240000),("hp",2000),("energy",100),("shields",2),("switch_clock_ms",45000)))):
        raise ValueError("Unexpected contrast resources")
    return raw


def _checked(out, variant, settings):
    if (out.get("mode") != settings["mode"] or out.get("sample") != MODELS[variant]
            or out.get("source") != ("selected_rehearsal" if variant == "selected" else "fixed_synthetic_example")):
        raise ValueError("Unexpected contrast identity")
    if out.get("status") == "uncomputed" and out.get("reason") in UNKNOWN:
        return {**settings,"status":"uncomputed","reason":out["reason"]}
    if settings["mode"] == TACTICS:
        rows = out.get("rows")
        if out.get("status") != "comparison_set" or type(rows) is not list or len(rows) != len(KINDS):
            raise ValueError("Missing comparisons")
        checked = []
        standard = set()
        for kind, item in zip(KINDS, rows):
            if item["kind"] != kind:
                raise ValueError("Unexpected decision")
            if item["status"] == "uncomputed" and item["reason"] in UNKNOWN:
                checked.append(dict(kind=kind, status="uncomputed", reason=item["reason"]))
                continue
            if (item["status"] != "verified_comparison" or not _integer(item["turn"], 1, 501)
                    or not _integer(item["decisions_before"], 0, 199)
                    or not all(item[k] in OUTCOMES for k in ("original", "variant"))):
                raise ValueError("Unverified comparison")
            standard.add(item["original"])
            row = {k: item[k] for k in ("kind","status","turn","decisions_before","original","variant")}
            for k in (("actor","target","entry") if kind == "catch" else ("actor","target")):
                if not _id(item[k], "[a-z0-9_]{1,80}"):
                    raise ValueError("Unexpected public species")
                row[k] = item[k]
            if kind == "charge":
                if (type(item["cheaper"]) is not bool or item["normal_move"] == item["other_move"]
                        or not all(_id(item[k], "[A-Z0-9_]{1,80}") for k in ("normal_move","other_move"))):
                    raise ValueError("Unconfirmed charge")
                row.update({k:item[k] for k in ("normal_move","other_move","cheaper")})
            checked.append(row)
        if len(standard) > 1:
            raise ValueError("Inconsistent control")
        return {**settings, "status":"comparison_set", "rows":checked}
    if out.get("status") != "verified_comparison":
        raise ValueError("Unexpected contrast status")
    fork = out["fork"]
    if (type(fork) is not dict or set(fork) != {"turn","elapsed_ms","decisions_before","active_opponent","before"}
            or not _id(fork["active_opponent"],"[a-z0-9_]{1,80}")
            or not _integer(fork["decisions_before"],0,144)):
        raise ValueError("Unexpected contrast fork")
    before = _resources(fork["before"])
    if (before["turn"],before["elapsed_ms"],before["shields"]) != (fork["turn"],fork["elapsed_ms"],0):
        raise ValueError("Unexpected contrast fork")
    checked = {}
    for key in ("original","variant"):
        item = out[key]
        post = _resources(item["post"])
        move, terminal = item["resolved_move"], item["terminal_ko"]
        if (not _id(move,"[A-Z0-9_]{1,80}") or terminal not in OUTCOMES
                or post["turn"] != before["turn"]+1 or post["elapsed_ms"] <= before["elapsed_ms"]
                or post["species"] != before["species"] or post["hp"] > before["hp"]):
            raise ValueError("Unexpected paired result")
        checked[key] = {"resolved_move":move,"own_after":post,"outcome":terminal}
    a,b = checked["original"],checked["variant"]
    if (a["resolved_move"] == b["resolved_move"]
            or a["own_after"]["elapsed_ms"] != b["own_after"]["elapsed_ms"]):
        raise ValueError("Unexpected paired outcome")
    # Explicit output allowlist: no arbitrary engine JSON, opponent roster,
    # hidden opponent resources, private seed, or anything ranking predictions.
    return {**settings,"status":"verified_comparison","fork":fork,**checked}


def _identity(build, data_hash, revision, prepared, payload):
    key = sha256(_canonical([TACTICS, payload["contrast"], battle.RULESET, data_hash,
                             revision, build, prepared])).hexdigest()
    return key, sha256(_canonical([build, key, payload])).hexdigest()


def request(payload, *, game_master, catalog, cpms, engine):
    variant = validate(payload)
    mode = payload["mode"]
    comparison = "same_prefix_opponent_tactics" if mode == TACTICS else "same_prefix_one_opponent_move"
    settings = {"comparison":comparison,"contrast":variant,"mode":mode,
                "ruleset_id":battle.RULESET}
    def unavailable(reason):
        return {**settings,"status":"uncomputed","reason":reason}

    # Use the existing exact approved data and require it to be the same
    # parsed game_master provided by the live existing normalization path.
    path = engine.DATA / "gamemaster.json"
    try:
        with path.open("rb") as src:
            raw = src.read(5*1024*1024+1)
        data_hash = sha256(raw).hexdigest()
        revision = history.engine_revision()
        if (len(raw)>5*1024*1024 or data_hash!=FILES["gamemaster.json"][1]
                or revision!=EXPECTED_ENGINE or json.loads(raw)!=game_master):
            return unavailable("version_mismatch")
    except (OSError, ValueError):
        return unavailable("version_mismatch")
    prepared = None
    if variant == "selected":
        species = {row["speciesId"]:row for row in game_master["pokemon"]}
        game_data = dict(catalog=catalog,species=species,cpms=cpms,engine=engine)
        prepared = {side:battle.prepare_free_roster(payload[key],size=3,label=label,**game_data)
                    for side,key,label in (("own","own_members","選んだ自分の3体"),
                                           ("opponent","opponent_members","比較する相手の3体"))}
    def packed(value):
        return json.dumps(value,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode("ascii")
    if mode == TACTICS:
        build = tactics_revision(calculation_version(engine.DATA))
        if not build:
            return unavailable("version_mismatch")
        condition_key, settings["binding"] = _identity(build, data_hash, revision, prepared, payload)
    else:
        worker_hash = sha256(WORKER.read_bytes()).hexdigest()
        condition_key = sha256(packed([mode,variant,battle.RULESET,data_hash,revision,worker_hash,prepared])).hexdigest()
    settings["condition_key"] = condition_key
    with battle.stage_fixed_gamemaster(raw,prefix="pokemoniv-opponent-contrast-") as pin:
        message = packed({"request":{"sample":MODELS[variant],"mode":mode},"master":str(pin),
                          "revision":revision,"prepared":prepared})
        if len(message)>12288:
            return unavailable("native_unavailable")
        try:
            process = subprocess.run(["node",str(WORKER)],input=message,stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,env=child_environment(
                             {"PVP_PVPOKE_SOURCE":str(ROOT/"vendor"/"pvpoke")}),
                         cwd=ROOT,timeout=6,check=True)
        except subprocess.TimeoutExpired:
            return unavailable("time_budget")
        except (OSError, subprocess.CalledProcessError):
            return unavailable("native_unavailable")
    try:
        if len(process.stdout)>8192:
            return unavailable("native_unavailable")
        return _checked(json.loads(process.stdout),variant,settings)
    except (TypeError,AttributeError,KeyError,ValueError):
        return unavailable("native_unavailable")


class PatternLesson:
    mode = "fixed_tactical_lesson"
    source = "selection_pattern"
    supports_rematch = False

    def __init__(self, raw, fork):
        from pvpoke_tactical_b05 import B05Environment
        self.environment_type = B05Environment
        self.gamemaster = raw
        self.problem_id = fork["kind"]
        self.fork = {k:fork[k] for k in ("kind","turn","decisions_before")}

    def restore(self, environment):
        from pvpoke_rl_step_client import NativeStepError
        try:
            environment.reset(seed=31)
            view, *_ = environment._read_result(environment._rpc({"op":"team_pattern_open", **self.fork}))
            if view:
                return view
        except (ValueError, NativeStepError):
            pass
        raise battle.BattleRequestError(422, "戦術の直後から練習できる局面がありません")


def start(sessions, scope, payload, gamemaster, *, get_party, **game_data):
    from pvpoke_tactical_b05 import enabled
    if not enabled():
        raise battle.BattleRequestError(404, "Selected practice is unavailable")
    fork = payload.get("pattern_lesson")
    if (type(fork) is not dict or set(fork) != {"kind","turn","decisions_before","binding","condition_key"}
            or fork["kind"] not in KINDS or not _integer(fork["turn"],1,501)
            or not _integer(fork["decisions_before"],0,199)
            or set(payload) != {"quick_three","own_members","opponent_members","pattern_lesson"}):
        raise battle.BattleRequestError(400, "Invalid practice selector")
    quick = {k:v for k,v in payload.items() if k != "pattern_lesson"}
    pair = dict(quick, contrast="selected", ruleset_id=battle.RULESET, mode=TACTICS)
    validate(pair)
    own, opponent = battle.setup_quick_rosters(quick, get_party, **game_data)
    with gamemaster.open("rb") as f:
        raw = f.read(5*1024*1024+1)
    data_hash = sha256(raw).hexdigest()
    revision = history.engine_revision()
    build = tactics_revision(calculation_version(game_data["engine"].DATA))
    if not build or data_hash != FILES["gamemaster.json"][1] or revision != EXPECTED_ENGINE:
        raise battle.BattleRequestError(409, "Changed data")
    key, binding = _identity(build,data_hash,revision,dict(own=own,opponent=opponent),pair)
    if fork["condition_key"] != key or fork["binding"] != binding:
        raise battle.BattleRequestError(409, "Changed comparison")
    return sessions.start(scope,None,own,opponent,None,quick=True,fixed_replay=PatternLesson(raw,fork))
