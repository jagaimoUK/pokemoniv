"""Build a compact, private, versioned timeline from the offline observation file."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import secrets
import sys

import battle_video_infer as solver

sys.path.insert(0, str(solver.ROOT))
from pvpoke_battle_video_review import SCHEMA, validate, check


def build(data, scenario=None, gm=None, annotations=None, practice=None):
    check(data["schema"] == solver.SCHEMA)
    ref, video = data["source_identity"], data["video"]
    base = Fraction(video["time_base"])
    origin = video["first_video_pts"]
    clip = data["options"]["start_ms"] * 1000
    check(ref["measurement_time_reference"] == "first_video_frame")
    check(ref["first_video_pts_us"] == round(origin * base * 1_000_000))
    check(solver.HASH.fullmatch(ref["sha256"]))
    rows = data["frames"]
    index = {}
    previous = -1
    for i, row in enumerate(rows):
        elapsed = round((row["pts"]-origin) * base * 1_000_000)
        check(row["t_us"] == elapsed and row["t_ms"] == round((row["pts"]-origin)*base*1000))
        check(elapsed > previous and row["t_ms"] not in index)
        index[row["t_ms"]] = i
        previous = elapsed
    required = {0, len(rows)-1}
    events = []
    if annotations is not None:
        check(annotations["source_identity"] == ref)
        by_pts = {r["pts"]: i for i, r in enumerate(rows)}
        for pts, side, action in annotations["events"]:
            i = by_pts[pts]
            required.add(i)
            events.append([i, side, action])
    result = None
    engine = None
    if scenario is not None:
        if "source_identity" in scenario:
            check(scenario["source_identity"] == ref)
        result = solver.infer(data, scenario, gm, solver.ROOT/"vendor"/"pvpoke")
        sources = json.dumps(result["engine_sources"], sort_keys=True).encode()
        engine = [result["gamemaster_sha256"], sha256(sources).hexdigest(),
                  result["declared_gamemaster_verified"]]
        for window in result["windows"]:
            required.update(index[window[s]] for s in ("from_ms", "to_ms"))
    check(len(required) <= 260)
    keep = set(required)
    # Uniformly sample the rest for the phone. Never drop engine endpoints or labelled events.
    budget = 260-len(keep)
    for j in range(budget):
        keep.add(j*len(rows)//budget)
    if len(rows) <= 260:
        keep.update(range(len(rows)))
    points = []
    mapping = {}
    prior = -1
    for i in sorted(keep):
        row = rows[i]
        mapping[i] = len(points)
        values = [row["raw"][s] for s in solver.FIELDS[:2]]
        values.extend(row.get("field_quality", {}).get(s, {}).get("display_depth_fraction")
                      for s in solver.FIELDS[2:])
        flags = {f for r in rows[prior+1:i+1] for f in r["quality_flags"]}
        flag = ("excluded" if row.get("phase") else "gap" if flags & (solver.GAP_FLAGS | {"gap_across_excluded_phase"}) or
                any(f.startswith("excluded_phase:") for f in flags) else "partial" if None in values else "ok")
        points.append([row["frame_index"], row["pts"], row["t_us"]-clip,
                       *(None if v is None else round(1000*solver.fraction(v, "HUD")) for v in values), flag])
        prior = i
    windows = []
    for window in result["windows"] if result else []:
        def side(s):
            item = window["inference"][s]
            return [item["status"], item["candidate_counts"], item["energy_after_range"],
                    [[name, v["turns_per_move"], v["energy_gain"], v["damage_per_hit"]]
                     for name, v in item["move_hypotheses"].items()]]
        windows.append([mapping[index[window["from_ms"]]], mapping[index[window["to_ms"]]],
                        window["turn_budget_after_wall_time_bound"], side("self"), side("opponent")])
    salt = secrets.token_hex(16)
    asset = salt + sha256((salt + ref["sha256"]).encode("ascii")).hexdigest()[:32]
    doc = dict(schema=SCHEMA, asset=asset, clock=[base.numerator, base.denominator, origin, clip],
               method="portrait" if data["methods"]["raw"] == "portrait_v1" else "profile",
               points=points, windows=windows, events=[[mapping[i], s, k] for i, s, k in events],
               engine=engine, sampled=len(keep) < len(rows) or data["options"].get("sample_fps") is not None)
    validate(doc)
    if practice is not None:
        from battle_video_practice import simulate
        check(result is not None)
        simulate({**practice, "scenario":scenario}, result, gm, doc)
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    parser.add_argument("--scenario", type=Path)
    parser.add_argument("--gm", type=Path)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--practice", type=Path, help="explicit 1v1 HP, energy and shields at a window end")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if bool(args.scenario) != bool(args.gm):
        parser.error("supply both --scenario and --gm, or neither")
    try:
        doc = build(solver.read_json(args.observations, 64_000_000),
                    solver.read_json(args.scenario, 1_000_000) if args.scenario else None, args.gm,
                    solver.read_json(args.annotations, 100_000) if args.annotations else None,
                    solver.read_json(args.practice, 100_000) if args.practice else None)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(doc, stream, separators=(",", ":"), allow_nan=False)
    except (ValueError, OSError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
        parser.error(f"Check source, timestamps, engine and clip size ({type(exc).__name__})")


if __name__ == "__main__":
    main()
