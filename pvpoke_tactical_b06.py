"""Explicit read-only comparison for the three synthetic B05 stages."""
import json
import os
from pathlib import Path
import subprocess

import pvpoke_tactical_b05 as b05
import pvpoke_team_battle as battle
from pvpoke_child_env import child_environment
from pvpoke_tactical_fixed_replay import prepare_rosters

OPERATION = "switch-compare"
LIMIT = 5 * 1024 * 1024


def enabled():
    return os.environ.get("PVP_TACTICAL_B06_ENABLED") == "1" and b05.enabled()


def validate(payload):
    if not enabled():
        raise battle.BattleRequestError(404, "Switch comparison is unavailable")
    if type(payload) is not dict or set(payload) not in ({"stage"}, {"stage", "own_members", "opponent_members"}):
        raise battle.BattleRequestError(400, "Invalid comparison request")
    stage = payload["stage"]
    timings = b05.SELECTED_TIMINGS if "own_members" in payload else b05.STAGES
    if type(stage) is not str or stage not in timings:
        raise battle.BattleRequestError(400, "Invalid comparison stage")
    return stage


def compare(stage, gamemaster, *, selected=None, **game_data):
    base = Path(__file__).resolve().parent
    try:
        if not gamemaster.is_file() or not 0 < gamemaster.stat().st_size <= LIMIT:
            raise OSError("Unusable fixed GameMaster")
        if selected is None:
            own, opponent = prepare_rosters(game_data)
        else:
            own = b05.prepare_exact(selected["own_members"], "自分の3体", game_data)
            opponent = b05.prepare_exact(selected["opponent_members"], "相手の3体", game_data)
        payload = {"stage": stage, "gamemasterPath": str(gamemaster), "selected": selected is not None,
                   "handoff": {"schema": "rl-private-3v3-handoff-v1",
                               "ruleset_id": "cp1500-lv50-v1",
                               "own_team": own, "opponent_team": opponent}}
        run = subprocess.run(
            ["node", "--max-old-space-size=128", str(base / "pvpoke_b06_switch_worker.js")],
            cwd=base, input=json.dumps(payload).encode(), capture_output=True,
            timeout=6, check=True, env=child_environment({"PVP_PVPOKE_SOURCE": str(base / "vendor/pvpoke")}),
        )
        result = json.loads(run.stdout)
        if type(result) is not dict or result.get("stage") != stage:
            raise ValueError("Invalid comparison result")
        return result
    except subprocess.TimeoutExpired:
        return {"stage": stage, "status": "uncomputed", "requested_pairs": 4,
                "completed_pairs": 0, "uncomputed_pairs": 4, "choices": [],
                "uncomputed_reasons": {"time_budget": 4}}
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        raise battle.BattleRequestError(503, "Switch comparison is unavailable") from exc
