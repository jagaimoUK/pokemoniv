"""Compare two shield policies from a declared conditional 1v1 starting state."""
from hashlib import sha256
import json
import os
import subprocess

from battle_video_infer import ROOT, SIDES


def require(ok):
    if not ok:
        raise ValueError("unsupported or incompatible practice assumptions")


def simulate(spec, result, gm, review):
    from pvpoke_battle_video_review import validate
    require(spec["source_identity"] == result["source_identity"])
    w = next((i for i, p in enumerate(review["points"]) if p[1] == spec["end_pts"]), None)
    k = next((i for i, r in enumerate(review["windows"]) if r[1] == w), None)
    require(k is not None)
    solved = result["windows"][k]
    assumptions = spec["initial"]
    source = spec["scenario"]
    window = source["windows"][k]
    require(not solved["after_charge_annotation"] and not solved["fainted_annotation"])
    require(window["kind"] == "steady" and source.get("cp_cap", 1500) == 1500)
    request = dict(gamemaster_path=str(gm.resolve()), initial=[], shields=[],
                   opponent_attack_rule="charge_if_ready", opponent_shield_rule="always")
    sides = []
    for s, other in zip(SIDES, reversed(SIDES)):
        inference = solved["inference"][s]
        member = window[s]
        row = source["roster"][s][member]
        profile = result["profiles"][s][member]
        require(inference["status"] == "conditional_unique" and profile["iv_level_combinations"] == 1)
        require(window.get("stages", {}).get(s) == [0, 0] and not profile["special"])
        require(len(row["charged"]) == 2 and list(inference["move_hypotheses"]) == [row["fast"]])
        hp, energy, shields = (assumptions[s][key] for key in ("hp","energy","shields"))
        require(all(type(n) is int for n in (hp,energy,shields)) and 0 <= shields <= 2)
        require(s != "self" or shields == 1)
        lo, hi = solved["inference"][other]["opponent_hp_after_range"]
        require(0 < hp <= hi and hp >= lo)
        lo, hi = inference["energy_after_range"]
        require(lo <= energy <= hi)
        ivs = row["ivs"]
        request[s] = {"species":row["species"], "fast":row["fast"],
                      "charged1":row["charged"][0], "charged2":row["charged"][1],
                      "atk":ivs["attack"], "def":ivs["defense"], "hp":ivs["hp"],
                      "level":row["level"], "cp":row["cp"]}
        request["initial"].append({"hp_points":hp, "energy_points":energy})
        request["shields"].append(shields)
        sides.append([row["species"], row["fast"], *row["charged"], row["cp"], hp, energy, shields,
                      ivs["attack"], ivs["defense"], ivs["hp"], int(row["level"]*2), profile["hp"][1]])
        if s == "self":
            costs = [{"move_id":m, "energy_cost":profile["charged"][m]["energy_cost"]} for m in row["charged"]]
    runner = ROOT/"pvpoke_observed_native_runner.js"
    digest = sha256()
    for path in [runner, ROOT/"pvpoke_node_matrix.js", ROOT/"pvpoke_battle_policy.js",
                 ROOT/"pvpoke_minior_strategy.js"]:
        digest.update(sha256(path.read_bytes()).digest())
    choices = []
    for rule in ("first_announcement", "never"):
        require(sha256(gm.read_bytes()).hexdigest() == result["gamemaster_sha256"])
        request["policy"] = dict(own_charged_moves=costs, energy_reserve=0, shield_rule=rule)
        try:
            proc = subprocess.run(["node", str(runner)], text=True, capture_output=True, timeout=25,
                                  env={**os.environ, "PVP_PVPOKE_SOURCE": str(ROOT/"vendor"/"pvpoke")},
                                  input=json.dumps(request, allow_nan=False))
        except subprocess.TimeoutExpired:
            raise ValueError("practice timed out") from None
        require(proc.returncode == 0)
        r = json.loads(proc.stdout)
        require(r["status"] == "counterfactual_only")
        require(r["native_cmp_audit"]["equal_stat_turns_with_no_priority_claim"] == 0)
        use = next((p["turn"] for p in r["self_shield_audit"] if p["used"]), None)
        choices.append([r["outcome"],r["turns"],use])
    require(choices[0][2] is not None)
    review["practice"] = [w, *sides, choices, digest.hexdigest()]
    validate(review)
