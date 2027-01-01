"""Owner-operated offline tournament MCP proof of concept, not a remote service."""
import hashlib
import itertools
import json
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ["TOURNAMENT_ENGINE_DIR"]).resolve()
INPUT = Path(os.environ["TOURNAMENT_ROSTER_FILE"]).resolve()
GM = "51e2fdfa03995046f45c33211d418d24e37f9f971514cf01ce229c5592b1a776"
ENGINE = "314e83dbcafe23d874d53faa360fdd270df2f9f9"
LOCK = json.loads((HERE / "engine-lock.json").read_text())
CACHE_ENV = os.environ.get("TOURNAMENT_RESULT_DIR")
CACHE = Path(CACHE_ENV).resolve() if CACHE_ENV else None
mcp = FastMCP("isolated-tournament-engine")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def roster():
    for rel, expected in LOCK.items():
        if digest((ROOT / rel).read_bytes()) != expected:
            raise ValueError("Pinned engine or GameMaster mismatch")
    if LOCK["gamemaster.json"] != GM:
        raise ValueError("GameMaster lock mismatch")
    if INPUT.stat().st_size > 20000:
        raise ValueError("Roster too large")
    teams = json.loads(INPUT.read_text())
    if set(teams) != {"own", "opp"}:
        raise ValueError("Unexpected roster fields")
    for team in teams.values():
        if len(team) != 6 or len({x["species"] for x in team}) != 6:
            raise ValueError("Six distinct species required")
        for x in team:
            if set(x) != {"species", "cp", "level", "atk", "def", "hp", "fast", "charged1", "charged2"}:
                raise ValueError("Invalid card fields")
            if not re.fullmatch(r"[a-z0-9_]{1,80}", x["species"]):
                raise ValueError("Invalid species")
            if any(not re.fullmatch(r"[A-Z0-9_]{1,80}", x[k]) for k in ("fast", "charged1", "charged2")):
                raise ValueError("Invalid move")
            if x["charged1"] == x["charged2"]:
                raise ValueError("Duplicate charged move")
            if any(type(x[k]) != int or not 0 <= x[k] <= 15 for k in ("atk", "def", "hp")):
                raise ValueError("Invalid IV")
            if type(x["cp"]) != int or not 10 <= x["cp"] <= 1500 or type(x["level"]) not in (int, float) or not 1 <= x["level"] <= 50 or x["level"] * 2 != int(x["level"] * 2):
                raise ValueError("Invalid CP/level")
    return teams


def node(script, payload, timeout=240):
    env = {**os.environ, "PVP_PVPOKE_SOURCE": str(ROOT / "vendor/pvpoke"), "TOURNAMENT_ENGINE_DIR": str(ROOT)}
    # No shell and no caller-controlled path/command. Operator controls the local environment.
    return subprocess.run(["node", str(script)], cwd=ROOT, input=payload, text=True,
                          capture_output=True, check=True, timeout=timeout, env=env).stdout


def cached(teams, operation, conditions, calculate, validate):
    identity = {"schema": 1, "engine": ENGINE, "game_master": GM, "lock": LOCK,
                "adapter": digest(Path(__file__).read_bytes() + (HERE / "scenario_worker.js").read_bytes()),
                "roster": teams, "operation": operation, "conditions": conditions}
    key = digest(canonical(identity))
    destination = None
    if CACHE is not None:
        CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
        if CACHE.stat().st_uid != os.getuid() or CACHE.stat().st_mode & 0o077:
            raise ValueError("Result directory must be restricted to its local owner")
        destination = CACHE / (key + ".json")
        if destination.exists():
            try:
                entry = json.loads(destination.read_text())
                if entry["key"] != key or entry["checksum"] != digest(canonical(entry["data"])):
                    raise ValueError("Cache checksum mismatch")
                validate(entry["data"])
                return {**entry["data"], "mode": "cached_calculation", "calculation_key": key}
            except (ValueError, KeyError, TypeError):
                pass  # Invalid cache is not an eligible result. Recompute.
    data = {"engine": ENGINE, "game_master": GM, **calculate()}
    validate(data)
    if destination is not None:
        entry = {"key": key, "checksum": digest(canonical(data)), "data": data}
        with tempfile.NamedTemporaryFile(mode="wb", dir=CACHE, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(canonical(entry))
                f.flush()
                os.fsync(f.fileno())
                os.replace(tmp, destination)
            finally:
                tmp.unlink(missing_ok=True)
    return {**data, "mode": "new_calculation", "calculation_key": key}


@mcp.tool()
def matchup_matrix() -> dict:
    """All 6x6 single matchups for nine shield conditions, using the local six-card rosters."""
    teams = roster()
    shields = [(a, b) for a in range(3) for b in range(3)]

    def calculate():
        requests = [dict(gamemaster_path=str(ROOT / "gamemaster.json"), gamemaster_sha256=GM,
                         candidates=teams["own"], opponents=teams["opp"], shields=s, cp_cap=1500)
                    for s in shields]
        out = node(ROOT / "pvpoke_node_matrix.js", "\n".join(map(json.dumps, requests)) + "\n")
        matrix = []
        for q, line in zip(requests, out.splitlines(), strict=True):
            x = json.loads(line)
            if not x["ok"]:
                raise ValueError(x["error"])
            matrix.append(dict(shields=list(q["shields"]), ratings=[a["ratings"] for a in x["result"]["candidates"]]))
        return {"matrix": matrix}

    def validate(data):
        matrix = data["matrix"]
        if [tuple(x["shields"]) for x in matrix] != shields or any(
            len(x["ratings"]) != 6 or any(len(row) != 6 or any(
                type(r) not in (int, float) or not 0 <= r <= 1000 for r in row) for row in x["ratings"])
            for x in matrix
        ):
            raise ValueError("Incomplete matrix")

    return cached(teams, "matrix", {"shields": shields, "cp_cap": 1500}, calculate, validate)


@mcp.tool()
def evaluate_selection_scenarios(scope: Literal["observed_only", "other_groups", "all_groups"],
                                 observed_group: list[int], seed: int = 31) -> dict:
    """All 120 own orders against six permutations per requested opponent group with a fixed seed."""
    teams = roster()
    groups = list(itertools.combinations(range(6), 3))
    if len(observed_group) != 3 or tuple(sorted(observed_group)) not in groups:
        raise ValueError("Invalid observed group")
    if not 0 <= seed < 2 ** 32:
        raise ValueError("Invalid seed")
    obs = tuple(sorted(observed_group))
    if scope == "observed_only":
        groups = [obs]
    elif scope == "other_groups":
        groups = [g for g in groups if g != obs]
    own_orders = list(itertools.permutations(range(6), 3))

    def validate(data):
        values = data["groups"]
        if data["seed"] != seed or data["attempts"] != 720 * len(groups) or [tuple(g["group"]) for g in values] != groups:
            raise ValueError("Incomplete scenario groups")
        for group in values:
            orders = list(itertools.permutations(group["group"]))
            if [tuple(o) for o in group["orders"]] != orders or [tuple(a["order"]) for a in group["results"]] != own_orders or any(
                len(a["outcomes"]) != 6 or set(a["outcomes"]) - set("WLD?") for a in group["results"]
            ):
                raise ValueError("Incomplete scenario results")

    def calculate():
        def work(g):
            return json.loads(node(HERE / "scenario_worker.js", json.dumps(dict(**teams, groups=[g], seed=seed))))[0]
        with ThreadPoolExecutor(max_workers=6) as pool:
            values = list(pool.map(work, groups))
        return {"seed": seed, "groups": values, "attempts": 720 * len(values)}

    return cached(teams, "scenarios", {"groups": groups, "seed": seed, "shields": [2, 2],
                   "cpu": "party-public-v2", "initial_energy": 0}, calculate, validate)


if __name__ == "__main__":
    mcp.run(transport="stdio")
