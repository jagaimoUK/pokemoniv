"""Farm-down exercise verifier with explicit, pinned normal-GL data opt-in."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
from types import MappingProxyType

import pvpoke_tactical_trial_snapshot as source
import pvpoke_team_battle as battle
from pvpoke_rl_step_client import NativeStepError
from pvpoke_rl_team_env import QuickPracticeEnvironment

MATCHUPS = {
    "gastrodon-bastiodon": ("gastrodon", "clodsire", "bastiodon"),
    "gastrodon-probopass": ("gastrodon", "bastiodon", "probopass"),
    "venusaur-whiscash": ("venusaur", "quagsire", "whiscash"),
    "wigglytuff-pangoro": ("wigglytuff", "primeape", "pangoro"),
    "wigglytuff-scrafty": ("wigglytuff", "pangoro", "scrafty"),
    "azumarill-magcargo": ("azumarill", "talonflame", "magcargo"),
}
OWN_RESERVES = ("skarmory", "lanturn")
CPU_LAST = "toxapex"
MAX_SCAN_ACTIONS = 48
MAX_FRONTIERS = 5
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
    "wigglytuff-pangoro-v1": ("wigglytuff-pangoro", PublicFrontier(
        _FIXED_OPENING + ("fast", "wait", "wait") * 5 + ("fast", "shield_yes", "wait"),
        "03085490225fbc2a65b22e673ef764fc7cc010c68e20d409387f9481cdfa21b4",
        "pangoro", 17)),
    "wigglytuff-scrafty-v1": ("wigglytuff-scrafty", PublicFrontier(
        _FIXED_OPENING + ("fast", "wait", "wait") * 6 + ("fast", "wait", "shield_yes", "wait"),
        "4a5a9ba475fdb75d414c146e9e9d5c92b035154fc44a397ae16e937600db70e3",
        "scrafty", 15)),
})


def fixed_problems_enabled():
    return os.environ.get(ENABLE_FIXED_PROBLEMS) == "1" and source.candidate_session_enabled()


def fixed_replay_enabled():
    return fixed_problems_enabled() and os.environ.get(ENABLE_FIXED_REPLAY) == "1"


def start_fixed_replay(sessions, scope, payload):
    """Play from a sealed fixed decision with the regular quick battle worker."""
    if not fixed_replay_enabled():
        raise battle.BattleRequestError(404, "Tactical replay is unavailable")
    if payload.keys() != {REPLAY_SELECTOR} or type(payload[REPLAY_SELECTOR]) is not str:
        raise battle.BattleRequestError(400, "Invalid tactical replay selector")
    selected = FIXED_PROBLEMS.get(payload[REPLAY_SELECTOR])
    if selected is None:
        raise battle.BattleRequestError(400, "Invalid tactical replay selector")
    matchup, frontier = selected
    try:
        pinned, own, cpu = _prepare_matchup(os.environ[source.SERVER_SNAPSHOT_DIRECTORY], matchup)
    except (FarmTrialUnavailable, source.TrialSnapshotError, battle.BattleRequestError) as error:
        raise battle.BattleRequestError(422, "固定試験局面を確認できません") from error

    # Restore the legal opening and assert an exact public signature, including
    # the visible voluntary switch and the legal initial decisions. Existing
    # rematch repeats the same check. No import of HP/clock or client moves list.
    base = battle.TacticalFrontier(_FIXED_SEED, frontier.prefix, "turn", ("fast", "wait"))
    replay = battle.TacticalReplayPoint(base, (), frontier.signature, False)
    provenance = {
        "provider": "PvPoke", "league": "great", "cp_cap": 1500,
        "retrieved": source.SNAPSHOT_DATE, "revision": source.UPSTREAM_COMMIT, "dataset": "pinned_candidate",
    }
    try:
        return sessions.start(
            scope, None, own, cpu, None, quick=True,
            tactical_frontier=replay, generated_tactical=True, tactical_meta_provenance=provenance,
            roster_notice="合成の固定局面から操作します。技1とゲージ技はどちらも選べます。",
            _pinned_trial_master=pinned,
            _fixed_farm_target=frontier.target,
        )
    except NativeStepError as error:
        raise battle.BattleRequestError(422, "固定試験局面を確認できません") from error


def compare_fixed_request(payload):
    """Reveal only outcomes from a verified, synthetic case; create no session."""
    if not fixed_problems_enabled():
        raise battle.BattleRequestError(404, "Tactical comparison is unavailable")
    if payload.keys() != {"problem_id"} or type(payload["problem_id"]) is not str:
        raise battle.BattleRequestError(400, "Invalid tactical problem selector")
    problem_id = payload["problem_id"]
    selected = FIXED_PROBLEMS.get(problem_id)
    if selected is None:
        raise battle.BattleRequestError(400, "Invalid tactical problem selector")
    matchup, frontier = selected
    try:
        result = _run(os.environ[source.SERVER_SNAPSHOT_DIRECTORY], matchup,
                      lambda env: prove_frontier(env, _FIXED_SEED, frontier))
    except (FarmTrialUnavailable, source.TrialSnapshotError, NativeStepError, battle.BattleRequestError) as error:
        raise battle.BattleRequestError(422, "固定試験局面を確認できません") from error
    own_fields = ("hp", "energy", "turn", "elapsed_ms")
    return {
        "schema": "farm-down-comparison-v1",
        "problem_id": problem_id,
        "snapshot_date": source.SNAPSHOT_DATE,
        "revision": source.UPSTREAM_COMMIT,
        "verification": "simulator_current_cpu_only",
        "observed_usage": False,
        "comparison": "fast_only_vs_first_legal_charge",
        **{branch: {key: result[branch][key] for key in own_fields}
           for branch in ("initial", "fast_only", "immediate_charge")},
        **{key: result[key] for key in ("target", "extra_charge_executed", "cost_hp", "cost_ko_turns")},
    }


def _lead(view):
    return view["own"]["team"][view["own"]["active_slot"]]


def _charges(view):
    return tuple(a for a in view["legal_actions"] if a.startswith("charge_"))


def _last_seq(view):
    return max((row["seq"] for row in view["recent_events"]), default=-1)


def _public_signature(env, view):
    return battle._decision_signature(battle.public_observation(view, env.ui_fast_timing()))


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


def discover_public_frontiers(env, seed):
    """Select all candidates up front using observed actions, never private state."""
    prefix, candidates = [], []
    last_seq, latest = -1, None
    view = _replay(env, seed, ())
    for _ in range(MAX_SCAN_ACTIONS):
        if view["own"]["active_slot"] != 0:
            break
        fresh = [row for row in view["recent_events"] if row["seq"] > last_seq]
        last_seq = _last_seq(view)
        latest = _visible_switch(fresh, latest, view["elapsed_ms"])
        target = view["opponent"]["active_species"]
        if latest:
            species_id, switch_turn, seen_at = latest
            if (species_id == target and 0 <= view["turn"] - switch_turn <= MAX_VISIBLE_POST_SWITCH_TURNS and
                    0 <= view["elapsed_ms"] - seen_at <= MAX_VISIBLE_POST_SWITCH_MS and
                    view["phase"] == "turn" and "fast" in view["legal_actions"] and _charges(view)):
                # The standard public HP bucket is a search heuristic, not a
                # manufactured starting position or a guarantee of a fast KO.
                enemy = next(row for row in view["opponent"]["revealed"] if row["species"] == target)
                if not enemy["fainted"] and enemy["hp_bucket_5pct"] <= 10:
                    candidates.append(PublicFrontier(tuple(prefix), _public_signature(env, view), target, switch_turn))
                    if len(candidates) >= MAX_FRONTIERS:
                        break
        action = next((a for a in ("shield_yes", "fast", "wait") if a in view["legal_actions"]), None)
        if action is None:
            break
        try:
            view = _step(env, view, action)
        except FarmTrialUnavailable:
            break
        prefix.append(action)
    return tuple(candidates)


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


def prove_frontier(env, seed, frontier):
    """Compare both branches from an identical verified public decision."""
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


def generate(env, seed):
    for frontier in discover_public_frontiers(env, seed):
        try:
            return prove_frontier(env, seed, frontier)
        except FarmTrialUnavailable:
            continue
    raise FarmTrialUnavailable("No verified farm-down exercise in this bounded sample")


def _rows(rankings, species_ids):
    return [source._member(species_id, rankings[species_id]) for species_id in species_ids]


def run(directory, matchup, seed):
    if type(matchup) is not str or matchup not in MATCHUPS or type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise FarmTrialUnavailable("Unknown trial matchup or seed")
    return _run(directory, matchup, lambda env: generate(env, seed))


def _prepare_matchup(directory, matchup):
    raw = source._load_files(directory)
    ranks = {row["speciesId"]: row["moveset"] for row in reversed(json.loads(raw["rankings-1500.json"]))}
    own_lead, opposing_lead, reserve = MATCHUPS[matchup]
    pinned, own, _ = source._prepare_snapshot(directory, _rows(ranks, (own_lead, *OWN_RESERVES)))
    peer, cpu, _ = source._prepare_snapshot(directory, _rows(ranks, (opposing_lead, reserve, CPU_LAST)))
    if pinned.digest != peer.digest:
        raise FarmTrialUnavailable("Could not pin one GameMaster for both rosters")
    return pinned, own, cpu


def _run(directory, matchup, evaluate):
    pinned, own, cpu = _prepare_matchup(directory, matchup)
    with pinned.staged() as gamemaster:
        with QuickPracticeEnvironment(gamemaster, own, cpu, ruleset_id=battle.RULESET) as env:
            result = evaluate(env)
    return {"source":"pvpoke_normal_gl_trial", "snapshot_date":source.SNAPSHOT_DATE,
            "revision":source.UPSTREAM_COMMIT, "matchup":matchup, "observed_usage":False,
            "verification":"simulator_current_cpu_only", **result}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", required=True, type=Path)
    parser.add_argument("--matchup", required=True, choices=MATCHUPS)
    parser.add_argument("--seed", type=int, default=12)
    args = parser.parse_args(argv)
    try:
        result = run(args.snapshot_dir, args.matchup, args.seed)
    except (FarmTrialUnavailable, source.TrialSnapshotError, battle.BattleRequestError) as error:
        parser.exit(2, f"Trial unavailable: {error}\n")
    except NativeStepError:
        parser.exit(2, "Trial unavailable: native worker returned no verified result\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
