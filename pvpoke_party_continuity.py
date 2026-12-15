"""Ephemeral paired 3v3 rehearsal; validates explicit cards via Quick Battle."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from pvpoke_child_env import child_environment
import pvpoke_team_battle as battle
import pvpoke_tactical_history as history
import pvpoke_party_opponent_contrast as opponent_contrast
import pvpoke_party_swap_rehearsal as selected_swap
import pvpoke_party_deliberate_wait as deliberate_wait

OPERATION = battle.CONTINUITY_OPERATION
POLICIES = ("native-standard-both-v1", "native-self-hold-first-charge-once-v1")
REQUEST_FIELDS = {"quick_three", "ruleset_id", "policy", "candidates", "cases"}
ID = re.compile(r"[a-zA-Z0-9_-]{1,48}")
ROOT = Path(__file__).resolve().parent
WORKER = ROOT / "pvpoke_party_continuity.js"
SEED = 31  # Equal over the entire matrix and never configurable by the request.
MAX_RUN_SECONDS = 15
MAX_OUTPUT = 64 * 1024
MAX_WORKER_INPUT = 32 * 1024


def validate(payload):
    if deliberate_wait.matches(payload):
        return deliberate_wait.validate(payload)
    if opponent_contrast.is_contrast(payload):
        return opponent_contrast.validate(payload)
    if selected_swap.is_selected_swap(payload):
        payload = selected_swap.parse(payload).matrix
    if (set(payload) != REQUEST_FIELDS or payload["quick_three"] is not True
            or payload["policy"] not in POLICIES):
        raise battle.BattleRequestError(400, "Invalid paired rehearsal")
    if payload["ruleset_id"] != battle.RULESET:
        raise battle.BattleRequestError(422, "Only standard Great League is supported")

    def roster_set(entries, minimum, maximum):
        if type(entries) is not list or not minimum <= len(entries) <= maximum:
            raise battle.BattleRequestError(400, "Invalid paired rehearsal size")
        ids = set()
        for entry in entries:
            if (type(entry) is not dict or set(entry) != {"id", "members"}
                    or not isinstance(entry["id"], str) or not ID.fullmatch(entry["id"])
                    or entry["id"] in ids or type(entry["members"]) is not list
                    or len(entry["members"]) != 3 or any(type(r) is not dict for r in entry["members"])):
                raise battle.BattleRequestError(400, "Invalid paired rehearsal trio")
            ids.add(entry["id"])
        return entries

    return roster_set(payload["candidates"], 2, 2), roster_set(payload["cases"], 1, 2)


def request(payload, *, game_master, catalog, cpms, engine):
    if deliberate_wait.matches(payload):
        return deliberate_wait.request(payload, game_master=game_master, engine=engine)
    if opponent_contrast.is_contrast(payload):
        return opponent_contrast.request(payload, game_master=game_master,catalog=catalog,cpms=cpms,engine=engine)
    swap = selected_swap.parse(payload) if selected_swap.is_selected_swap(payload) else None
    if swap is not None:
        payload = swap.matrix
    candidates, cases = validate(payload)
    policy = payload["policy"]
    # The validator index comes from the very same parsed document as Native.
    # One owner compute slot wraps this entire function, including staging.
    species = {row["speciesId"]: row for row in game_master["pokemon"]}
    game_data = dict(catalog=catalog, species=species, cpms=cpms, engine=engine)
    own = [{"id": item["id"], "roster": battle.prepare_free_roster(
        item["members"], size=3, label="自分の3体", **game_data)} for item in candidates]
    opponents = [{"id": item["id"], "roster": battle.prepare_free_roster(
        item["members"], size=3, label="相手の3体", **game_data)} for item in cases]
    if swap is not None:
        selected_swap.verify_prepared(swap, own, opponents)
    if own[0]["roster"] == own[1]["roster"]:
        raise battle.BattleRequestError(422, "Choose two different trios or lead orders")
    staged = battle.quick_gamemaster_bytes(game_master)
    digest = sha256(staged).hexdigest()
    keys = [(a["id"], b["id"]) for a in own for b in opponents]
    condition_key = sha256(json.dumps(
        ["party-continuity-v1", history.engine_revision(), digest, battle.RULESET, policy,
         SEED, [r["roster"] for r in own], [r["roster"] for r in opponents]],
        sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    settings = dict(condition_key=condition_key, ruleset_id=battle.RULESET, policy=policy,
                    practice_start="from_full_health", comparison="fixed_native_scenarios_not_probability")

    if swap is not None:
        settings.update(swap.summary())

    def unavailable(reason):
        return {**settings, "counts": {"requested": len(keys), "completed": 0, "uncomputed": len(keys)},
                "rows": [{"candidate_id": a, "case_id": b, "status": "uncomputed",
                          "reason": reason, "decisions": 0} for a, b in keys]}

    with battle.stage_fixed_gamemaster(staged, prefix="pokemoniv-paired-practice-") as path:
        message = json.dumps(dict(gamemasterPath=str(path), expectedSha256=digest, rulesetId=battle.RULESET,
                                  policy=policy, seed=SEED, candidates=own, cases=opponents),
                             ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
        if len(message) > MAX_WORKER_INPUT:
            raise battle.BattleRequestError(503, "Paired rehearsal worker input exceeds size limit")
        try:
            process = subprocess.run(
                ["node", str(WORKER)], input=message, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env=child_environment({"PVP_PVPOKE_SOURCE": str(ROOT / "vendor" / "pvpoke")}),
                cwd=ROOT, timeout=MAX_RUN_SECONDS, check=True,
            )
        except subprocess.TimeoutExpired:
            return unavailable("time_budget")
        except (OSError, subprocess.CalledProcessError):
            return unavailable("native_unavailable")
    if len(process.stdout) > MAX_OUTPUT:
        return unavailable("native_unavailable")
    try:
        response = json.loads(process.stdout)
        rows = response["rows"]
        if (response["ruleset_id"] != battle.RULESET or response["policy"] != policy
                or [(row["candidate_id"], row["case_id"]) for row in rows] != keys
                or any(row["status"] not in ("completed", "uncomputed") for row in rows)):
            raise ValueError("Unexpected worker result")
        completed = sum(row["status"] == "completed" for row in rows)
    except (ValueError, KeyError, TypeError):
        return unavailable("native_unavailable")
    return {**settings, "counts": {"requested": len(keys), "completed": completed,
                                    "uncomputed": len(keys)-completed}, "rows": rows}
