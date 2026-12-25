#!/usr/bin/env python3
"""Bounded local, conditional fast-hit counts from annotated battle video windows.

Observations remain read-only. This is an interval solver, not OCR, an exact
replay or a source of training labels. See the CLI help and the PR handoff.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "battle_video_observations_v1"
SCENARIO_SCHEMA = "battle_video_inference_scenario_v1"
RESULT_SCHEMA = "battle_video_inference_v1"
SIDES = ("self", "opponent")
FIELDS = ("self_hp", "opponent_hp", "self_charge_1", "self_charge_2")
WINDOW_KINDS = {"steady", "uncertain"}
ID = re.compile(r"[a-zA-Z0-9_]{1,48}\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")
MAX_WINDOWS = 240
MAX_TURNS = 60
# No automatic evidence promotion: only recognized, non-invalidating flags.
# A gap before an otherwise measured frame does not invalidate its raw samples;
# the separate scenario still supplies time bounds and evidence coverage.
GAP_FLAGS = {"source_pts_gap_candidate", "gap_between_sampled_frames",
             "frame_gap", "timestamp_gap", "sampling_gap"}
NONINVALIDATING_FLAGS = GAP_FLAGS | {"charge_saturated", "self_charge_1_saturated",
                                   "self_charge_2_saturated"}
SAFE_FIELD_FLAGS = {"full_lower_bound_only", "minor_boundary_uncertainty"}


def frame_valid_fields(flags):
    valid = set(FIELDS)
    for flag in flags:
        field, _, reason = flag.partition(":")
        if flag in NONINVALIDATING_FLAGS:
            continue
        if field in FIELDS:
            if reason not in SAFE_FIELD_FLAGS:
                valid.discard(field)
        else:
            # Whole-frame unknown or excluded phase. Keep raw data for audit
            # but do not treat any of it as trustworthy evidence.
            return set()
    return valid


def fail(message):
    raise ValueError(message)


def obj(x, name):
    if not isinstance(x, dict):
        fail(f"{name} must be an object")
    return x


def integer(x, lo, hi, name):
    if type(x) is not int or not lo <= x <= hi:
        fail(f"Invalid {name}")
    return x


def fraction(x, name):
    if type(x) not in (float, int) or not math.isfinite(x) or not 0 <= x <= 1:
        fail(f"Invalid {name}")
    return x


def bracket(x, lo, hi, name):
    if type(x) is int:
        x = [x, x]
    if not isinstance(x, list) or len(x) != 2:
        fail(f"Invalid {name}")
    return [integer(x[0], lo, hi, name), integer(x[1], x[0], hi, name)]


def setup(observations, scenario):
    if obj(observations, "observations").get("schema") != SCHEMA:
        fail("Unsupported observations schema")
    if obj(scenario, "scenario").get("schema") != SCENARIO_SCHEMA:
        fail("Unsupported scenario schema")
    rows = observations.get("frames")
    if not isinstance(rows, list) or not rows or len(rows) > 100000:
        fail("Invalid frames list")
    frames = {}
    last = -1
    for row in rows:
        t = integer(obj(row, "frame").get("t_ms"), 0, 86400000, "t_ms")
        if t < last:
            fail("Frame timestamps must be increasing")
        last = t
        raw = obj(row.get("raw"), "raw")
        flags = row.get("quality_flags", [])
        if not isinstance(flags, list) or any(not isinstance(x, str) or len(x) > 100 for x in flags):
            fail("Invalid quality flags")
        for key in FIELDS:
            if raw.get(key) is not None:
                fraction(raw[key], key)
        if t in frames:
            # Distinct decoded frames can share a PTS or round to the same ms.
            # An annotation cannot select one of them unambiguously.
            frames[t]["valid_fields"] = set()
            if "ambiguous_millisecond_timestamp" not in frames[t]["quality_flags"]:
                frames[t]["quality_flags"].append("ambiguous_millisecond_timestamp")
            continue
        frames[t] = {"t_ms": t, "raw": {k: raw.get(k) for k in FIELDS},
                     "quality_flags": flags[:], "valid_fields":frame_valid_fields(flags)}

    roster = obj(scenario.get("roster"), "roster")
    if set(roster) != set(SIDES):
        fail("Require self and opponent rosters")
    for side in SIDES:
        team = obj(roster[side], side)
        if not 1 <= len(team) <= 6:
            fail("Roster must contain 1–6 hypotheses per side")
        for member, info in team.items():
            if not ID.fullmatch(member) or member in {"constructor", "prototype", "__proto__"}:
                fail("Invalid local combatant ID")
            obj(info, "combatant")
            bracket(info.get("initial_energy", [0, 100]), 0, 100, "initial energy")
            hp = info.get("initial_hp_points", [0, 10000])
            if hp != "full" and "initial_hp_points" in info:
                bracket(hp, 0, 10000, "initial HP")
    windows = scenario.get("windows")
    if not isinstance(windows, list) or not 1 <= len(windows) <= MAX_WINDOWS:
        fail("Require bounded explicit analysis windows")
    prev = -1
    for w in windows:
        obj(w, "window")
        start = integer(w.get("from_ms"), 0, 86400000, "window start")
        end = integer(w.get("to_ms"), start + 1, 86400000, "window end")
        if start < prev or start not in frames or end not in frames:
            fail("Windows must be non-overlapping and reference exact observed timestamps")
        prev = end
        if any(not isinstance(w.get(s), str) or w[s] not in roster[s] for s in SIDES):
            fail("Window refers to an unknown active combatant")
        if w.get("kind") not in WINDOW_KINDS:
            fail("Window kind must be steady or uncertain")
        bracket(w.get("turn_budget"), 0, MAX_TURNS, "turn budget")
        for key in ("stages", "phase"):
            if key in w:
                o = obj(w[key], key)
                if not set(o) <= set(SIDES):
                    fail(f"Invalid {key} side")
                for v in o.values():
                    if key == "phase" and v not in ("ready", "unknown"):
                        fail("phase must be ready or unknown")
                    if key == "stages" and v is not None:
                        if not isinstance(v, list) or len(v) != 2:
                            fail("Provide attack and defense stages")
                        for stage in v:
                            integer(stage, -4, 4, "stat stage")
        if w.get("fainted") not in (None, *SIDES):
            fail("Invalid fainted side")
        if "inactive_gap" in w and type(w["inactive_gap"]) is not bool:
            fail("inactive_gap must be a boolean")
        charge = w.get("after_charge")
        if charge is not None:
            obj(charge, "end charged move")
            if charge.get("side") not in SIDES or not isinstance(charge.get("move_id"), str):
                fail("Invalid end charged move")
            if charge.get("shielded") is not None and type(charge["shielded"]) is not bool:
                fail("shielded must be true, false or null")
            if "charge_fraction" in charge:
                xs = charge["charge_fraction"]
                if not isinstance(xs, list) or len(xs) != 2 or fraction(xs[0], "charge") > fraction(xs[1], "charge"):
                    fail("Invalid charge fraction bounds")
    gm_hash = scenario.get("gamemaster_sha256")
    if gm_hash is not None and (not isinstance(gm_hash, str) or not HASH.fullmatch(gm_hash)):
        fail("Invalid expected GM hash")
    integer(scenario.get("cp_cap", 1500), 10, 10000, "CP cap")
    max_level = scenario.get("max_level", 51)
    if type(max_level) not in (int, float) or not math.isfinite(max_level) or not 1 <= max_level <= 55 or max_level * 2 % 1:
        fail("Invalid level limit")
    fraction(scenario.get("hp_tolerance", .025), "HP tolerance")
    fraction(scenario.get("charge_tolerance", .06), "charge tolerance")
    integer(scenario.get("clock_slack_ms", 500), 0, 1500, "clock slack")
    if "radial_energy_calibrated" in scenario and type(scenario["radial_energy_calibrated"]) is not bool:
        fail("radial_energy_calibrated must be a boolean")
    calibration = obj(observations.get("calibration", {}), "observation calibration")
    excluded = calibration.get("excluded_ranges_ms", [])
    if not isinstance(excluded,list) or len(excluded) > 10000:
        fail("Invalid excluded ranges")
    exclusions = []
    for item in excluded:
        a = integer(obj(item, "excluded range").get("start_ms"), 0, 86400000, "excluded range start")
        b = integer(item.get("end_ms"), a+1, 86400000, "excluded range end")
        exclusions.append((a,b))
    return frames, roster, windows, exclusions


def native_profiles(gm_file, scenario, roster, windows, engine):
    env = {**os.environ, "PVP_PVPOKE_SOURCE": str(engine)}
    req = {"gamemaster": str(gm_file),
           "gamemaster_sha256": scenario.get("gamemaster_sha256"),
           "cp_cap": scenario.get("cp_cap", 1500),
           "max_level": scenario.get("max_level", 51),
           "roster": roster, "windows": windows}
    try:
        proc = subprocess.run(
            ["node", str(ROOT / "tools/battle_video_gm.cjs")], env=env, text=True,
            capture_output=True, input=json.dumps(req, allow_nan=False), timeout=45, check=False)
    except subprocess.TimeoutExpired:
        fail("Pinned GameMaster profile calculation timed out")
    if proc.returncode:
        fail(f"Pinned GameMaster profile calculation failed: {proc.stderr[:300].strip()}")
    return json.loads(proc.stdout)


def bounds_overlap(a, b):
    return max(a[0], b[0]) <= min(a[1], b[1])


def hull(intervals):
    if intervals:
        return [min(x[0] for x in intervals), max(x[1] for x in intervals)]
    return None


def hp_bounds(frame, side, cap, tolerance, use_observation):
    f = frame["raw"][side + "_hp"]
    if not use_observation or side + "_hp" not in frame["valid_fields"] or f is None:
        return [0, cap[1]]
    return [max(0, math.ceil((f - tolerance) * cap[0] - 1e-9)),
            min(cap[1], math.floor((f + tolerance) * cap[1] + 1e-9))]


def energy_bounds(frame, side, row, profile, tolerance, calibrated):
    result = set(range(101))
    found = []
    if side != "self" or not calibrated:
        return result, found
    for i, name in enumerate(row["charged"], 1):
        key = f"self_charge_{i}"
        f = frame["raw"][key]
        if f is None or key not in frame["valid_fields"]:
            continue
        cost = profile["charged"][name]["energy_cost"]
        # The circumference saturates at displayed readiness, not 100 energy.
        lo = max(0, math.ceil((f - tolerance) * cost - 1e-9))
        hi = 100 if f + tolerance >= 1 else min(100, math.floor((f + tolerance) * cost + 1e-9))
        result.intersection_update(range(lo, hi + 1))
        found.append({"field":key,"range":[lo,hi],
                      "lower_bound_only":hi == 100,"move_id":name})
    return result, found


def compact(frame):
    return {"t_ms":frame["t_ms"],"raw":frame["raw"],"quality_flags":frame["quality_flags"],
            "usable_fields":sorted(frame["valid_fields"])}


def infer(observations, scenario, gm_file, engine):
    frames, roster, windows, exclusions = setup(observations, scenario)
    marked_phase = sorted(t for t,frame in frames.items() if any(
        flag.startswith("excluded_phase:") or flag == "gap_across_excluded_phase"
        for flag in frame["quality_flags"]))
    marked_gap = sorted(t for t,frame in frames.items() if GAP_FLAGS.intersection(frame["quality_flags"]))
    gm = native_profiles(gm_file, scenario, roster, windows, engine)
    profiles = gm["profiles"]
    hp_tol = scenario.get("hp_tolerance", .025)
    e_tol = scenario.get("charge_tolerance", .06)
    calibrated = scenario.get("radial_energy_calibrated", False)

    def fresh(side, member, use_assumptions):
        p = profiles[side][member]
        r = roster[side][member]
        energy = bracket(r.get("initial_energy", [0, 100]) if use_assumptions else [0,100], 0,100,"initial energy")
        if use_assumptions and r.get("initial_hp_points") == "full":
            hp = p["hp"][:]
        else:
            hp = bracket(r.get("initial_hp_points", [0,p["hp"][1]]) if use_assumptions else [0,p["hp"][1]],
                         0,p["hp"][1],"initial HP")
        return {"e":{m:set(range(energy[0],energy[1]+1)) for m in p["fast"]}, "hp":hp}

    state = {s:{m:fresh(s,m,True) for m in roster[s]} for s in SIDES}
    reports = []
    previous_end = None
    previous_active = {}
    for w, damage in zip(windows, gm["windows"], strict=True):
        start, end = frames[w["from_ms"]], frames[w["to_ms"]]
        annotated_steady = w["kind"] == "steady"
        has_gap = previous_end is not None and previous_end != start["t_ms"] and not w.get("inactive_gap", False)
        switched = previous_end == start["t_ms"] and any(previous_active.get(s) != w[s] for s in SIDES)
        previous_active = {s:w[s] for s in SIDES}
        if has_gap:
            state = {s:{m:fresh(s,m,False) for m in roster[s]} for s in SIDES}
        previous_end = end["t_ms"]
        turn_min, turn_max = bracket(w["turn_budget"], 0,MAX_TURNS,"turn budget")
        dt = end["t_ms"] - start["t_ms"]
        slack = scenario.get("clock_slack_ms", 500)
        wall_limit = math.ceil((dt + slack) / 500)
        clock_conflict = turn_min > wall_limit
        turn_max = min(turn_max, wall_limit)
        # Excluded phases can be skipped by the sampler. Use its calibration
        # ranges and flags, not only the two chosen endpoint frames.
        cut = bisect_right(marked_phase, start["t_ms"] - 1)
        crosses_phase = (cut < len(marked_phase) and marked_phase[cut] <= end["t_ms"]) or any(
            start["t_ms"] < z and a < end["t_ms"] for a,z in exclusions)
        gap_at = bisect_right(marked_gap, start["t_ms"])
        gap_within = gap_at < len(marked_gap) and marked_gap[gap_at] <= end["t_ms"]
        special = any(profiles[s][w[s]]["special"] for s in SIDES)
        steady = annotated_steady and not special and not crosses_phase
        diagnostics = []
        if clock_conflict:
            diagnostics.append("turn_budget_exceeds_elapsed_video_time")
        if crosses_phase:
            diagnostics.append("excluded_phase_crossing_no_continuity")
        if gap_within:
            diagnostics.append("video_frame_gap_annotated_turn_bound_only")
        if switched:
            diagnostics.append("switch_boundary_start_observation_not_reused")
        if not annotated_steady:
            diagnostics.append("uncertain_phase_no_continuity")
        if special:
            diagnostics.append("unsupported_dynamic_or_mega_form")
        if has_gap:
            diagnostics.append("unannotated_gap_state_reset")
        if set(FIELDS) != start["valid_fields"] or set(FIELDS) != end["valid_fields"]:
            diagnostics.append("quality_flag_observation_excluded")
        if any(v is None for f in (start,end) for v in f["raw"].values()):
            diagnostics.append("missing_raw_measurement")
        if not calibrated:
            diagnostics.append("gauge_to_energy_uncalibrated")
        charge = w.get("after_charge")
        pre = {}
        end_energy = {}
        end_hp = {}
        gauge_evidence = {}
        for side in SIDES:
            member, pf = w[side], profiles[side][w[side]]
            new = state[side][member] if steady else fresh(side,member,False)
            st_energy, e0 = energy_bounds(start,side,roster[side][member],pf,e_tol,calibrated and steady and not switched)
            en_energy, e1 = energy_bounds(end,side,roster[side][member],pf,e_tol,calibrated and steady)
            st_hp = hp_bounds(start,side,pf["hp"],hp_tol,steady and not switched)
            en_hp = hp_bounds(end,side,pf["hp"],hp_tol,steady)
            eanchor = [0,0] if w.get("fainted") == side else [1,pf["hp"][1]]
            if not steady:
                eanchor = [0,pf["hp"][1]]
            pre[side] = {"e":{m:ps & st_energy for m,ps in new["e"].items()},
                         "hp":[max(st_hp[0], new["hp"][0], 1 if steady else 0),min(st_hp[1],new["hp"][1])]}
            end_energy[side] = en_energy
            end_hp[side] = [max(en_hp[0],eanchor[0]),min(en_hp[1],eanchor[1])]
            gauge_evidence[side] = {"start":e0,"end":e1}

        by_side = {}
        for side, target in (("self","opponent"),("opponent","self")):
            member = w[side]
            profile = profiles[side][member]
            hit = charge if charge and charge["side"] == side else None
            cost = profile["charged"][hit["move_id"]]["energy_cost"] if hit else 0
            hypotheses = {}
            next_e = {}
            target_post_hp = []
            report_energy = set()
            can_damage_test = steady
            for f, data in profile["fast"].items():
                turns, gain = data["turns"], data["energy_gain"]
                upper = (turn_max if not steady else
                         (turn_max // turns if w.get("phase",{}).get(side) == "ready"
                          else (turn_max + turns - 1) // turns))
                possible = []
                energies = set()
                for count in range(0 if clock_conflict else upper + 1):
                    # Count landed hits only: queued/started but cancelled is
                    # never asserted. Excess energy is clipped before spend.
                    potentials = {min(100, e + count * gain) - cost
                                  for e in pre[side]["e"][f] if min(100,e + count*gain) >= cost}
                    if not steady and hit is None:
                        potentials = set(range(101))
                    potentials &= end_energy[side]
                    if not potentials:
                        continue
                    after = end_hp[target][:]
                    before = pre[target]["hp"]
                    if before[0] > before[1] or after[0] > after[1]:
                        continue
                    fast = damage[side]["fast"][f]
                    charge_damage = damage[side]["charged"] if hit else [0,0]
                    can_damage_test = steady and fast is not None and charge_damage is not None
                    if steady and hit and damage[side].get("buffs_after_charge"):
                        diagnostics.append("charge_buff_transition_requires_next_window_stages")
                    if can_damage_test:
                        low = fast[0] * count + charge_damage[0]
                        high = fast[1] * count + charge_damage[1]
                        provisional = [max(0, before[0] - high),max(0,before[1] - low)]
                        if not bounds_overlap(provisional, after):
                            continue
                        after = [max(provisional[0],after[0]),min(provisional[1],after[1])]
                        # An end charged move requires a live defender after
                        # all inferred fast hits. Charge skipping due to faint
                        # may not be counted as a resolved charged attack.
                        if hit and before[1] - fast[0]*count <= 0:
                            continue
                    possible.append(count)
                    energies.update(potentials)
                    target_post_hp.append(after)
                if possible:
                    hypotheses[f] = {"landed_hits":possible,"energy_after_range":[min(energies),max(energies)],
                                     "turns_per_move":turns, "energy_gain":gain,
                                     "damage_per_hit":fast if steady else None}
                next_e[f] = energies
                report_energy.update(energies)
            counts = sorted({n for x in hypotheses.values() for n in x["landed_hits"]})
            by_side[side] = {"combatant":member,"candidate_counts":counts,
                             "count_range":[counts[0],counts[-1]] if counts else None,
                             "move_hypotheses":hypotheses,
                             "energy_cost_at_end":cost if hit else None,
                             "energy_after_range":[min(report_energy),max(report_energy)] if report_energy else None,
                             "opponent_hp_after_range":hull(target_post_hp),
                             "gauge_evidence":gauge_evidence[side],
                             "inference_basis":["integer_energy_cap_then_spend", "annotated_turn_upper_bound"] +
                               (["pvpoke_hp_damage_envelope"] if can_damage_test else []),
                             "_next_e":next_e}
        contradiction = clock_conflict or any(not by_side[s]["candidate_counts"] for s in SIDES)
        if contradiction:
            diagnostics.append("no_compatible_candidates_check_annotations_and_measurement")
            for side in SIDES:
                state[side][w[side]] = fresh(side,w[side],False)
        for side, target in (("self","opponent"),("opponent","self")):
            next_e = by_side[side].pop("_next_e")
            if not contradiction:
                state[side][w[side]]["e"] = next_e
                state[target][w[target]]["hp"] = by_side[side]["opponent_hp_after_range"]
            enemy_fainted = w.get("fainted") is not None
            by_side[side]["status"] = ("contradiction" if not by_side[side]["candidate_counts"] else
                "conditional_unique" if steady and not gap_within and not enemy_fainted and not contradiction and len(by_side[side]["candidate_counts"]) == 1
                else "unresolved")
        reports.append({"from_ms":start["t_ms"],"to_ms":end["t_ms"],
                        "observations":[compact(start),compact(end)],
                        "elapsed_ms":dt,"turn_budget_after_wall_time_bound":[turn_min,turn_max] if not clock_conflict else None,
                        "inference":by_side,"after_charge_annotation":charge,
                        "fainted_annotation":w.get("fainted"),"diagnostics":sorted(set(diagnostics))})
    return {"schema":RESULT_SCHEMA,"gamemaster_sha256":gm["version"],
            "source_identity":observations.get("source_identity"),
            "gamemaster_timestamp":gm["gm_timestamp"],"engine_sources":gm["engine_sources"],
            "declared_gamemaster_verified":scenario.get("gamemaster_sha256") is not None,
            "analysis_type":"offline_conditional_intervals_not_replay",
            "eligible_for_automatic_training":False,"profiles":profiles,"windows":reports}


def read_json(path, size):
    with open(path, "rb") as f:
        data = f.read(size + 1)
    if len(data) > size:
        fail("Input exceeds size limit")
    return json.loads(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    parser.add_argument("scenario", type=Path)
    parser.add_argument("--gm", required=True, type=Path, help="Local pinned GameMaster JSON")
    parser.add_argument("--engine", type=Path, default=ROOT / "vendor/pvpoke")
    parser.add_argument("--output", type=Path, help="New JSON file; never overwrites an existing file")
    args = parser.parse_args(argv)
    try:
        report = infer(read_json(args.observations, 64 << 20), read_json(args.scenario, 256 << 10),
                       args.gm.resolve(), args.engine.resolve())
        serialized = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as handle:
                handle.write(serialized)
        else:
            sys.stdout.write(serialized)
        return 0
    except (ValueError, KeyError, TypeError, OSError) as e:
        print("Cannot infer fast hits:", e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
