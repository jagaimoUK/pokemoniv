"""Private post-match scenario comparison; never expose the inputs to clients."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

SCHEMA = "team-battle-scenario-plan-v1"
ROOT = Path(__file__).resolve().parent


def analyze_practice_scenarios(handoff, gamemaster, *, seed, own_actions, expected,
                               decision_index, include_had_full_setup=False, budget_ms=2400, practice_cramorant=False,
                               cpu_version=None, public_species=()):
    """Optional trusted coordinator entry point. Disabled unless explicitly selected."""
    if include_had_full_setup is not True:
        return {"schema": SCHEMA, "status": "disabled"}
    if type(budget_ms) is not int or not 1 <= budget_ms <= 4500:
        raise ValueError("Invalid scenario budget")
    unavailable = {"schema": SCHEMA, "status": "unavailable"}
    try:
        payload = json.dumps({
            "handoff": handoff, "gamemasterPath": str(Path(gamemaster).resolve(strict=True)),
            "seed": seed, "ownActions": own_actions, "expected": expected,
            "decisionIndex": decision_index, "includeHadFullSetup": True, "budgetMs": budget_ms,
            "practiceCramorant": practice_cramorant is True,
            **({"cpuVersion": cpu_version, "publicSpecies": public_species} if cpu_version is not None else {}),
        }, allow_nan=False).encode("utf-8")
        if len(payload) > 128 * 1024:
            return unavailable
        env = {key: os.environ[key] for key in ("PATH", "SystemRoot") if key in os.environ}
        env["PVP_PVPOKE_SOURCE"] = str(ROOT / "vendor" / "pvpoke")
        output = subprocess.run(
            ["node", str(ROOT / "pvpoke_team_battle_scenario_plan.js")],
            input=payload, capture_output=True, check=True, cwd=ROOT, env=env,
            timeout=budget_ms / 1000 + 2,
        ).stdout
        if len(output) > 32 * 1024:
            return unavailable
        result = json.loads(output)
        if type(result) is dict and result.get("schema") == SCHEMA:
            return result
    except subprocess.TimeoutExpired:
        return {"schema": SCHEMA, "status": "budget_exhausted"}
    except (OSError, TypeError, ValueError, subprocess.SubprocessError):
        pass
    return unavailable
