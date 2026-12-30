"""Complete synthetic contracts for pure ranking tests, separate from real-client checks."""
from pvpoke_battle_service import _json_hash
from test_battle_service import battle_spec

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
