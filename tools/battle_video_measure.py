#!/usr/bin/env python3
"""Offline, calibrated pixel observations for match recordings (Notion task 175)."""
from __future__ import annotations

import argparse
import csv
from hashlib import file_digest
import json
import math
import re
import statistics
import subprocess
import tempfile
from collections import deque
from fractions import Fraction
from pathlib import Path

if __package__:
    from .battle_video_hp_outline import locate as locate_opponent_hp
else:
    from battle_video_hp_outline import locate as locate_opponent_hp

SCHEMA = "battle_video_observations_v1"
FIELDS = ("self_hp", "opponent_hp", "self_charge_1", "self_charge_2")
HUD_TEXT_KEYS = ("species", "cp", "move_name", "shield", "switch", "result")
MAX_PIXELS = 3840 * 2160
INFO = re.compile(r"\bn:\s*(\d+)\s+pts:\s*(-?\d+|NOPTS)\s+pts_time:")
DIMENSIONS = re.compile(r"\bs:(\d+)x(\d+)")
BASE = re.compile(r"config in time_base:\s*(\d+/\d+)")
PROTOCOLS = "file,pipe"


def number(value, low, high, name):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


def validate_profile(source):
    if not isinstance(source, dict) or set(source.get("fields", {})) != set(FIELDS):
        raise ValueError("profile.fields requires exactly: " + ", ".join(FIELDS))
    fields = {}
    for key in FIELDS:
        spec = source["fields"][key]
        kinds = ("bar",) if key.endswith("_hp") else ("arc", "vertical")
        if not isinstance(spec, dict) or spec.get("kind") not in kinds:
            raise ValueError(f"{key}.kind must be {' or '.join(kinds)}")
        kind = spec["kind"]
        unavailable = spec.get("unavailable")
        if unavailable is not None:
            if unavailable not in ("not_visible", "uncalibrated_display", "occluded"):
                raise ValueError(f"{key}.unavailable must be a supported reason")
            fields[key] = {"kind": kind, "unavailable": unavailable}
            continue
        roi = spec.get("roi")
        if not isinstance(roi, list) or len(roi) != 4:
            raise ValueError(f"{key}.roi must contain four normalized coordinates")
        x0, y0, x1, y1 = [number(item, 0, 1, f"{key}.roi") for item in roi]
        if x0 >= x1 or y0 >= y1:
            raise ValueError(f"{key}.roi is empty")
        palettes = []
        for name in ("fill", "empty"):
            palette = spec.get(name)
            if not isinstance(palette, list) or not 1 <= len(palette) <= 16:
                raise ValueError(f"{key}.{name} must be a nonempty RGB palette")
            if any(not isinstance(c, list) or len(c) != 3 or any(
                    type(ch) is not int or not 0 <= ch <= 255 for ch in c) for c in palette):
                raise ValueError(f"{key}.{name} must contain byte RGB triples")
            palettes.append(palette)
        tolerance = number(spec.get("tolerance", 28), 0, 80, f"{key}.tolerance")
        if any(max(abs(a - b) for a, b in zip(fill, empty)) <= 2 * tolerance
               for fill in palettes[0] for empty in palettes[1]):
            raise ValueError(f"{key} fill/empty tolerance bands overlap")
        item = {
            "kind": kind, "roi": (x0, y0, x1, y1), "fill": palettes[0],
            "empty": palettes[1], "tolerance": tolerance,
        }
        active = spec.get("active_ranges_ms")
        if active is not None:
            if not isinstance(active, list) or not active or any(
                    not isinstance(v, list) or len(v) != 2 or
                    any(type(x) is not int for x in v) or not 0 <= v[0] < v[1] for v in active):
                raise ValueError(f"{key}.active_ranges_ms requires one or more [start, end) pairs")
            item["active_ranges_ms"] = active
        if kind == "bar":
            direction = spec.get("direction", "left_to_right")
            if direction not in ("left_to_right", "right_to_left"):
                raise ValueError(f"{key}.direction has an unsupported value")
            item["direction"] = direction
            outline = spec.get("opponent_outline")
            if outline is not None:
                if key!="opponent_hp" or spec.get("track_y") is not None or active is None:
                    raise ValueError("opponent_outline requires only opponent HP and reviewed active ranges")
                if (not isinstance(outline,list) or len(outline)!=4 or
                        any(type(v) not in (int,float) for v in outline)):
                    raise ValueError("opponent_outline requires normalized bounds")
                a,t,b,hi=outline
                if (not .24 <= a < b <= .98 or b-a < .31 or not .17 <= t < hi <= .51
                        or hi-t > .31):
                    raise ValueError("opponent_outline band outside the normal opponent HUD")
                item["opponent_outline"]=tuple(outline)
            search = spec.get("track_y")
            if search is not None:
                if not isinstance(search, dict):
                    raise ValueError(f"{key}.track_y must be a calibration object")
                radius = number(search.get("radius"), 0.001, 0.1, f"{key}.track_y.radius")
                stroke_colors = search.get("rim")
                if not isinstance(stroke_colors, list) or not 1 <= len(stroke_colors) <= 8 or any(
                        not isinstance(c, list) or len(c) != 3
                        or any(type(v) is not int or not 0 <= v <= 255 for v in c)
                        for c in stroke_colors):
                    raise ValueError(f"{key}.track_y.rim must contain 1-8 RGB triples")
                rim_tol = number(search.get("tolerance", 36), 0, 75, f"{key}.track_y.tolerance")
                item["track_y"] = {"radius": radius, "rim": stroke_colors, "tolerance": rim_tol}
                x_range = [number(x, -.12, .12, f"{key}.track_x_offsets") for x in spec.get("track_x_offsets", [0])]
                scales = [number(x, .65, 1.35, f"{key}.track_width_scales") for x in spec.get("track_width_scales", [1])]
                if not 1 <= len(x_range) <= 7 or not 1 <= len(scales) <= 5:
                    raise ValueError(f"{key} tracking geometry menu too large")
                item["track_y"].update(x_offsets=x_range, width_scales=scales,
                                       verify_sides=("track_x_offsets" in spec or "track_width_scales" in spec))
        elif kind == "vertical":
            item["side_fraction"] = number(spec.get("side_fraction", .5), .2, .8, f"{key}.side_fraction")
            item["row_confidence"] = number(spec.get("row_confidence", .84), .80, 1, f"{key}.row_confidence")
            limits = spec.get("depth_extent_y", [y0,y1])
            if (not isinstance(limits, list) or len(limits) != 2
                    or not 0 <= limits[0] <= y0 < y1 <= limits[1] <= 1):
                raise ValueError(f"{key}.depth_extent_y must contain the sampled rows")
            item["depth_extent_y"] = limits
        else:
            samples = spec.get("samples", 120)
            if type(samples) is not int or not 20 <= samples <= 360:
                raise ValueError(f"{key}.samples must be an integer in [20, 360]")
            sweep = number(spec.get("sweep_deg", 360), -360, 360, f"{key}.sweep_deg")
            if abs(sweep) < 15:
                raise ValueError(f"{key}.sweep_deg must span at least 15 degrees")
            item.update({
                "samples": samples, "sweep_deg": sweep,
                "start_deg": number(spec.get("start_deg", -90), -360, 360, f"{key}.start_deg"),
                "radius_fraction": number(spec.get("radius_fraction", 0.8), 0.2, 0.94, f"{key}.radius_fraction"),
            })
        fields[key] = item
    if "opponent_outline" in fields["opponent_hp"] and "unavailable" not in fields["self_hp"]:
        a,t,b,hi=fields["opponent_hp"]["opponent_outline"]
        x0,y0,x1,y1=fields["self_hp"]["roi"]
        track=fields["self_hp"].get("track_y")
        if track:
            w=x1-x0
            x1=x0+max(track["x_offsets"])+w*max(track["width_scales"])
            x0+=min(track["x_offsets"])
            y0-=track["radius"]
            y1+=track["radius"]
        if max(a,x0)<min(b,x1) and max(t,y0)<min(hi,y1):
            raise ValueError("opponent outline band overlaps player HP calibration")
    ranges = source.get("excluded_ranges_ms", [])
    if not isinstance(ranges, list):
        raise ValueError("excluded_ranges_ms must be a list")
    exclusions = []
    for r in ranges:
        if not isinstance(r, dict):
            raise ValueError("invalid excluded range")
        start, end, reason = r.get("start_ms"), r.get("end_ms"), r.get("reason")
        if (type(start) is not int or type(end) is not int or not 0 <= start < end
                or reason not in ("charged_animation", "switch", "tap_overlay", "non_battle", "unreliable")):
            raise ValueError("invalid excluded range or phase; see --help")
        exclusions.append((start, end, reason))
    # Prevent overlapping masks from making provenance ambiguous.
    exclusions.sort()
    if any(a[1] > b[0] for a, b in zip(exclusions, exclusions[1:])):
        raise ValueError("excluded ranges must not overlap")
    return fields, exclusions


def samplers(fields, width, height):
    """Compile calibrated sample positions once for the original frame size."""
    result = {}
    for key, spec in fields.items():
        if "unavailable" in spec:
            result[key] = (spec, [])
            continue
        if "opponent_outline" in spec:
            result[key]=({**spec,"width":width,"height":height},[])
            continue
        x0, y0, x1, y1 = spec["roi"]
        l, t, r, b = round(x0 * width), round(y0 * height), round(x1 * width), round(y1 * height)
        if r - l < 6 or b - t < 5:
            raise ValueError(f"{key} ROI too small for {width}x{height}")
        if spec["kind"] == "bar":
            ys = sorted({t + int((b - t) * fraction) for fraction in (0.32, 0.5, 0.68)})
            xs = list(range(l, r))
            if spec["direction"] == "right_to_left":
                xs.reverse()
            coords = [[(x, y) for y in ys] for x in xs]
            if "track_y" in spec:
                cfg = spec["track_y"]
                radius = round(cfg["radius"] * height)
                candidates = {}
                for x_relative in cfg["x_offsets"]:
                    for scale in cfg["width_scales"]:
                        left = l + round(x_relative * width)
                        right = left + round((r-l) * scale)
                        if not 1 <= left < right < width:
                            continue
                        scan_xs = list(range(left, right))
                        if spec["direction"] == "right_to_left":
                            scan_xs.reverse()
                        rim_x = [left + round((right-left-1)*f) for f in (.15,.28,.42,.58,.72,.85)]
                        for dy in range(-radius, radius+1):
                            top, bottom = t+dy-1, b+dy
                            if not 0 <= top < bottom < height:
                                continue
                            rims = [[(y * width + x)*3 for x in rim_x] for y in (top,bottom)]
                            if cfg["verify_sides"]:
                                rims += [[(y * width + x)*3 for y in range(top+1,bottom)]
                                         for x in (left-1,right)]
                            candidates[(left,right,dy)] = rims, scan_xs, [y+dy for y in ys]
                spec = {**spec, "tracked": tuple(candidates.values()), "frame_width": width}
        elif spec["kind"] == "vertical":
            cx, cy = (l+r-1)/2, (t+b-1)/2
            full_t, full_b = (round(p * height) for p in spec["depth_extent_y"])
            spec = {**spec, "depth_bounds": ((full_b-b)/(full_b-full_t), (full_b-t)/(full_b-full_t))}
            # Two side lanes avoid the icon in the center of the charge button.
            # Lanes converge near the curved top/bottom rather than sampling outside.
            radius = (r-l-1)/2
            half = (b-t-1)/2
            coords = []
            for y in range(b-1,t-1,-1):
                chord = radius * math.sqrt(max(0., 1-((y-cy)/half)**2))
                shift = max(1, round(chord * spec["side_fraction"]))
                coords.append([(min(r-1,max(l,round(cx)+sign*shift+pad)), y)
                               for sign in (-1,1) for pad in (-1,0,1)])
        else:
            cx, cy = (l + r - 1) / 2, (t + b - 1) / 2
            radius = min(r - l, b - t) / 2 * spec["radius_fraction"]
            if radius < 4:
                raise ValueError(f"{key} arc radius too small")
            offsets = (0, -1, 1)
            coords = []
            for i in range(spec["samples"]):
                a = math.radians(spec["start_deg"] + spec["sweep_deg"] * (i + 0.5) / spec["samples"])
                coords.append(sorted({
                    (round(cx + (radius + offset) * math.cos(a)),
                     round(cy + (radius + offset) * math.sin(a)))
                    for offset in offsets
                }))
            if any(not l <= x < r or not t <= y < b for group in coords for x, y in group):
                raise ValueError(f"{key} arc samples outside calibrated ROI")
            if len({(x, y) for group in coords for x, y in group}) < 15:
                raise ValueError(f"{key} arc has too few distinct pixels")
        result[key] = (spec, [[(y * width + x) * 3 for x, y in group] for group in coords])
    return result


def classify(rgb, spec):
    def matches(palette):
        return any(max(abs(a - b) for a, b in zip(rgb, color)) <= spec["tolerance"]
                   for color in palette)
    fill, empty = matches(spec["fill"]), matches(spec["empty"])
    return int(fill) if fill != empty else None


def measure_bins(bins, minimum_classified=.84):
    n = len(bins)
    classified = sum(x is not None for x in bins)
    details = {"classified_fraction": round(classified / n, 6), "boundary_interval": None}
    if classified / n < minimum_classified:
        return None, "obscured_or_unknown_color", details
    last_fill = max((i for i, x in enumerate(bins) if x == 1), default=-1)
    first_empty = next((i for i, x in enumerate(bins) if x == 0), n)
    if last_fill >= first_empty:
        return None, "nonmonotone_fill", details
    lo, hi = last_fill + 1, first_empty
    details["boundary_interval"] = [round(lo / n, 6), round(hi / n, 6)]
    if hi - lo > max(1, math.floor(n * 0.025)):
        return None, "boundary_obscured", details
    if lo != hi and (lo == 0 or hi == n):
        # Do not turn an uncertain edge into asserted zero or saturation.
        return None, "boundary_obscured", details
    return round((lo + hi) / (2 * n), 6), "minor_boundary_uncertainty" if lo != hi else None, details


def measure_pixels(frame, samples, time_ms=None):
    raw, flags, quality = {}, [], {}
    for key, (spec, positions) in samples.items():
        if "unavailable" in spec:
            raw[key], quality[key] = None, {}
            flags.append(f"{key}:{spec['unavailable']}")
            continue
        if "active_ranges_ms" in spec and (time_ms is None or not any(
                a <= time_ms < b for a,b in spec["active_ranges_ms"])):
            raw[key], quality[key] = None, {}
            flags.append(f"{key}:outside_calibrated_phase")
            continue
        if "opponent_outline" in spec:
            value,reason,bounds=locate_opponent_hp(frame,spec["width"],spec["height"],spec["opponent_outline"])
            raw[key],quality[key]=value,{"outline_xyxy_px":bounds}
            if value is None:
                flags.append(f"{key}:{reason}")
            continue
        if "tracked" in spec:
            cfg = spec["track_y"]
            def rim_votes(group):
                return sum(any(max(abs(a - b) for a, b in zip(frame[pos:pos+3], c)) <= cfg["tolerance"]
                               for c in cfg["rim"]) for pos in group)
            scored = []
            for rims, scan_xs, scan_ys in spec["tracked"]:
                counts = [rim_votes(rim) for rim in rims]
                if min(counts[:2]) >= 4 and all(n >= math.ceil(len(group)*.6)
                                               for n, group in zip(counts[2:], rims[2:])):
                    scored.append(((min(counts[:2]), sum(counts)), scan_xs, scan_ys))
            scored.sort(key=lambda candidate: candidate[0], reverse=True)
            if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
                raw[key], quality[key] = None, {}
                flags.append(f"{key}:missing_or_ambiguous_bar_outline")
                continue
            _, scan_xs, scan_ys = scored[0]
            positions = [[(y * spec["frame_width"] + x)*3 for y in scan_ys] for x in scan_xs]
        bins = []
        for group in positions:
            votes = [classify(frame[pos:pos + 3], spec) for pos in group]
            majority = len(votes) // 2
            bins.append(1 if votes.count(1) > majority else 0 if votes.count(0) > majority else None)
        datum, flag, quality[key] = measure_bins(bins, spec.get("row_confidence", .84))
        if spec["kind"] == "vertical":
            raw[key] = None
            lo, hi = spec["depth_bounds"]
            if (datum == 0 and lo > 0) or (datum == 1 and hi < 1):
                quality[key]["display_depth_bounds"] = [0, lo] if datum == 0 else [hi, 1]
                quality[key]["display_depth_fraction"] = None
                flags.append(f"{key}:cropped_depth_boundary")
            else:
                quality[key]["display_depth_fraction"] = None if datum is None else round(lo+datum*(hi-lo),6)
                if datum is not None:
                    flags.append(f"{key}:vertical_depth_not_energy")
        else:
            raw[key] = datum
        if flag:
            flags.append(f"{key}:{flag}")
        if key.startswith("self_charge_") and raw[key] == 1:
            flags.append(f"{key}:full_lower_bound_only")
    return raw, flags, quality


def ffprobe_video(source):
    args = ["ffprobe", "-v", "error", "-protocol_whitelist", PROTOCOLS, "-f", "mov",
            "-select_streams", "v:0", "-show_streams", "-show_format", "-show_frames",
            "-show_entries", "stream=index,width,height,time_base,start_time,duration,r_frame_rate,avg_frame_rate,codec_name,pix_fmt:"
            "stream_side_data=rotation:stream_tags=rotate:frame=best_effort_timestamp:"
            "format=duration,format_name", "-of", "json", str(source)]
    probe = subprocess.run(args, capture_output=True, check=True, text=True)
    payload = json.loads(probe.stdout)
    streams = payload.get("streams", [])
    frames = payload.get("frames", [])
    if len(streams) != 1 or not frames:
        raise ValueError("no decodable video stream with timestamps")
    stream = streams[0]
    width, height = stream["width"], stream["height"]
    if not (0 < width * height <= MAX_PIXELS):
        raise ValueError(f"unsupported frame dimensions {width}x{height}")
    if any(float(d.get("rotation", 0)) % 360 for d in stream.get("side_data_list", [])) or (
            float(stream.get("tags", {}).get("rotate", 0)) % 360):
        raise ValueError("rotated stream is unsupported; remux a copy to upright pixels before calibration")
    time_base = Fraction(stream["time_base"])
    if time_base <= 0:
        raise ValueError("invalid video time base")
    # An unclocked frame is not synthesized from nominal FPS.
    if any("best_effort_timestamp" not in f for f in frames):
        raise ValueError("one or more decoded frames have no presentation timestamp")
    pts = [int(f["best_effort_timestamp"]) for f in frames]
    if any(a > b for a, b in zip(pts, pts[1:])):
        raise ValueError("non-monotone presentation timestamps; cannot pair pixels safely")
    return stream, payload.get("format", {}), time_base, pts


def selected_frames(pts, time_base, start_ms, end_ms, fps):
    buckets = set()
    selected = {}
    origin = pts[0]
    for i, timestamp in enumerate(pts):
        exact_ms = (timestamp - origin) * time_base * 1000
        if exact_ms < start_ms or (end_ms is not None and exact_ms >= end_ms):
            continue
        if fps is not None:
            bucket = (exact_ms - start_ms) * fps // 1000
            if bucket in buckets:
                continue
            buckets.add(bucket)
        selected[i] = exact_ms
    return selected


def observations(source, profile, start_ms=0, end_ms=None, fps=None, gap_ms=100):
    portrait = profile == {"detector": "portrait_v1"}
    if portrait:
        if __package__:
            from .battle_video_portrait import measure
        else:
            from battle_video_portrait import measure
        fields, exclusions = {}, []
    else:
        fields, exclusions = validate_profile(profile)
    initial_stat = file_signature(source)
    stream, metadata, time_base, pts = ffprobe_video(source)
    width, height = stream["width"], stream["height"]
    calibrated = profile.get("frame_size")
    if calibrated is not None and (
            not isinstance(calibrated, list) or len(calibrated) != 2
            or any(type(d) is not int or d <= 0 for d in calibrated)
            or calibrated != [width, height]):
        raise ValueError("video frame size does not match calibrated profile")
    samples = None if portrait else samplers(fields, width, height)
    selected = selected_frames(pts, time_base, start_ms, end_ms, fps)
    if not selected:
        raise ValueError("no original frame falls in the requested interval")
    # Passthrough keeps original frames; showinfo cross-checks probe/frame pairing
    # after the pass and before files are published. No FPS upsampling.
    args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info", "-copyts",
            "-filter_threads", "1", "-threads", "1", "-protocol_whitelist", PROTOCOLS,
            "-noautorotate", "-f", "mov", "-i", str(source), "-map", "0:v:0",
            "-an", "-sn", "-dn", "-vf", "showinfo=checksum=0", "-fps_mode", "passthrough",
            "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    rows = []
    frame_bytes = width * height * 3
    with tempfile.TemporaryFile(mode="w+b") as log:
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=log) as child:
            try:
                for i, timestamp in enumerate(pts):
                    frame = child.stdout.read(frame_bytes)
                    if len(frame) != frame_bytes:
                        raise ValueError("decoder ended early; timestamp / pixel pairing rejected")
                    if i not in selected:
                        continue
                    exact_ms = selected[i]
                    phase = next((reason for start, end, reason in exclusions if start <= exact_ms < end), None)
                    if portrait:
                        raw, flags, quality = measure(frame, width, height)
                    elif phase is None:
                        raw, flags, quality = measure_pixels(frame, samples, exact_ms)
                    else:
                        raw, flags, quality = dict.fromkeys(FIELDS), [f"excluded_phase:{phase}"], {}
                    if i:
                        if timestamp == pts[i - 1]:
                            flags.append("duplicate_source_pts")
                        if (timestamp - pts[i - 1]) * time_base * 1000 > gap_ms:
                            flags.append("source_pts_gap_candidate")
                    rows.append({
                        "frame_index": i, "pts": timestamp, "t_ms": round(exact_ms),
                        "t_seconds": round(float(exact_ms / 1000), 9),
                        "t_us": round(exact_ms * 1000), "phase": phase,
                        "raw": raw, "quality_flags": flags, "field_quality": quality,
                        "text_observations": dict.fromkeys(HUD_TEXT_KEYS),
                    })
                if child.stdout.read(1):
                    raise ValueError("decoder emitted extra bytes; timestamp / pixel pairing rejected")
                if child.wait() != 0:
                    raise ValueError("video decoding failed")
            except BaseException:
                child.kill()
                raise
        log.seek(0)
        timestamps = []
        sizes = set()
        bases = set()
        for data in log:
            line = data.decode("ascii", "replace")
            if base := BASE.search(line):
                bases.add(Fraction(base[1]))
            if found := INFO.search(line):
                timestamps.append((int(found[1]), found[2]))
                if dims := DIMENSIONS.search(line):
                    sizes.add((int(dims[1]), int(dims[2])))
    if sizes != {(width, height)}:
        raise ValueError("decoder frame dimensions changed; calibration not applicable")
    with source.open("rb") as stream_file:
        digest = file_digest(stream_file, "sha256").hexdigest()
    if file_signature(source) != initial_stat:
        raise ValueError("source changed during decode; measurements not written")
    if bases != {time_base} or any(
            n != i or tag == "NOPTS" or int(tag) != pts[i]
            for i, (n, tag) in enumerate(timestamps) if i < len(pts)
    ) or len(timestamps) != len(pts):
        raise ValueError("decoder/probe presentation time mismatch; refusing unpaired measurements")
    smooth(rows, gap_ms, fps, pts, time_base, exclusions)
    return {
        "schema": SCHEMA,
        "source_identity": {"sha256": digest, "stream_index": stream["index"],
                            "first_video_pts_us": round(pts[0] * time_base * 1_000_000),
                            "measurement_time_reference": "first_video_frame"},
        "video": {
            "width": width, "height": height, "duration_s": metadata.get("duration"),
            "container": metadata.get("format_name"), "time_base": str(time_base),
            "first_video_pts": pts[0], "decoded_frames": len(pts),
            "duplicate_pts_pairs": sum(a == b for a, b in zip(pts, pts[1:])),
            "gap_candidate_pairs": sum((b - a) * time_base * 1000 > gap_ms for a, b in zip(pts, pts[1:])),
            "codec": stream.get("codec_name"), "source_pixel_format": stream.get("pix_fmt"),
            "avg_frame_rate": stream.get("avg_frame_rate"),
            "nominal_frame_rate": stream.get("r_frame_rate"),
        },
        "options": {"start_ms": start_ms, "end_ms": end_ms, "sample_fps": str(fps) if fps else None,
                    "source_gap_ms": gap_ms},
        "calibration": {"frame_size": calibrated, "fields": fields, "excluded_ranges_ms": [
            {"start_ms": a, "end_ms": b, "reason": reason} for a, b, reason in exclusions
        ]},
        "methods": {
            "timestamp": "actual_decoded_pts_relative_to_first_video_pts_verified_against_ffprobe",
            "raw": "portrait_v1" if portrait else "calibrated_normalized_roi_pixel_majority_monotone_fill",
            "smoothed": "trailing_median_up_to_three_valid_samples_reset_at_gaps",
            "changes": "absolute_smoothed_ratio_delta_ge_0.025_candidates_not_moves",
            "text_observations": "not_run_android_screen_specific_ocr_not_integrated",
            "full_charge": "display_saturation_is_lower_bound_not_exact_energy",
            "phase": "profile_exclusions_only_no_automatic_phase_detection",
        },
        "frames": rows,
    }


def file_signature(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def smooth(rows, gap_ms, fps, source_pts, time_base, exclusions):
    history = {name: deque(maxlen=3) for name in FIELDS}
    previous = {}
    last_frame, last_time = -1, None
    limit = max(gap_ms, 2000 / fps) if fps else gap_ms
    for row in rows:
        idx = row["frame_index"]
        discontiguous = last_time is None or row["t_ms"] - last_time > limit
        if last_frame >= 0:
            # Sampling can skip an excluded phase or the frame immediately after a source gap.
            lo = (source_pts[last_frame] - source_pts[0]) * time_base * 1000
            hi = (source_pts[idx] - source_pts[0]) * time_base * 1000
            if any(lo < end and start <= hi for start, end, _ in exclusions):
                discontiguous = True
                if row["phase"] is None:
                    row["quality_flags"].append("gap_across_excluded_phase")
            if any((source_pts[i] - source_pts[i - 1]) * time_base * 1000 > gap_ms
                   for i in range(last_frame + 1, idx + 1)):
                discontiguous = True
                if "source_pts_gap_candidate" not in row["quality_flags"]:
                    row["quality_flags"].append("gap_between_sampled_frames")
        if discontiguous:
            for series in history.values():
                series.clear()
            previous.clear()
        row["smoothed"], row["changes"] = {}, {}
        for name in FIELDS:
            datum = row["raw"][name]
            series = history[name]
            if datum is None:
                series.clear()
                previous.pop(name, None)
                row["smoothed"][name] = None
                continue
            series.append(datum)
            estimate = round(statistics.median(series), 6)
            row["smoothed"][name] = estimate
            if name in previous:
                delta = round(estimate - previous[name], 6)
                if abs(delta) >= 0.025:
                    row["changes"][name] = delta
            previous[name] = estimate
        last_frame, last_time = idx, row["t_ms"]


def write_results(data, output_dir):
    # Require a new directory; no overwrite, including symlink aliases.
    output_dir.mkdir(mode=0o700)
    with (output_dir / "observations.json").open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    columns = ["frame_index", "pts", "t_ms", "t_seconds", "phase", "quality_flags",
               "timestamp_method", "measurement_method", "field_quality"]
    columns += [f"{group}_{field}" for group in ("raw", "smoothed", "changes") for field in FIELDS]
    columns += [f"text_{key}" for key in HUD_TEXT_KEYS]
    with (output_dir / "observations.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for row in data["frames"]:
            values = {key: row[key] for key in columns[:5]}
            values.update({
                "quality_flags": "|".join(row["quality_flags"]),
                "timestamp_method": data["methods"]["timestamp"],
                "measurement_method": data["methods"]["raw"],
                "field_quality": json.dumps(row["field_quality"], separators=(",", ":")),
            })
            for group in ("raw", "smoothed", "changes"):
                values.update({f"{group}_{key}": value for key, value in row[group].items()})
            values.update({f"text_{key}": value for key, value in row["text_observations"].items()})
            writer.writerow(values)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog="Profile exclusions: charged_animation, switch, "
                                     "tap_overlay, non_battle or unreliable; intervals are [start_ms, end_ms).")
    parser.add_argument("source", type=Path, help="local MP4 (never overwritten)")
    parser.add_argument("--profile", required=True, type=Path, help="JSON of four calibrated normalized ROIs")
    parser.add_argument("--output-dir", required=True, type=Path, help="new local directory (must not exist)")
    parser.add_argument("--start-ms", type=int, default=0, help="inclusive time relative to first video frame")
    parser.add_argument("--end-ms", type=int, help="exclusive time relative to first video frame")
    parser.add_argument("--fps", default="all", help="all or a positive number <= 240 (one real frame per bucket)")
    parser.add_argument("--gap-ms", type=int, default=100, help="mark larger source PTS gaps as candidates, not drops")
    args = parser.parse_args(argv)
    try:
        if not args.source.is_file() or args.source.suffix.lower() != ".mp4":
            raise ValueError("source must be a regular local .mp4 file")
        if not args.profile.is_file():
            raise ValueError("profile must be a local JSON file")
        if args.output_dir.exists() or args.output_dir.is_symlink():
            raise ValueError("output directory already exists")
        if args.start_ms < 0 or (args.end_ms is not None and args.end_ms <= args.start_ms) or args.gap_ms <= 0:
            raise ValueError("invalid time range or source gap threshold")
        fps = None if args.fps == "all" else Fraction(args.fps)
        if fps is not None and not 0 < fps <= 240:
            raise ValueError("FPS must be in (0, 240]")
        profile = json.loads(args.profile.read_text(encoding="utf-8"))
        data = observations(args.source.resolve(), profile, args.start_ms, args.end_ms, fps, args.gap_ms)
        write_results(data, args.output_dir)
    except subprocess.CalledProcessError as exc:
        parser.exit(2, f"measurement failed: local video probe returned {exc.returncode}\n")
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        parser.exit(2, f"measurement failed: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
