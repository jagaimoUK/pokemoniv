"""Opt-in local verifier for a matched December 3 normal-GL trial snapshot.

No web routes, downloads, default data changes, or persistent session data.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import pvpoke_batch_v2 as engine
import pvpoke_team_battle as battle
from pvpoke_rl_team_env import QuickPracticeEnvironment
from pvpoke_tactical_frontier import (
    FrontierUnavailable, generate_banked_charge_frontier, generate_shield_frontier,
)

UPSTREAM_COMMIT = "25cfce538f253dd0acbd01499be9782363546fbf"
SNAPSHOT_DATE = "2026-12-03"
PINS = {
    "gamemaster.json": "1891ff078e9affde57b528676508fc3586d4a992858382adba0a917f2585ae4e",
    "rankings-1500.json": "bedf59bdd848db258a7aacfebaf4b772acc03491092fafdb195d63380e55760e",
    "Pokemon.js": "a3646035edfe30e8136e8121ed3981aec2bcf094dca582354234b79eca34321e",
}
MAX_FILE_BYTES = 5 * 1024 * 1024
TRIAL_ROSTER = (
    ("quagsire", "MUD_SHOT", "AQUA_TAIL", "STONE_EDGE"),
    ("clodsire", "POISON_STING", "STONE_EDGE", "EARTHQUAKE"),
    ("azumarill", "BUBBLE", "ICE_BEAM", "PLAY_ROUGH"),
)
GOALS = {"shield": generate_shield_frontier, "banked_charge": generate_banked_charge_frontier}


class TrialSnapshotError(ValueError):
    """The candidate is unavailable or cannot produce a valid isolated trial."""


def _load_files(directory):
    raw = {}
    for name, expected in PINS.items():
        path = Path(directory) / name
        if not path.is_file():
            raise TrialSnapshotError(f"Missing verified trial file: {name}")
        try:
            with path.open("rb") as file:
                data = file.read(MAX_FILE_BYTES + 1)
        except OSError as error:
            raise TrialSnapshotError(f"Could not read trial file: {name}") from error
        if len(data) > MAX_FILE_BYTES or sha256(data).hexdigest() != expected:
            raise TrialSnapshotError(f"Trial file checksum mismatch: {name}")
        raw[name] = data
    return raw


def _member(species, moves):
    return {"species": species, **dict(zip(battle.MOVE_FIELDS, moves, strict=True))}


def _prepare_cpu(ranking, ineligible, game_data):
    """Choose only legal, distinct normal-GL entries with the listed moves."""
    catalog = game_data["catalog"]
    cpu, clauses = [], set()
    for item in ranking:
        sid, moves = item.get("speciesId"), item.get("moveset")
        if not isinstance(sid, str) or sid in ineligible or not isinstance(moves, list) or len(moves) != 3:
            continue
        entry = catalog.get(sid)
        if (not entry or moves[0] not in entry["fastMoves"] or moves[1] == moves[2] or
                any(move not in entry["chargedMoves"] for move in moves[1:])):
            continue
        try:
            row, = battle.prepare_free_roster([_member(sid, moves)], size=1, label="通常GL試験", **game_data)
        except battle.BattleRequestError as error:
            if error.status != 422:
                raise
            continue
        clause = row["roster_clause_id"]
        if clause not in clauses:
            clauses.add(clause)
            cpu.append(row)
        if len(cpu) == 3:
            return cpu
    raise TrialSnapshotError("No three legal and distinct opponent entries in the trial snapshot")


@contextmanager
def _snapshot_environment(directory, lead):
    raw = _load_files(directory)
    master = json.loads(raw["gamemaster.json"])
    ranking = json.loads(raw["rankings-1500.json"])
    source = raw["Pokemon.js"].decode("utf-8")
    match = re.search(r"\bvar\s+cpms\s*=\s*\[([^\]]+)\]", source)
    if match is None:
        raise TrialSnapshotError("Pinned Pokémon.js has no CP multiplier table")
    cpms = [float(value.strip()) for value in match[1].split(",") if value.strip()]
    if not 90 <= len(cpms) <= 200:
        raise TrialSnapshotError("Pinned Pokémon.js has an invalid CP multiplier table")
    species = {row["speciesId"]: row for row in master["pokemon"]}
    by_move = {move["moveId"] for move in master["moves"]}
    catalog = {sid: {"fastMoves": [move for move in row["fastMoves"] if move in by_move],
                     "chargedMoves": [move for move in engine.charged_move_pool(row) if move in by_move]}
               for sid, row in species.items()}
    ineligible = frozenset(master["greatLeagueIneligible"])
    for sid in ineligible:
        catalog.pop(sid, None)
    game_data = {"catalog": catalog, "species": species, "cpms": cpms, "engine": engine}
    rows = [_member(sid, moves) for sid, *moves in TRIAL_ROSTER]
    own = battle.prepare_free_roster(rows[lead:] + rows[:lead], size=3, label="合成練習", **game_data)
    cpu = _prepare_cpu(ranking, ineligible, game_data)
    # Stage exactly the verified bytes in a private directory. The worker
    # reopens this file on replay; changes to the input folder cannot mix versions.
    with TemporaryDirectory(prefix="pokemoniv-task86-") as temp:
        master_path = Path(temp) / "gamemaster.json"
        master_path.write_bytes(raw["gamemaster.json"])
        with QuickPracticeEnvironment(master_path, own, cpu, ruleset_id=battle.RULESET) as env:
            yield env


def run_trial(directory, *, goal, seed, lead=0):
    if goal not in GOALS:
        raise TrialSnapshotError("Unknown trial goal")
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise TrialSnapshotError("Trial seed must be a 32-bit unsigned integer")
    if type(lead) is not int or not 0 <= lead < len(TRIAL_ROSTER):
        raise TrialSnapshotError("Trial lead is outside the synthetic roster")
    with _snapshot_environment(directory, lead) as env:
        frontier, observation = GOALS[goal](env, seed)
        public = battle.public_observation(observation, env.ui_fast_timing())
        restored = frontier.restore(env)
        if battle.public_observation(restored, env.ui_fast_timing()) != public:
            raise TrialSnapshotError("The same public decision could not be restored")
        return {
            "source": "pvpoke_normal_gl_trial", "league": "great", "cp_cap": 1500,
            "snapshot_date": SNAPSHOT_DATE, "revision": UPSTREAM_COMMIT,
            "observed_usage": False, "goal": goal, "turn": public["turn"],
            "phase": public["phase"], "legal_actions": public["legal_actions"],
            "opponent_active": public["opponent"]["active_species"],
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", required=True, type=Path)
    parser.add_argument("--goal", choices=GOALS, required=True)
    parser.add_argument("--seed", type=int, default=73)
    parser.add_argument("--lead", type=int, choices=range(len(TRIAL_ROSTER)), default=0)
    args = parser.parse_args(argv)
    try:
        result = run_trial(args.snapshot_dir, goal=args.goal, seed=args.seed, lead=args.lead)
    except (TrialSnapshotError, FrontierUnavailable, battle.BattleRequestError) as error:
        parser.exit(2, f"Trial unavailable: {error}\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
