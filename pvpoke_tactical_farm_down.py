"""Two opt-in farm-down decisions using a checksum-pinned normal-GL snapshot."""
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import MappingProxyType

import pvpoke_batch_v2 as engine
import pvpoke_team_battle as battle
from pvpoke_rl_step_client import NativeStepError
from pvpoke_rl_team_env import QuickPracticeEnvironment

UPSTREAM_COMMIT = "25cfce538f253dd0acbd01499be9782363546fbf"
SNAPSHOT_DATE = "2026-12-03"
PINS = {
    "gamemaster.json": "1891ff078e9affde57b528676508fc3586d4a992858382adba0a917f2585ae4e",
    "rankings-1500.json": "bedf59bdd848db258a7aacfebaf4b772acc03491092fafdb195d63380e55760e",
    "Pokemon.js": "a3646035edfe30e8136e8121ed3981aec2bcf094dca582354234b79eca34321e",
}
MAX_FILE_BYTES = 5 * 1024 * 1024
SERVER_SNAPSHOT_DIRECTORY = 'PVP_TACTICAL_CANDIDATE_DIR'
NATIVE_POKEMON_SOURCE = Path(__file__).resolve().parent / "vendor/pvpoke/src/js/pokemon/Pokemon.js"
OWN_RESERVES = ("skarmory", "lanturn")
CPU_LAST = "toxapex"
MAX_SCAN_ACTIONS = 48
MAX_FOLLOW_ACTIONS = 12
MAX_VISIBLE_POST_SWITCH_TURNS = 20
MAX_VISIBLE_POST_SWITCH_MS = 20_000
TURN_MS = 500


class FarmTrialUnavailable(ValueError):
    """The sampled state does not prove the exercise."""


@dataclass(frozen=True, slots=True)
class PublicFrontier:
    prefix: tuple[str, ...]
    signature: str
    target: str
    switch_turn: int


COMPARE_OPERATION = "farm-down-compare"
ENABLE_FIXED_PROBLEMS = "PVP_TACTICAL_FARM_DOWN_ENABLED"
ENABLE_FIXED_REPLAY = "PVP_TACTICAL_FARM_REPLAY_ENABLED"
REPLAY_SELECTOR = "farm_down_problem"
_FIXED_SEED = 173
_FIXED_OPENING = ("fast", "wait", "wait") * 3 + ("shield_yes", "wait")
# Locked to a replayed public decision in the 12/3 normal-GL data. No search
# or substitute problem is allowed if the published snapshot stops matching.
FIXED_PROBLEMS = MappingProxyType({
    "wigglytuff-pangoro-v1": ("primeape", PublicFrontier(
        _FIXED_OPENING + ("fast", "wait", "wait") * 5 + ("fast", "shield_yes", "wait"),
        "03085490225fbc2a65b22e673ef764fc7cc010c68e20d409387f9481cdfa21b4",
        "pangoro", 17)),
    "wigglytuff-scrafty-v1": ("pangoro", PublicFrontier(
        _FIXED_OPENING + ("fast", "wait", "wait") * 6 + ("fast", "wait", "shield_yes", "wait"),
        "4a5a9ba475fdb75d414c146e9e9d5c92b035154fc44a397ae16e937600db70e3",
        "scrafty", 15)),
})


@dataclass(frozen=True, slots=True)
class FixedReplay:
    gamemaster: bytes = field(repr=False)
    frontier: PublicFrontier

    @contextmanager
    def staged(self):
        with TemporaryDirectory(prefix="pokemoniv-task86-") as directory:
            path = Path(directory) / "gamemaster.json"
            path.write_bytes(self.gamemaster)
            path.chmod(0o400)
            yield path

    def restore(self, env):
        try:
            return _restore_frontier(env, _FIXED_SEED, self.frontier)
        except (FarmTrialUnavailable, NativeStepError) as error:
            raise battle.BattleRequestError(422, "固定試験局面を確認できません") from error

    def observed_review(self, session):
        return _observed_review(session)


def fixed_problems_enabled():
    return (
        os.environ.get("PVP_TACTICAL_TRIAL_ENABLED") == "1"
        and os.environ.get(ENABLE_FIXED_PROBLEMS) == "1"
        and bool(os.environ.get(SERVER_SNAPSHOT_DIRECTORY))
    )


def fixed_replay_enabled():
    return fixed_problems_enabled() and os.environ.get(ENABLE_FIXED_REPLAY) == "1"


def start_fixed_replay(sessions, scope, payload):
    if not fixed_replay_enabled():
        raise battle.BattleRequestError(404, "Tactical replay is unavailable")
    leader, frontier = _select_problem(payload, REPLAY_SELECTOR)
    replay, own, cpu = _prepare_matchup(leader, frontier)
    return sessions.start(
        scope, None, own, cpu, None, quick=True, fixed_replay=replay,
        roster_notice="合成の固定局面から操作します。技1とゲージ技はどちらも選べます。",
    )


def _select_problem(payload, selector):
    if payload.keys() != {selector} or type(payload[selector]) is not str:
        raise battle.BattleRequestError(400, "Invalid tactical problem selector")
    selected = FIXED_PROBLEMS.get(payload[selector])
    if selected is None:
        raise battle.BattleRequestError(400, "Invalid tactical problem selector")
    return selected


def compare_fixed_request(payload):
    """Reveal only outcomes from a verified, synthetic case; create no session."""
    if not fixed_problems_enabled():
        raise battle.BattleRequestError(404, "Tactical comparison is unavailable")
    leader, frontier = _select_problem(payload, "problem_id")
    replay, own, cpu = _prepare_matchup(leader, frontier)
    try:
        with replay.staged() as gamemaster:
            with QuickPracticeEnvironment(gamemaster, own, cpu, ruleset_id=battle.RULESET) as env:
                result = prove_frontier(env, _FIXED_SEED, frontier)
    except (FarmTrialUnavailable, NativeStepError) as error:
        raise battle.BattleRequestError(422, "固定試験局面を確認できません") from error
    own_fields = ("hp", "energy", "turn", "elapsed_ms")
    return {
        "schema": "farm-down-comparison-v1",
        "problem_id": payload["problem_id"],
        "snapshot_date": SNAPSHOT_DATE,
        "revision": UPSTREAM_COMMIT,
        "verification": "simulator_current_cpu_only",
        "observed_usage": False,
        "comparison": "fast_only_vs_first_legal_charge",
        **{branch: {key: result[branch][key] for key in own_fields}
           for branch in ("initial", "fast_only", "immediate_charge")},
        **{key: result[key] for key in ("target", "extra_charge_executed", "cost_hp", "cost_ko_turns")},
    }


def _load_files(directory):
    raw = {}
    for name, expected in PINS.items():
        path = Path(directory) / name
        if not path.is_file():
            raise FarmTrialUnavailable(f"Missing verified trial file: {name}")
        try:
            with path.open("rb") as file:
                data = file.read(MAX_FILE_BYTES + 1)
        except OSError as error:
            raise FarmTrialUnavailable(f"Could not read trial file: {name}") from error
        if len(data) > MAX_FILE_BYTES or sha256(data).hexdigest() != expected:
            raise FarmTrialUnavailable(f"Trial file checksum mismatch: {name}")
        raw[name] = data
    return raw


def _cp_multipliers(source):
    match = re.search(r"\bvar\s+cpms\s*=\s*\[([^\]]+)\]", source)
    if match is None:
        raise FarmTrialUnavailable("No CP multiplier table found")
    try:
        cpms = [float(value.strip()) for value in match[1].split(",") if value.strip()]
    except ValueError as error:
        raise FarmTrialUnavailable("Invalid CP multiplier table") from error
    if not 90 <= len(cpms) <= 200:
        raise FarmTrialUnavailable("Invalid CP multiplier table length")
    return cpms


def _prepare_matchup(leader, frontier):
    try:
        raw = _load_files(os.environ[SERVER_SNAPSHOT_DIRECTORY])
        master = json.loads(raw["gamemaster.json"])
        ranking = json.loads(raw["rankings-1500.json"])
        cpms = _cp_multipliers(raw["Pokemon.js"].decode("utf-8"))
        try:
            native_cpms = _cp_multipliers(NATIVE_POKEMON_SOURCE.read_text(encoding="utf-8"))
        except OSError as error:
            raise FarmTrialUnavailable("Could not verify the native CP multiplier table") from error
        if cpms != native_cpms:
            raise FarmTrialUnavailable("Candidate CP multiplier table differs from the native worker")
        species = {row["speciesId"]: row for row in master["pokemon"]}
        by_move = {move["moveId"] for move in master["moves"]}
        catalog = {sid: {"fastMoves": [move for move in row["fastMoves"] if move in by_move],
                         "chargedMoves": [move for move in engine.charged_move_pool(row) if move in by_move]}
                   for sid, row in species.items()}
        ineligible = frozenset(master["greatLeagueIneligible"])
        for sid in ineligible:
            catalog.pop(sid, None)
        game_data = {"catalog": catalog, "species": species, "cpms": cpms, "engine": engine}
        moves = {row["speciesId"]: row["moveset"] for row in reversed(ranking)}
        def prepare(ids):
            rows = [{"species": sid, **dict(zip(battle.MOVE_FIELDS, moves[sid], strict=True))}
                    for sid in ids]
            return battle.prepare_free_roster(rows, size=3, label="固定局面", **game_data)

        own = prepare(("wigglytuff", *OWN_RESERVES))
        cpu = prepare((leader, frontier.target, CPU_LAST))
    except (battle.BattleRequestError, KeyError, ValueError) as error:
        raise battle.BattleRequestError(422, "固定試験局面を確認できません") from error
    return FixedReplay(raw["gamemaster.json"], frontier), own, cpu


def _lead(view):
    return view["own"]["team"][view["own"]["active_slot"]]


def _charges(view):
    return tuple(a for a in view["legal_actions"] if a.startswith("charge_"))


def _last_seq(view):
    return max((row["seq"] for row in view["recent_events"]), default=-1)


def _public_signature(env, view):
    public_view = battle.public_observation(view, env.ui_fast_timing())
    canonical = json.dumps(public_view, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(canonical.encode("ascii")).hexdigest()


def _step(env, view, action):
    if action not in view["legal_actions"]:
        raise FarmTrialUnavailable("Illegal decision in sampled branch")
    view, _, ended, stopped, _ = env.step(action)
    if not view or ended or stopped:
        raise FarmTrialUnavailable("Sampled branch ended before a playable position")
    return view


def _replay(env, seed, prefix):
    view, _ = env.reset(seed=seed)
    if view is None:
        raise FarmTrialUnavailable("Could not start the selected trial roster")
    for action in prefix:
        view = _step(env, view, action)
    return view


def _visible_switch(events, latest, elapsed_ms):
    """Only an actual public, voluntary opponent switch can create a window."""
    for row in events:
        if row["actor"] == "opponent" and row["kind"] == "switch":
            latest = ((row["species"], row["turn"], elapsed_ms)
                      if row.get("forced") is False else None)
    return latest


def _replay_switch(env, seed, prefix):
    """Recover the voluntary event from the replayed public stream."""
    view = _replay(env, seed, ())
    latest, last_seq = None, -1
    for action in (*prefix, None):
        fresh = [row for row in view["recent_events"] if row["seq"] > last_seq]
        last_seq = _last_seq(view)
        latest = _visible_switch(fresh, latest, view["elapsed_ms"])
        if action is None:
            return view, latest
        view = _step(env, view, action)


def _clock_closed(env):
    # Internal audit assertion, not a discovery signal or a public output.
    return env.private_replay()["state"]["sides"][1]["switch_timer_ms"] > TURN_MS


def _branch(env, view, target, *, charged_action=None):
    farm = charged_action is None
    slot = view["own"]["active_slot"]
    initial_shields = view["own"]["shields"]
    last_seq = _last_seq(view)
    fast_turns, charge_event, faint_turn = set(), None, None
    for index in range(MAX_FOLLOW_ACTIONS):
        action = ("fast" if farm else charged_action) if index == 0 else (
            "fast" if farm and faint_turn is None and "fast" in view["legal_actions"] else "wait")
        view = _step(env, view, action)
        if (view["own"]["active_slot"] != slot or _lead(view)["hp"] <= 0 or
                view["own"]["shields"] != initial_shields):
            raise FarmTrialUnavailable("Lead or shield state changed during comparison")
        fresh = [row for row in view["recent_events"] if row["seq"] > last_seq]
        last_seq = _last_seq(view)
        for row in fresh:
            if row["actor"] == "self":
                if row["kind"] == "fast":
                    fast_turns.add(row["turn"])
                if row["kind"] == "charged":
                    if farm or row["shielded"]:
                        raise FarmTrialUnavailable("No comparable unshielded charge")
                    charge_event = row
            else:
                if row["kind"] == "switch" and faint_turn is None:
                    raise FarmTrialUnavailable("Opponent switched before the knockout")
                if row["kind"] in ("charged", "charge_announced") and faint_turn is None and farm:
                    raise FarmTrialUnavailable("Opponent could counter-charge before the farm")
                if row["kind"] == "faint" and row["species"] == target and faint_turn is None:
                    faint_turn = row["turn"]
                    strike_turns = fast_turns if farm else ({charge_event["turn"]} if charge_event else set())
                    if faint_turn not in strike_turns and faint_turn - 1 not in strike_turns:
                        raise FarmTrialUnavailable("The recorded knockout does not match the chosen move")
        if (faint_turn is not None and view["phase"] == "turn" and
                view["opponent"]["active_species"] != target):
            if farm and not _clock_closed(env):
                raise FarmTrialUnavailable("Switch clock reopened before reaching the next foe")
            return view, faint_turn
        if view["phase"] == "shield":
            raise FarmTrialUnavailable("Charge interrupted the comparison")
    raise FarmTrialUnavailable("Branch budget exhausted before reaching the same next foe")


def _prove_charge_execution(env, view, action):
    last_seq = _last_seq(view)
    for next_action in (action, "wait", "wait", "wait"):
        view = _step(env, view, next_action)
        for row in view["recent_events"]:
            if row["seq"] > last_seq and row["kind"] == "charged" and row["actor"] == "self":
                return row["move_id"]
    raise FarmTrialUnavailable("The conserved charged move did not actually execute")


def _summary(view):
    return {"hp": _lead(view)["hp"], "energy": _lead(view)["energy_points"],
            "turn": view["turn"], "elapsed_ms": view["elapsed_ms"]}


def _restore_frontier(env, seed, frontier):
    """Restore only the sealed public decision after the voluntary switch."""
    if len(frontier.prefix) > MAX_SCAN_ACTIONS:
        raise FarmTrialUnavailable("Decision prefix exceeds trial bounds")
    start, latest = _replay_switch(env, seed, frontier.prefix)
    if (not latest or latest[:2] != (frontier.target, frontier.switch_turn) or
            not 0 <= start["turn"] - latest[1] <= MAX_VISIBLE_POST_SWITCH_TURNS or
            not 0 <= start["elapsed_ms"] - latest[2] <= MAX_VISIBLE_POST_SWITCH_MS or
            start["phase"] != "turn" or "fast" not in start["legal_actions"] or
            _public_signature(env, start) != frontier.signature or
            start["opponent"]["active_species"] != frontier.target or not _clock_closed(env)):
        raise FarmTrialUnavailable("No identical playable state after a real voluntary switch with a closed clock")
    return start


def prove_frontier(env, seed, frontier):
    """Compare both branches from an identical verified public decision."""
    start = _restore_frontier(env, seed, frontier)
    start_stats = _summary(start)
    immediate = _charges(start)
    if not immediate:
        raise FarmTrialUnavailable("No real immediate charged move is legal")
    farm, farm_turn = _branch(env, start, frontier.target)
    farm_signature = _public_signature(env, farm)
    reset = _replay(env, seed, frontier.prefix)
    if _public_signature(env, reset) != frontier.signature or not _clock_closed(env):
        raise FarmTrialUnavailable("Branches cannot start from the same decision")
    early, early_turn = _branch(env, reset, frontier.target, charged_action=immediate[0])
    opponent_next = farm["opponent"]["active_species"]
    extra = next((a for a in _charges(farm) if a not in _charges(early)), None)
    if (not extra or opponent_next != early["opponent"]["active_species"] or
            farm_turn <= early_turn or _lead(farm)["hp"] >= _lead(early)["hp"] or
            _lead(farm)["energy_points"] < start_stats["energy"] or
            _lead(farm)["energy_points"] <= _lead(early)["energy_points"]):
        raise FarmTrialUnavailable("No meaningful HP-for-charge tradeoff at the same next opponent")
    reset = _replay(env, seed, frontier.prefix)
    if _public_signature(env, reset) != frontier.signature:
        raise FarmTrialUnavailable("Stored-charge branch is not repeatable")
    experiment, _ = _branch(env, reset, frontier.target)
    if _public_signature(env, experiment) != farm_signature:
        raise FarmTrialUnavailable("Stored-charge decision shifted after replay")
    next_move = _prove_charge_execution(env, experiment, extra)
    return {"initial":start_stats, "target":frontier.target, "switch_turn":frontier.switch_turn,
            "next_target":opponent_next, "fast_only":_summary(farm), "immediate_charge":_summary(early),
            "extra_charge_executed":next_move,
            "cost_hp":_lead(early)["hp"] - _lead(farm)["hp"],
            "cost_ko_turns":farm_turn - early_turn}


def _observed_review(session):
    """Extract the allowlisted final values from the completed live worker."""
    unavailable = {"status": "unavailable"}
    if session.status != "terminated" or not session.review_actions:
        return unavailable
    try:
        replay = session.environment.private_replay()
        terminal = replay["result"]
        state = replay["state"]
        own = state["sides"][0]
        slot = own["active_slot"]
        if type(slot) is not int or not 0 <= slot < len(own["team"]):
            return unavailable
        active = own["team"][slot]
        first = replay["decisions"][len(session.fixed_replay.frontier.prefix)]
        events = replay["events"]
        action = session.review_actions[0]
        hp, max_hp, energy = (active[k] for k in ("hp", "max_hp", "energy_points"))
        start_turn = first["turn"]
        turns = session.result["turns"]
        if (terminal["terminated"] is not True or terminal["truncated"] is not False
                or terminal["outcome"] != session.result["outcome"] or state["turn"] != turns + 1
                or first["actions"][0] != action or type(start_turn) is not int
                or not 0 <= start_turn <= state["turn"]
                or any(type(value) is not int for value in (hp, max_hp, energy))
                or max_hp <= 0 or not 0 <= hp <= max_hp or not 0 <= energy <= 100
                or not isinstance(active["species"], str) or not active["species"]
                or not isinstance(events, list) or not events
                or any(event["seq"] != index or type(event["turn"]) is not int
                       for index, event in enumerate(events, 1))):
            return unavailable
        target = session.fixed_replay.frontier.target
        knockouts = [event["turn"] for event in events
                     if event["kind"] == "faint" and event["actor"] == 1
                     and event["species"] == target and start_turn <= event["turn"] <= state["turn"]]
    except (NativeStepError, KeyError, IndexError, TypeError, ValueError):
        return unavailable
    return {"status": "observed", "first_action": action, "target": target,
            "target_ko_turn": min(knockouts, default=None), "turns": turns,
            "own_active": {"species": active["species"], "hp": hp, "max_hp": max_hp,
                           "energy_points": energy}}
