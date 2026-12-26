"""Synthetic offline integration smoke: no account data, network or app writes."""
import asyncio
import json
import math
import os
import re
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ["TOURNAMENT_ENGINE_DIR"]).resolve()


def synthetic_roster():
    gm = json.loads((ROOT / "gamemaster.json").read_text())
    pokemon = {p["speciesId"]: p for p in gm["pokemon"]}
    source = (ROOT / "vendor/pvpoke/src/js/pokemon/Pokemon.js").read_text()
    cpms = json.loads(re.search(r"var cpms = (\[.*?\]);", source).group(1))
    def card(sid):
        p = pokemon[sid]
        level = 20
        stats = p["baseStats"]
        cpm = cpms[(level - 1) * 2]
        cp = max(10, math.floor((stats["atk"] + 10) * math.sqrt(stats["def"] + 10)
                                 * math.sqrt(stats["hp"] + 10) * cpm ** 2 / 10))
        return {"species": sid, "cp": cp, "level": level, "atk": 10, "def": 10, "hp": 10,
                "fast": p["fastMoves"][0], "charged1": p["chargedMoves"][0], "charged2": p["chargedMoves"][1]}
    return {"own": list(map(card, ["bulbasaur", "charmander", "squirtle", "pidgeotto", "rattata", "spearow"])),
            "opp": list(map(card, ["ivysaur", "charmeleon", "wartortle", "raticate", "gloom", "parasect"]))}


async def run():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        roster = tmp / "synthetic.json"
        roster.write_text(json.dumps(synthetic_roster()))
        cache = tmp / "results"

        async def check(expected_mode):
            env = {**os.environ, "TOURNAMENT_ENGINE_DIR": str(ROOT), "TOURNAMENT_ROSTER_FILE": str(roster),
                   "TOURNAMENT_RESULT_DIR": str(cache)}
            params = StdioServerParameters(command=sys.executable, args=[str(HERE / "tournament_engine_mcp.py")], env=env)
            async with stdio_client(params) as (r, w):
                async with ClientSession(r, w, read_timeout_seconds=timedelta(seconds=300)) as s:
                    await s.initialize()
                    assert {x.name for x in (await s.list_tools()).tools} == {"matchup_matrix", "evaluate_selection_scenarios"}
                    async def call(name, args):
                        res = await s.call_tool(name, args, read_timeout_seconds=timedelta(seconds=300))
                        assert not res.isError, res.content
                        data = res.structuredContent or json.loads(res.content[0].text)
                        assert data["mode"] == expected_mode, data["mode"]
                        return data
                    m = await call("matchup_matrix", {})
                    assert len(m["matrix"]) == 9 and all(len(x["ratings"]) == 6 for x in m["matrix"])
                    g = await call("evaluate_selection_scenarios", {"scope": "observed_only", "observed_group": [0, 1, 2], "seed": 31})
                    assert g["attempts"] == 720 and len(g["groups"][0]["results"]) == 120
                    bad = await s.call_tool("evaluate_selection_scenarios", {"scope": "observed_only", "observed_group": [0, 0, 2]})
                    assert bad.isError
                    return m, g

        a = await check("new_calculation")
        b = await check("cached_calculation")
        for x, y in zip(a, b):
            assert {k: v for k, v in x.items() if k != "mode"} == {k: v for k, v in y.items() if k != "mode"}
        assert len(list(cache.glob("*.json"))) == 2
        assert all(not (p.stat().st_mode & 0o077) for p in cache.glob("*.json"))
        # A different input must not reuse the previous key. Swap own card order.
        changed = synthetic_roster()
        changed["own"][0], changed["own"][1] = changed["own"][1], changed["own"][0]
        roster.write_text(json.dumps(changed))
        c = await check("new_calculation")
        assert all(x["calculation_key"] != y["calculation_key"] for x, y in zip(a, c))
        print("PASS: MCP actual engine 324-cell matrix + 720 battles; restart cache reuse; changed roster recomputes; invalid group rejected")


if __name__ == "__main__":
    asyncio.run(run())
