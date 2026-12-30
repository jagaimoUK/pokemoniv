"""Test-only direct engine environment, offline data and synthetic role contracts."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from pvpoke_battle_service import _json_hash
from pvpoke_data_snapshot import FILES, SEED
from test_battle_service import battle_spec, FIXTURES

SOURCE = Path(__file__).resolve().parents[1] / "vendor/pvpoke"


def setUpModule():
    # Restore the environment at module teardown, including on failure.
    unittest.enterModuleContext(patch.dict(os.environ, PVP_ENGINE="direct",
                                           PVP_PVPOKE_SOURCE=str(SOURCE)))


@contextmanager
def comparison_data(engine, root):
    """Use the full approved snapshot when installed. Clean CI uses tracked inputs offline."""
    with patch.object(engine, "DATA", root / "data"):
        if any((SEED / name).exists() for name in FILES):
            for name, (_, expected) in FILES.items():
                if sha256((SEED / name).read_bytes()).hexdigest() != expected:
                    raise ValueError("unverified snapshot")
            yield engine.game_data()
            return

        sources = {
            "gamemaster.json": (FIXTURES / "strategy_gamemaster.json",
                                "70b35b855df04cb1b4be77ccc60580ec1488acc2d8b51e72075e78b354c39e9d"),
            "Pokemon.js": (SOURCE / "src/js/pokemon/Pokemon.js",
                           "e19eca1f4d383007d0be47523b0c20dfa2483c49f8b50d017b664360beda3f8f"),
        }
        def install_fixture(target, fetch, refresh=False):
            target.mkdir(exist_ok=True)
            for name, (source, expected) in sources.items():
                data = source.read_bytes()
                if sha256(data).hexdigest() != expected:
                    raise ValueError("unverified fixture")
                (target / name).write_bytes(data)

        with patch.object(engine, "install_snapshot", install_fixture):
            yield engine.game_data()


def complete(group):
    for i,row in enumerate(group.values()):
        inputs=battle_spec()["combatants"]
        inputs[0]["ivs"]["attack"]=i
        versions=dict(engine="a"*64,game_data="b"*64)
        row.update(inputs=inputs,min_hp=1,max_spend=1,min_energy=0,source=dict(
            schema="battle-spec-v1",mode="standard",versions=versions,
            calculation_version=_json_hash(list(versions.values())),
            rules=dict(league="great",cp_cap=1500,max_level=50,cup_id="all"),
            policies=dict(attack=["standard"]*2,shield=["standard"]*2,bait=[True]*2)))
    return group
