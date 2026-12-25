"""Split authorized offline measurements into reviewable games without a network fetch."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess

from battle_video_review import build, check, check_export_size, ReviewCapacityError, validate
from battle_video_infer import read_json, fraction, GAP_FLAGS, ROOT, SCHEMA
from pvpoke_child_env import child_environment

DETECTOR = ROOT / "pvpoke_battle_video_stream.js"


def automatic(data, end_us):
    """Run the same bounded segmenter used by the browser on actual timestamps."""
    samples = []
    def hp(value):
        return None if value is None else round(1000*fraction(value,"HP"))
    for row in data["frames"]:
        flags = set(row["quality_flags"])
        broken = bool(flags & (GAP_FLAGS | {"gap_across_excluded_phase"}) or row.get("phase"))
        samples.append([row["t_us"], hp(row["raw"]["self_hp"]), hp(row["raw"]["opponent_hp"]), broken])
    check(0 < len(samples) <= 250000)
    payload = dict(samples=samples, start=data["options"]["start_ms"]*1000, end=end_us)
    child = subprocess.run(["node",str(DETECTOR)],input=json.dumps(payload,allow_nan=False).encode(),
                           stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10,check=True,
                           cwd=ROOT,env=child_environment({}))
    return json.loads(child.stdout)


def split(data, plan, *, auto=False, gm=None, v2=False):
    check(plan["schema"] == "battle_video_segments_v1" and plan["local_processing_permitted"] is True)
    check(plan["source_identity"] == data["source_identity"] and data["schema"]==SCHEMA)
    shift = plan.get("source_offset_ms",0)
    check(type(shift) is int and 0 <= shift < 86400000)
    rows = data["frames"]
    clock = Fraction(data["video"]["time_base"])*1_000_000
    origin = data["video"]["first_video_pts"]
    times = [round((r["pts"]-origin)*clock) for r in rows]
    def ms(value):
        check(type(value) is int)
        return 1000*value
    shift = ms(shift)
    cursor = ms(data["options"]["start_ms"])
    end_ms = data["options"]["end_ms"]
    end = (round(Fraction(data["video"]["duration_s"])*1_000_000)
           if auto and end_ms is None else ms(end_ms))
    check(0<=cursor<end<=86_400_000_000-shift)
    check(times and cursor <= times[0] <= times[-1] < end)
    check(all(type(row["t_us"]) is int and row["t_us"]==t and (not i or t>times[i-1])
              for i,(row,t) in enumerate(zip(rows,times))))
    check(not auto or "segments" not in plan)
    if auto:
        ranges = automatic(data,end)
    else:
        check(type(plan["segments"]) is list)
        ranges = [[kind,ms(a),ms(b)] for kind,a,b in plan["segments"]]
    check(type(ranges) is list and 1 <= len(ranges) <= 100)
    # Do not move an opening frame into the previous range by rounding the
    # detector's clock to milliseconds. Keep existing aligned exports unchanged.
    precise = any(a%1000 or b%1000 for _,a,b in ranges)
    unit,scale = ("us",1) if precise else ("ms",1000)
    options = plan.get("match_inputs",[])
    check(type(options) is list and (not options or len(options)==sum(k=="match" for k,_,_ in ranges)))
    boundary = "auto" if auto else "manual"
    offset = 0
    segments, games = [], []
    for kind, a, b in ranges:
        check(kind in ("match", "non_battle", "unknown"))
        check(type(a) is int and type(b) is int and cursor == a < b <= end)
        start = offset
        while offset < len(times) and times[offset] < b:
            offset += 1
        cursor = b
        summary = {"kind":kind, "sampled_frames":offset-start,
                   "source_window_"+unit:[(a+shift)//scale,(b+shift)//scale],
                   "file_window_"+unit:[a//scale,b//scale]}
        if kind == "match":
            check(start < offset)
            part = dict(data, frames=rows[start:offset],
                        options=dict(data["options"],start_ms=a//1000,end_ms=(b+999)//1000))
            inputs = options[len(games)] if options else {}
            window = "window_"+unit
            check(type(inputs) is dict and not inputs.keys()-{window,"scenario","annotations","practice","team"})
            if inputs:
                check(inputs.get(window)==summary["file_"+window] and all(type(v) is int for v in inputs[window]))
                for key,value in inputs.items():
                    if key != window:
                        check(type(value) is dict and value.get("source_identity")==data["source_identity"])
                if any(k in inputs for k in ("scenario","team","practice")):
                    check(gm is not None)
            review = build(part,gm=gm,clip_us=a,v2=v2,**{k:v for k,v in inputs.items() if k!=window})
            # One export uses one salted binding. Equal time bases alone do
            # not establish that two clips originated in the same file.
            if games:
                review["asset"] = games[0][1]["asset"]
            review["stream"] = dict(schema="battle_video_stream_position_v1", boundary=boundary,
                                    offset_us=shift, end_us=b)
            try:
                validate(review)
            except ValueError:
                check_export_size(review)
                raise
            name = f"game-{len(games)+1:02d}.json"
            games.append((name, review))
            summary.update(review=name, first_pts=rows[start]["pts"], last_pts=rows[offset-1]["pts"],
                           first_clip_us=review["points"][0][2], last_clip_us=review["points"][-1][2])
        segments.append(summary)
    check((games or auto) and cursor == end and offset == len(rows))
    schema = "battle_video_stream_review_us_v1" if precise else "battle_video_stream_review_v1"
    return dict(schema=schema, boundary_source=boundary, segments=segments), games


def playlist(index,games):
    precise = index["schema"]=="battle_video_stream_review_us_v1"
    field = "source_window_us" if precise else "source_window_ms"
    return dict(schema="battle_video_playlist_us_v1" if precise else "battle_video_playlist_v1",
                segments=[[item["kind"],*item[field]] for item in index["segments"]],
                reviews=[report for _,report in games])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--auto", action="store_true", help="suggest ranges from visible HP changes")
    parser.add_argument("--gm", type=Path, help="pinned local game data for optional per-game hypotheses")
    parser.add_argument("--v2", action="store_true", help="keep every measured point in each v2 review")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        index, games = split(read_json(args.observations, 128_000_000), read_json(args.plan, 2_000_000),
                             auto=args.auto,gm=args.gm,v2=args.v2)
        args.output_dir.mkdir(mode=0o700)
        for filename, report in [*games, ("index.json",index), ("playlist.json",playlist(index,games))]:
            with (args.output_dir/filename).open("x") as f:
                json.dump(report,f,allow_nan=False,separators=(",",":"))
    except ReviewCapacityError as exc:
        parser.error(str(exc))
    except (OSError, ValueError, KeyError, IndexError, TypeError, ArithmeticError, subprocess.SubprocessError) as exc:
        parser.error("Check permission, source, ranges and new output folder: "+type(exc).__name__)


if __name__ == "__main__":
    main()
