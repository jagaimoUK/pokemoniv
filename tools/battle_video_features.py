#!/usr/bin/env python3
"""Offline, local-only feature candidates from a bounded video interval."""
from __future__ import annotations

import argparse
from hashlib import file_digest
from array import array
from bisect import bisect_left, bisect_right
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

if __package__:
    from .battle_video_infer import GAP_FLAGS, frame_valid_fields
else:
    from battle_video_infer import GAP_FLAGS, frame_valid_fields

SCHEMA = "battle_video_features_v1"
SIDE = 32  # can retain original pixels separately; these are only coarse change cues
MAX_WINDOW_MS = 120_000
MAX_FRAMES = 18_000
MAX_EXPORT_FRAMES = 1_800
COINCIDENCE_US = 150_000
PORTABLE_TOOLS = {"ffmpeg", "ffprobe"}


def run(tool, source, before, after):
    assert tool in PORTABLE_TOOLS
    command = [tool, *before, "-protocol_whitelist", "file,pipe", "-f", "mov", "-i", str(source), *after]
    return subprocess.run(command, capture_output=True, check=True, timeout=120)


def to_us(value):
    return int((Decimal(value) * 1_000_000).to_integral_value(rounding=ROUND_HALF_UP))


def probe(source, *args):
    return json.loads(run("ffprobe", source, ["-v", "error"], ["-of", "json", *args]).stdout)


def source_signature(source):
    stat = source.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def get_video_window(source, start_us, end_us):
    pts = probe(source, "-select_streams", "v:0", "-show_frames", "-show_entries",
                "frame=best_effort_timestamp_time")
    frames = pts.get("frames", [])
    if not frames or "best_effort_timestamp_time" not in frames[0]:
        raise ValueError("first video frame has no presentation timestamp")
    origin_us = to_us(frames[0]["best_effort_timestamp_time"])
    relative = [(i, to_us(f["best_effort_timestamp_time"]) - origin_us)
                for i, f in enumerate(frames) if "best_effort_timestamp_time" in f]
    if any(b[1] < a[1] for a, b in zip(relative, relative[1:])):
        raise ValueError("backward video timestamps: cannot safely bind features to frames")
    duplicate_times = {a[1] for a, b in zip(relative, relative[1:]) if a[1] == b[1]}
    window = [(i, t) for i, t in relative if start_us <= t < end_us and t not in duplicate_times]
    ambiguous = sum(start_us <= t < end_us and t in duplicate_times for _, t in relative)
    if not window or len(window) > MAX_FRAMES:
        raise ValueError("empty or too-large video window")
    return origin_us, window, len(frames) - len(relative), ambiguous


def get_visual(source, window, origin_us):
    start, end = window[0][0], window[-1][0]
    # Use n (decode/presentation index), never round-trip through a constant output FPS.
    filt = f"select=between(n\\,{start}\\,{end}),scale={SIDE}:{SIDE},format=gray,showinfo=checksum=0"
    decoded = run("ffmpeg", source, ["-v", "info", "-nostdin", "-copyts"],
                  ["-map", "0:v:0", "-filter_threads", "1", "-vf", filt,
                   "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"])
    log = decoded.stderr.decode(errors="replace")
    bases = {Fraction(base) for base in re.findall(r"config in time_base:\s*([0-9]+/[0-9]+)", log)}
    points = re.findall(r"showinfo[^\n]*?\bn:\s*\d+\s+pts:\s*(-?\d+|NOPTS)", log)
    if len(bases) != 1 or len(points) != end - start + 1:
        raise ValueError("could not verify decoded video frame timestamps")
    base = bases.pop()
    for i, t in window:
        pts = points[i - start]
        if pts == "NOPTS" or abs(round(int(pts) * base * 1_000_000) - origin_us - t) > 1:
            raise ValueError("decoded/probed video presentation time mismatch")
    raw = decoded.stdout
    size = SIDE * SIDE
    if len(raw) != (end - start + 1) * size:
        raise ValueError("decoded frame count differs from probed frame indices")
    rows = []
    previous = None
    for i, t in window:
        pixels = raw[(i - start) * size:(i - start + 1) * size]
        score = None
        if previous is not None and i == previous[0] + 1:
            score = round(sum(abs(a-b) for a, b in zip(pixels, previous[1])) / (size * 255), 6)
        rows.append({"frame_index": i, "t_us": t, "visual_delta": score,
                     "visual_candidate": score is not None and score >= .065})
        previous = i, pixels
    return rows


def get_audio(source, streams, origin_us, start_us, end_us):
    if not any(stream["codec_type"] == "audio" for stream in streams):
        return {"status": "no_track", "frames": [], "candidates_t_us": []}
    # Preserve the native PTS of each decoded frame, then split its PCM for
    # <=20 ms RMS windows. Large codec frames (e.g. 4096 ALAC samples) otherwise
    # place the entire frame's RMS at its start, up to ~85 ms before actual sound.
    # Build cells within a frame only; merging across frames could hide a gap.
    start, end = origin_us + start_us - 200_000, origin_us + end_us + 200_000
    trim = f"atrim=start={start / 1e6:.6f}:end={end / 1e6:.6f}"
    filt = trim + ",aformat=sample_fmts=s16,asettb=1/1000000,ashowinfo"
    try:
        decoded = run("ffmpeg", source, ["-v", "info", "-nostdin", "-copyts"],
                      ["-map", "0:a:0", "-vn", "-af", filt, "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"])
        pcm = array("h")
        pcm.frombytes(decoded.stdout)
        if sys.byteorder != "little":
            pcm.byteswap()
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"status": "failed", "frames": [], "candidates_t_us": []}
    return audio_features(decoded.stderr.decode(errors="replace"), pcm, origin_us, start_us, end_us)


def audio_features(log, pcm, origin_us, start_us, end_us):
    rows, candidates = [], []
    previous_db, previous_t, previous_end = -100.0, None, None
    consumed = 0
    for line in log.splitlines():
        if "Parsed_ashowinfo_" not in line or not re.search(r"\bn:\s*\d+", line):
            continue
        fields = dict(re.findall(r"\b(pts|channels|rate|nb_samples):\s*(-?\d+|NOPTS)", line))
        if (len(fields) != 4 or fields["pts"] == "NOPTS"
                or any(not fields[key].isdigit() or int(fields[key]) <= 0
                       for key in ("channels", "rate", "nb_samples"))):
            return {"status": "failed", "frames": [], "candidates_t_us": [],
                    "reason": "missing_decoded_audio_metadata"}
        pts = int(fields["pts"]) - origin_us
        channels, rate, count = (int(fields[k]) for k in ("channels", "rate", "nb_samples"))
        if consumed + channels * count > len(pcm):
            return {"status": "failed", "frames": [], "candidates_t_us": [],
                    "reason": "decoded_audio_sample_count_mismatch"}
        width = max(1, rate // 50)
        for offset in range(0, count, width):
            stop = min(offset + width, count)
            t = pts + round(offset * 1e6 / rate)
            if previous_t is not None and t <= previous_t:
                return {"status": "failed", "frames": [], "candidates_t_us": [],
                        "reason": "non_increasing_audio_pts"}
            block = pcm[consumed + channels * offset:consumed + channels * stop]
            power = sum(v * v for v in block) / (len(block) * 32768**2)
            db = max(-100.0, 10 * math.log10(power)) if power else -100.0
            # Small container/decoder timestamp rounding is not a source gap.
            gap = previous_end is not None and abs(t - previous_end) > 2_000
            if start_us <= t < end_us:
                rows.append({"t_us": t, "rms_dbfs": round(db, 3), "gap_before": gap})
                if previous_t is not None and not gap and db >= -45 and db - previous_db >= 12:
                    candidates.append(t)
            previous_db, previous_t = db, t
            previous_end = pts + round(stop * 1e6 / rate)
        consumed += channels * count
    if consumed != len(pcm):
        return {"status": "failed", "frames": [], "candidates_t_us": [],
                "reason": "decoded_audio_sample_count_mismatch"}
    status = ("no_samples_in_window" if not rows else
              "silent" if max(row["rms_dbfs"] for row in rows) <= -60 else "present")
    return {"status": status, "frames": rows, "candidates_t_us": candidates}


def align_bar_changes(observations, visual, audio, start_us, end_us):
    if (not isinstance(observations, dict)
            or observations.get("schema") != "battle_video_observations_v1"
            or not isinstance(observations.get("frames"), list)):
        raise ValueError("expected a battle_video_observations_v1 object")
    keys = ("self_hp", "opponent_hp", "self_charge_1", "self_charge_2")
    video_cues = [v["t_us"] for v in visual if v["visual_candidate"]]
    audio_cues = audio["candidates_t_us"]
    visual_times = [v["t_us"] for v in visual]

    def nearby(times, t):
        return [v - t for v in times[bisect_left(times, t - COINCIDENCE_US):
                                     bisect_right(times, t + COINCIDENCE_US)]]

    changes = []
    previous = None
    last_t = -1
    for row in observations["frames"]:
        if not isinstance(row, dict) or type(row.get("t_ms")) is not int:
            raise ValueError("invalid observation timestamp")
        t = row.get("t_us", row["t_ms"] * 1000)
        if type(t) is not int or abs(t-row["t_ms"] * 1000) > 500:
            raise ValueError("inconsistent observation clocks")
        if t < last_t:
            raise ValueError("observation timestamps must be ordered")
        last_t = t
        if not start_us <= t < end_us:
            continue
        nearest = bisect_left(visual_times, t - 1_000)
        if nearest == len(visual_times) or abs(t - visual_times[nearest]) > 1_000:
            previous = None
            continue
        current = row.get("raw")
        flags = row.get("quality_flags", [])
        if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
            raise ValueError("invalid observation flags")
        invalid = {flag.partition(":")[0] for flag in flags}
        if not isinstance(current, dict) or row.get("phase") or invalid.difference(keys):
            previous = None
            continue
        # An obscured gauge should not erase a fully observed HP transition.
        current = {k:v for k,v in current.items() if k not in invalid}
        if previous is not None and 0 < t - previous[0] <= 250_000:
            for key in keys:
                before, after = previous[1].get(key), current.get(key)
                if not all(type(v) in (float, int) and 0 <= v <= 1 for v in (before, after)):
                    continue
                if abs(after - before) >= .025:
                    changes.append({"metric": key, "witness_window_us": [previous[0], t],
                                    "observed_delta": round(after - before, 6),
                                    "audio_minus_observation_us": nearby(audio_cues, t),
                                    "visual_minus_observation_us": nearby(video_cues, t)})
        previous = (t, current)
    return {"source_match": "caller_asserted_same_video", "changes": changes,
            "status": "unverified_coincidences_not_move_labels"}


def switch_candidates(observations, visual, start_us, end_us):
    """Screen for a stable HP step. A rise alone is not a confirmed switch."""
    sides = ("self", "opponent")
    output = {side+"_switch": dict(method="stable_hp_rise_v1", candidates_us=[]) for side in sides}
    frames = {r["t_us"]: r.get("frame_index") for r in visual}
    samples = []
    for row in observations["frames"]:
        t = row.get("t_us")
        if type(t) is not int or not start_us <= t < end_us:
            samples.clear()
            continue
        flags = row.get("quality_flags", [])
        if (t not in frames or (frames[t] is not None and frames[t] != row.get("frame_index")) or
                row.get("phase") or GAP_FLAGS.intersection(flags)):
            samples.clear()
            continue
        if samples and not 0 < t-samples[-1][0] <= 750_000:
            samples.clear()
        valid = frame_valid_fields(flags)
        values = {}
        for side in sides:
            field = side+"_hp"
            value = row["raw"].get(field)
            if field in valid and type(value) in (float, int) and 0 <= value <= 1:
                values[side] = round(1000*Fraction(str(value)))
        samples.append((t, values))
        if len(samples) < 4:
            continue
        (_, a), (_, b), (stamp, c), (_, d) = samples
        samples.pop(0)
        rising = [s for s in sides if s in b and s in c and c[s]-b[s] >= 150]
        if len(rising) == 1:
            s = rising[0]
            if s in a and s in d and abs(a[s]-b[s]) <= 30 and abs(c[s]-d[s]) <= 30:
                output[s+"_switch"]["candidates_us"].append(stamp)
    return output


def analyse(source, start_ms, end_ms, *, observations=None, bgm="unknown", metadata=None):
    if not 0 <= start_ms < end_ms or end_ms - start_ms > MAX_WINDOW_MS:
        raise ValueError(f"supply a positive half-open interval up to {MAX_WINDOW_MS} ms")
    if bgm not in ("present", "absent", "unknown"):
        raise ValueError("BGM metadata must be present, absent or unknown")
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("only a local regular input file is supported")
    signature = source_signature(source)
    start_us, end_us = 1000 * start_ms, 1000 * end_ms
    origin_us, window, missing, ambiguous = get_video_window(source, start_us, end_us)
    media = probe(source, "-show_streams", "-show_entries", "stream=index,codec_type,start_time")
    visual = get_visual(source, window, origin_us)
    audio = get_audio(source, media.get("streams", []), origin_us, start_us, end_us)
    with source.open("rb") as file:
        identity = {"sha256": file_digest(file, "sha256").hexdigest(),
                    "stream_index": next(x["index"] for x in media["streams"] if x["codec_type"] == "video"),
                    "first_video_pts_us": origin_us, "measurement_time_reference": "first_video_frame"}
    if observations is not None and observations.get("source_identity", identity) != identity:
        raise ValueError("observation source or video origin does not match")
    if source_signature(source) != signature:
        raise ValueError("source changed during analysis; refusing to report")
    matches = []
    cues = audio["candidates_t_us"]
    for row in visual:
        if row["visual_candidate"]:
            t = row["t_us"]
            offsets = [a - t for a in cues[bisect_left(cues, t - COINCIDENCE_US):
                                           bisect_right(cues, t + COINCIDENCE_US)]]
            if offsets:
                matches.append({"video_t_us": row["t_us"], "audio_minus_video_us": offsets,
                                "status": "unverified_coincidence"})
    labels = {
        "move_id": None, "form_id": None, "gm_version": None, "device": None,
        "recording_conditions": None, "label_source": None, "confidence": None,
        "verification": "unverified",
    }
    if metadata:
        if not isinstance(metadata, dict) or not metadata.keys() <= set(labels) - {"verification"}:
            raise ValueError("unsupported label metadata field")
        confidence = metadata.get("confidence")
        if confidence is not None and (type(confidence) not in (int, float) or not 0 <= confidence <= 1):
            raise ValueError("confidence must be between 0 and 1")
        labels.update(metadata)
    report = {"schema": SCHEMA, "source": "local_video", "source_identity": identity,
            "window_ms": [start_ms, end_ms], "video_origin_source_pts_us": origin_us,
            "missing_video_timestamps_in_input": missing, "ambiguous_duplicate_frames_in_window": ambiguous,
            "bgm": bgm, "label_metadata": labels,
            "video": visual, "audio": audio, "coincidences": matches}
    if observations is not None:
        report["bar_alignment"] = align_bar_changes(observations, visual, audio, start_us, end_us)
        if observations.get("source_identity") == identity:
            report["event_candidates"] = switch_candidates(observations, visual, start_us, end_us)
    return report


def extract_native_frames(source, report, folder):
    """Save selected source frames without interpolation, plus their report timestamps."""
    source = Path(source).resolve(strict=True)
    folder = Path(folder).resolve()
    indices = [row["frame_index"] for row in report["video"]]
    if len(indices) > MAX_EXPORT_FRAMES:
        raise ValueError(f"choose a shorter frame export window (maximum {MAX_EXPORT_FRAMES} frames)")
    folder.mkdir(mode=0o700, parents=False, exist_ok=False)
    # Build ranges to handle omitted/missing PTS without relabeling a skipped frame.
    groups = [[indices[0], indices[0]]]
    for i in indices[1:]:
        if i == groups[-1][1] + 1:
            groups[-1][1] = i
        else:
            groups.append([i, i])
    select = "+".join(f"between(n\\,{a}\\,{b})" for a, b in groups)
    run("ffmpeg", source, ["-v", "error", "-nostdin", "-n"],
        ["-map", "0:v:0", "-filter_threads", "1", "-vf", f"select={select}",
         "-fps_mode", "passthrough", "-start_number", "1", str(folder / "frame-%06d.png")])
    if len(list(folder.glob("frame-*.png"))) != len(indices):
        raise ValueError("exported frame count mismatch; partial frame directory was retained")
    with (folder / "timestamps.json").open("x") as file:
        json.dump([{"file": f"frame-{i:06d}.png", "source_frame_index": row["frame_index"],
                    "t_us": row["t_us"]} for i, row in enumerate(report["video"], 1)],
                  file, indent=2, allow_nan=False)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("--start-ms", type=int, required=True)
    parser.add_argument("--end-ms", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--frames-dir", type=Path)
    parser.add_argument("--bgm", default="unknown", choices=("present", "absent", "unknown"))
    parser.add_argument("--observations-json", type=Path, help="Optional task 175 JSON from the same original")
    parser.add_argument("--metadata-json", type=Path, help="Optional unverified label metadata")
    args = parser.parse_args()
    try:
        if args.output.exists() or args.frames_dir and args.frames_dir.exists():
            raise ValueError("output paths must not already exist")
        if args.metadata_json:
            metadata = json.loads(args.metadata_json.read_text())
            if not isinstance(metadata, dict):
                raise ValueError("label metadata must be a JSON object")
        else:
            metadata = None
        observations = (json.loads(args.observations_json.read_text())
                        if args.observations_json else None)
        source = Path(args.video).resolve(strict=True)
        signature = source_signature(source)
        report = analyse(source, args.start_ms, args.end_ms, bgm=args.bgm, metadata=metadata,
                         observations=observations)
        if args.frames_dir:
            if source_signature(source) != signature:
                raise ValueError("source changed before export")
            extract_native_frames(source, report, args.frames_dir)
            if source_signature(source) != signature:
                raise ValueError("source changed during export; do not use exported frames")
        with args.output.open("x") as file:
            json.dump(report, file, indent=2, allow_nan=False)
            file.write("\n")
    except (ValueError, OSError, ArithmeticError, subprocess.SubprocessError) as exc:
        print(f"feature extraction failed: {type(exc).__name__}: {exc if isinstance(exc, ValueError) else 'check local input and FFmpeg'}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
