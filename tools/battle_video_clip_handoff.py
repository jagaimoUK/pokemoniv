"""Bounded local review-window metadata; does not classify, cut or share video."""
import argparse
from bisect import bisect_left
import json
from pathlib import Path

try:
    from .battle_video_review_context import interval
except ImportError:
    from battle_video_review_context import interval

MAX_FEATURES = 30_000
MAX_FLAGS = 128
MAX_CLIPS = 12
PADDING_US = 400_000
MAX_PTS_STEP_US = 100_000
CLIP_FLAGS = {"hp_change", "energy_change", "effect_candidate", "ambiguous_contributors"}
BARRIER_FLAGS = {"switch", "timestamp_gap"}


def _point(value, lo, hi):
    if type(value) is not int or not lo <= value < hi:
        raise ValueError("timestamp outside extraction")
    return value


def _rows(value):
    if type(value) is not list or len(value) > MAX_FEATURES:
        raise ValueError("invalid or oversized feature timeline")
    return value


def review_clips(features, flags=(), *, limit=MAX_CLIPS):
    """Use decoded PTS relative to first video frame; a cue never implies onset."""
    if features.get("schema") != "battle_video_features_v1":
        raise ValueError("unsupported feature report")
    if type(limit) is not int or not 1 <= limit <= MAX_CLIPS:
        raise ValueError("invalid clip limit")
    window = features.get("window_ms")
    lo, hi = (x*1000 for x in interval(window))
    if lo == hi or type(flags) not in (list, tuple) or len(flags) > MAX_FLAGS:
        raise ValueError("invalid extraction window or review flags")
    video = _rows(features["video"])
    if features.get("ambiguous_duplicate_frames_in_window",0):
        return _result("source_time_ambiguous", 0, 0, 0, 0, [])
    if not video:
        return _result("source_unavailable", 0, 0, 0, 0, [])
    barriers, cues, previous = [], [], None
    for row in video:
        t = _point(row["t_us"], lo, hi)
        index = row["frame_index"]
        if type(index) is not int or index < 0:
            raise ValueError("invalid decoded frame")
        if previous is not None:
            if t <= previous[0] or index <= previous[1]:
                raise ValueError("decoded frames are not strictly increasing")
            if index != previous[1]+1 or t-previous[0] > MAX_PTS_STEP_US:
                barriers.append((previous[0], t))
            elif row["visual_candidate"] is True:
                cues.append((t, t, "visual_delta_candidate"))
        previous = (t, index)
    audio = features["audio"]
    if audio["status"] == "present":
        # Accept only previously extracted peaks with a decoded, non-gap RMS
        # block. The first decoded block may lack an in-window predecessor.
        frames = _rows(audio["frames"])
        sound = {_point(r["t_us"], lo, hi):i for i,r in enumerate(frames)}
        if len(sound) != len(frames) or list(sound) != sorted(sound):
            raise ValueError("invalid audio timeline")
        for t in _rows(audio["candidates_t_us"]):
            i = sound.get(_point(t, lo, hi))
            if i is not None and i > 0 and frames[i]["gap_before"] is False:
                cues.append((t, t, "audio_amplitude_candidate"))
    for flag in flags:
        if type(flag) is not dict or set(flag) != {"kind","interval_us"}:
            raise ValueError("invalid review flag")
        a,b = interval(flag["interval_us"])
        if not lo <= a <= b < hi:
            raise ValueError("review flag is outside extraction")
        if flag["kind"] in CLIP_FLAGS:
            cues.append((a,b,flag["kind"]))
        elif flag["kind"] in BARRIER_FLAGS:
            barriers.append((a,b))
        else:
            raise ValueError("unknown review flag")
    # Restrict selection to the known PTS span; never seek beyond the measured
    # portion or straddle a switch/gap. Overlaps don't consume duplicate cards.
    start, stop = video[0]["t_us"], video[-1]["t_us"]
    barriers.sort()
    barrier_starts, max_ends = [], []
    for a,b in barriers:
        barrier_starts.append(a)
        max_ends.append(max(max_ends[-1],b) if max_ends else b)
    seen, eligible, blocked, too_long = set(), [], 0, 0
    unique = sorted(set(cues), key=lambda row: (row[2]!="hp_change", row))
    for a,b,reason in unique:
        if b-a > 700_000 or a < start or b > stop or start==stop:
            too_long += 1
            continue
        low, high = max(start,a-PADDING_US), min(stop,b+PADDING_US)
        j=bisect_left(barrier_starts, high+1)-1
        if j>=0 and max_ends[j]>=low:
            blocked += 1
            continue
        if (low,high) not in seen:
            seen.add((low,high))
            eligible.append((low,high,a,b,reason))
    # An explicitly measured HP-display interval supplied via flags wins
    # over unclassified image/audio changes that would otherwise mask it.
    # Raw feature coincidence/bar alignment must never create this flag.
    # The exact range, transition gates and per-video cap are unchanged.
    selected, suppressed, capped = [], 0, 0
    for low,high,a,b,reason in sorted(eligible, key=lambda row: (row[4]!="hp_change", row)):
        if any(low <= earlier[1] and earlier[0] <= high for earlier in selected):
            suppressed += 1
            continue
        if len(selected)<limit:
            selected.append((low,high,a,b,reason))
        else:
            capped += 1
    clips=[{"id":f"C{i:02}", "window_us":[low,high],
        "witness_interval_us":[a,b], "source":reason, "certainty":"review_candidate_only",
        "actor":None, "move_onset_us":None, "replay_eligible":False}
        for i,(low,high,a,b,reason) in enumerate(sorted(selected),1)]
    return _result("candidates_only", len(unique), blocked, too_long, suppressed, clips, len(eligible), capped)


def _result(status, cues, blocked, span_unavailable, overlap, clips, eligible=0, capped=0):
    return {"schema":"battle_video_clips_review_v1","status":status,"time_origin":"first_video_frame",
        "counts":{"review_cues":cues,"blocked_transition_or_gap":blocked,"span_unavailable":span_unavailable,
                  "eligible_intervals":eligible,"overlap_suppressed":overlap,"clip_limit_suppressed":capped,"clips":len(clips)},
        "clips":clips}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--features", type=Path, required=True)
    p.add_argument("--flags", type=Path)
    p.add_argument("--limit", type=int, default=MAX_CLIPS)
    args = p.parse_args(argv)
    try:
        feature_file = args.features
        flags_file = args.flags
        if feature_file.stat().st_size > 10_000_000 or (flags_file and flags_file.stat().st_size > 64_000):
            raise ValueError
        output = review_clips(json.loads(feature_file.read_text()),
                              json.loads(flags_file.read_text()) if flags_file else (), limit=args.limit)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        p.exit(2,"Invalid local feature or flag report. No clip was written.\n")
    print(json.dumps(output, ensure_ascii=True, separators=(",",":")))


if __name__ == "__main__":
    main()
