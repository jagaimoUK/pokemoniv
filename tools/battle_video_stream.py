"""Split an authorized, measured local stream by reviewed boundaries, without fetching media."""
import argparse
from fractions import Fraction
import json
from pathlib import Path

from battle_video_review import build, check
from battle_video_infer import read_json


def split(data, plan):
    check(plan["schema"] == "battle_video_segments_v1" and plan["local_processing_permitted"] is True)
    check(plan["source_identity"] == data["source_identity"])
    ranges = plan["segments"]
    check(type(ranges) is list and 1 <= len(ranges) <= 100)
    rows = data["frames"]
    clock = Fraction(data["video"]["time_base"])*1000
    origin = data["video"]["first_video_pts"]
    times = [(r["pts"]-origin)*clock for r in rows]
    cursor = data["options"]["start_ms"]
    end = data["options"]["end_ms"]
    check(end is not None and times and cursor <= times[0] <= times[-1] < end)
    offset = 0
    segments, games = [], []
    for kind, a, b in ranges:
        check(kind in ("match", "non_battle", "unknown"))
        check(type(a) is int and type(b) is int and cursor == a < b <= end)
        start = offset
        while offset < len(times) and times[offset] < b:
            offset += 1
        cursor = b
        summary = dict(kind=kind, source_window_ms=[a,b], sampled_frames=offset-start)
        if kind == "match":
            check(start < offset)
            part = dict(data, frames=rows[start:offset], options=dict(data["options"],start_ms=a,end_ms=b))
            review = build(part)
            name = f"game-{len(games)+1:02d}.json"
            games.append((name, review))
            summary.update(review=name, first_pts=rows[start]["pts"], last_pts=rows[offset-1]["pts"],
                           first_clip_us=review["points"][0][2], last_clip_us=review["points"][-1][2])
        segments.append(summary)
    check(games and cursor == end and offset == len(rows))
    return dict(schema="battle_video_stream_review_v1", boundary_source="manual", segments=segments), games


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        index, games = split(read_json(args.observations, 128_000_000), read_json(args.plan, 100_000))
        args.output_dir.mkdir(mode=0o700)
        for filename, report in [*games, ("index.json",index)]:
            with (args.output_dir/filename).open("x") as f:
                json.dump(report,f,allow_nan=False,separators=(",",":"))
    except (OSError, ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
        parser.error("Check permission, source, ranges and new output folder: "+type(exc).__name__)


if __name__ == "__main__":
    main()
