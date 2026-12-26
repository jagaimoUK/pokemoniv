"""Compare local detector signals with independently annotated presentation time."""
import argparse
import json
import math
import statistics
import re
import sys
from bisect import bisect_right
from collections import Counter
from pathlib import Path

from battle_video_measure import FIELDS
from battle_video_audio_audit import window_audit
from battle_video_review_context import audio_context, fast_labels


def integer(x):
    if type(x) is not int or x < 0:
        raise ValueError("expected a nonnegative integer microsecond timestamp")
    return x


def span(x):
    lo, hi = map(integer, x)
    if lo > hi:
        raise ValueError("invalid timestamp interval")
    return lo, hi


def distance(t, bounds):
    lo, hi = bounds
    return t - min(max(t, lo), hi)


def score(candidates, truth, reviewed, tolerance_us):
    """Maximize one-to-one matches, then minimize total distance to label intervals."""
    tolerance_us = integer(tolerance_us)
    reviewed = sorted(map(span, reviewed))
    truth = sorted(map(span, truth))
    if any(a[1] >= b[0] for a, b in zip(reviewed, reviewed[1:])):
        raise ValueError("overlapping reviewed windows")
    if any(not any(a <= lo <= hi <= b for a, b in reviewed) for lo, hi in truth):
        raise ValueError("event label outside jointly reviewed windows")
    raw = sorted(map(integer, candidates))
    times = [t for t in raw if any(a <= t <= b for a, b in reviewed)]
    starts = [a for a, _ in reviewed]
    regions = [bisect_right(starts, t) for t in times]
    if len(times) * len(truth) > 2_000_000:
        raise ValueError("evaluation span too large; split into reviewed clips")
    if not reviewed:
        return {"status": "unreviewed", "tp": None, "fp": None, "fn": None,
                "precision": None, "recall": None, "unscored_candidates": len(raw)}
    rows = [[(0, 0, 0)] * (len(times) + 1)]
    for bounds in truth:
        region = bisect_right(starts, bounds[0])
        row = [(0, 0, 0)]
        for j, time in enumerate(times, 1):
            options = [(*rows[-1][j][:2], 1), (*row[-1][:2], 2)]
            d = abs(distance(time, bounds))
            if d <= tolerance_us and regions[j - 1] == region:
                n, err, _ = rows[-1][j - 1]
                options.append((n + 1, err - d, 3))
            row.append(max(options))
        rows.append(row)
    i, j = len(truth), len(times)
    matched = []
    while i and j:
        action = rows[i][j][2]
        if action == 3:
            matched.append(distance(times[j - 1], truth[i - 1]))
            i -= 1
            j -= 1
        elif action == 1:
            i -= 1
        else:
            j -= 1
    tp = len(matched)
    return {"status": "scored", "tp": tp, "fp": len(times)-tp, "fn": len(truth)-tp,
            "precision": tp / len(times) if times else None,
            "recall": tp / len(truth) if truth else None,
            "unscored_candidates": len(raw)-len(times),
            "signed_interval_errors_us": list(reversed(matched)),
            "median_abs_interval_error_us": statistics.median(map(abs, matched)) if matched else None}


def coverage(measurement):
    # Coverage measures whether the tool emitted a readable estimate, not correctness.
    rows = measurement.get("frames", [])
    out = {}
    for field in FIELDS:
        missing = Counter()
        readable = vertical_readable = 0
        for row in rows:
            flags = row.get("quality_flags", [])
            if row["raw"][field] is not None:
                readable += 1
                continue
            if row.get("field_quality",{}).get(field,{}).get("display_depth_fraction") is not None:
                vertical_readable += 1
            tagged = next((x for x in flags if x.startswith("excluded_phase:")), None)
            field_quality = row.get("field_quality", {}).get(field, {})
            specific = [x for x in flags if x.startswith(f"{field}:")]
            reason = tagged or (specific[0].split(":", 1)[1] if specific else None)
            missing[reason or field_quality.get("reason") or "unknown"] += 1
        out[field] = {"readable": readable, "display_depth_readable": vertical_readable,
                      "total": len(rows), "missing_by_reason": dict(missing)}
    return out


def visible_hp_drops(measurement, field, minimum_drop=.025):
    # Measured display changes are not authoritative move actions.
    last = None
    times = []
    gap_ms = measurement["options"]["source_gap_ms"]
    for row in measurement["frames"]:
        current = row["raw"][field]
        t = round(row["t_seconds"] * 1_000_000)
        if current is None or row["phase"] is not None:
            last = None
            continue
        flags = row["quality_flags"]
        if last is not None and not any(
                f in flags for f in ("duplicate_source_pts", "source_pts_gap_candidate",
                                      "gap_between_sampled_frames", "gap_across_excluded_phase")):
            older_t, older = last
            if 0 < t - older_t <= gap_ms * 1000 and older - current >= minimum_drop:
                times.append(t)
        last = t, current
    return times


def frame_time(row):
    return integer(row["t_us"]) if "t_us" in row else round(row["t_seconds"] * 1_000_000)


def hud_binding(measurement, annotation):
    opts = measurement.get("options",{})
    lo = opts.get("start_ms",0)*1000
    hi = opts.get("end_ms")
    if hi is None:
        hi = max(map(frame_time, measurement["frames"]), default=lo) + 1
    else:
        hi *= 1000
    source = measurement.get("source_identity",{})
    ref = annotation.get("measurement_ref")
    if ref is None:
        return "legacy_unverified", 0, [(lo,hi)], (lo,hi)
    if not re.fullmatch(r"[0-9a-f]{64}",ref.get("sha256","")) or (
            ref.get("sha256")!=source.get("sha256") or
            ref.get("stream_index")!=source.get("stream_index") or
            type(ref.get("first_video_pts_us")) is not int or
            ref["first_video_pts_us"]!=source.get("first_video_pts_us") or
            source.get("measurement_time_reference")!="first_video_frame"):
        raise ValueError("HUD label source identity or first-frame PTS mismatch")
    origin = ref.get("label_time_reference")
    if origin not in ("first_video_frame","container_pts"):
        raise ValueError("HUD annotation must declare its time reference")
    shift = ref["first_video_pts_us"] if origin=="container_pts" else 0
    windows = [(a-shift,b-shift) for a,b in map(span,annotation.get("scored_ranges_us",[]))]
    windows.sort()
    if not windows or any(not 0<=a<b for a,b in windows) or any(a[1]>b[0] for a,b in zip(windows,windows[1:])):
        raise ValueError("strict HUD labels require explicit non-overlapping scored_ranges_us")
    return "verified_source_and_origin",shift,windows,(lo,hi)


def score_hud(measurement, annotation):
    if not annotation:
        return None
    binding,shift,scope,measurement_window = hud_binding(measurement,annotation)
    frames={}
    for row in measurement["frames"]:
        t=frame_time(row)
        frames.setdefault(t,[]).append(row)
    labelled=set()
    tolerances = annotation["tolerance_pp"]
    if any(type(tolerances.get(k)) not in (int, float) or not 0 <= tolerances[k] <= 100
           for k in ("hp", "gauge")):
        raise ValueError("invalid HUD tolerance")
    unsafe = Counter()
    results = {key: Counter() for key in FIELDS}
    errors = {key: [] for key in FIELDS}
    # Manual gauge depth is not the same observable as ring arc coverage.
    columns = {"player_hp_pct": "self_hp", "opponent_hp_pct": "opponent_hp",
               "fire_punch_fill_pct": "self_charge_1", "swift_fill_pct": "self_charge_2"}
    labels = annotation["columns"]
    if "charge_1_fill_pct" in labels:
        columns = {"player_hp_pct": "self_hp", "opponent_hp_pct": "opponent_hp",
                   "charge_1_fill_pct": "self_charge_1", "charge_2_fill_pct": "self_charge_2"}
    if len(labels) != len(set(labels)) or set(labels)-{"frame_index"} != {"frame_us", *columns}:
        raise ValueError("unexpected HUD label columns")
    for values in annotation["samples"]:
        if len(values) != len(labels):
            raise ValueError("incomplete HUD label row")
        sample = dict(zip(labels, values))
        t = integer(sample["frame_us"]) - shift
        index=integer(sample["frame_index"]) if "frame_index" in sample else None
        if (t,index) in labelled:
            raise ValueError("duplicate HUD label for the same time/frame")
        labelled.add((t,index))
        in_scope=any(a<=t<b for a,b in scope)
        if not in_scope:
            issue="outside_scored_scope"
        elif not measurement_window[0]<=t<measurement_window[1]:
            issue="measurement_window_excludes"
        elif not (choices:=frames.get(t)):
            issue="expected_frame_absent"
        else:
            if index is not None:
                choices=[row for row in choices if row.get("frame_index")==index]
            issue=("frame_index_time_conflict" if not choices else
                   "duplicate_timestamp_ambiguous" if len(choices)>1 else None)
        observed=choices[0] if issue is None else None
        for column, field in columns.items():
            value = sample[column]
            gauge = field.startswith("self_charge_")
            if not in_scope:
                results[field]["outside_scored_scope"] += 1
                continue
            quality = observed.get("field_quality", {}).get(field, {}) if observed else {}
            raw = (quality.get("display_depth_fraction") if gauge else
                   observed["raw"].get(field) if observed else None)
            if raw is not None and (type(raw) not in (int, float) or not 0 <= raw <= 1):
                raise ValueError("invalid HUD prediction fraction")
            if value is None:
                results[field]["truth_unknown"] += 1
                unsafe[field] += int(raw is not None)
                continue
            if type(value) not in (int, float) or not 0 <= value <= 100:
                raise ValueError("invalid HUD annotation percentage")
            if issue is not None:
                results[field][issue] += 1
                continue
            if gauge and raw is None and (bounds := quality.get("display_depth_bounds")):
                lo, hi = (100*p for p in bounds)
                tol = tolerances["gauge"]
                results[field]["interval_contains_truth" if lo <= value + tol and value - tol <= hi
                               else "interval_excludes_truth"] += 1
                continue
            if raw is None:
                flags = observed.get("quality_flags",[])
                reason = ("excluded_or_uncalibrated_frame" if observed.get("phase") is not None or
                          f"{field}:outside_calibrated_phase" in flags else
                          "incompatible_display_metric" if gauge and
                          (observed["raw"].get(field) is not None or
                           f"{field}:uncalibrated_display" in flags) else "detector_missing_value")
                results[field][reason] += 1
                continue
            error = raw * 100 - value
            errors[field].append(round(error, 4))
            results[field]["within_tolerance" if abs(error) <= tolerances["gauge" if gauge else "hp"] + 1e-12 else "outside_tolerance"] += 1
    report={}
    for k in FIELDS:
        r=results[k]
        total=sum(v for name,v in r.items() if name not in ("outside_scored_scope","truth_unknown"))
        report[k]={"source_binding":binding,"sample_outcomes":dict(r),
                   "eligible_known_labels":total, "assertions_on_unknown":unsafe[k],
                   "within_tolerance_rate":r["within_tolerance"]/total if total else None,
                   "within_or_interval_rate":(r["within_tolerance"]+r["interval_contains_truth"])/total if total else None,
                   "signed_errors_pp":errors[k],
                   "median_absolute_error_pp":statistics.median(map(abs,errors[k])) if errors[k] else None}
    return report



def score_reconstruction(inference, labeled_counts, unknown_windows=()):
    """Audit annotated spans separately; never add these to automatic accuracy."""
    data = inference["reconstruction"]
    windows = []
    previous = -1
    for part in data.get("segments", [data]):
        anchors, result = part["anchors"], part["result"]
        if len(anchors) < 2:
            raise ValueError("insufficient reconstruction anchors")
        a, b = integer(anchors[0][0]), integer(anchors[-1][0])
        length = integer(result["turns"])
        if not (previous <= a < b and 1 <= length <= 60 and
                integer(anchors[-1][1])-integer(anchors[0][1]) == length):
            raise ValueError("invalid or overlapping reconstruction spans")
        previous = b
        if (result["status"] != "ok" or result["rules"] != "current" or
                inference.get("declared_gamemaster_verified") is not True):
            continue
        estimates = {}
        for side in ("self", "opponent"):
            lo, hi = span(result[side]["count"])
            if hi > length:
                raise ValueError("count exceeds reconstruction length")
            # A min/max interval is diagnostic. A start is never a hit.
            estimates[side] = {"status":"conditional_unique" if lo == hi else "unresolved",
                               "candidate_counts":list(range(lo,hi+1))}
        windows.append({"from_ms":a, "to_ms":b, "inference":estimates})
    report = score_counts({"windows":windows}, labeled_counts, unknown_windows)
    return {**report, "eligible_for_automatic_accuracy":False, "scope":"annotated_full_spans"}


def automatic_counts(features):
    """Read only detector-produced intervals, never infer hits from candidate peaks or label boundaries."""
    output = features.get("automatic_fast_counts")
    if output is None:
        return {"windows":[]}
    if (not isinstance(output, dict) or output.get("input") != "video_only" or
            not isinstance(output.get("method"), str) or not output["method"].strip() or
            not isinstance(output.get("intervals"), list)):
        raise ValueError("expected a video-only count detector")
    lo, hi = span(features["window_ms"])
    windows = []
    for row in output["intervals"]:
        a, b = span(row["window_ms"])
        if not lo <= a < b <= hi or row["side"] not in ("self", "opponent"):
            raise ValueError("invalid automatic count span or side")
        count = integer(row["hits"])
        windows.append(dict(from_ms=a, to_ms=b, inference={
            row["side"]: dict(status="automatic_exact", candidate_counts=[count])}))
    return {"windows":windows}


def count_labels(labels, window_ms):
    """Resolve countable and unknown intervals using only the label file."""
    for key in ("fast_counts", "fast_episode_windows", "fast_unknown_windows"):
        if key in labels and type(labels[key]) is not list:
            raise ValueError("expected a list of fast count labels")
    episodes = fast_labels(labels["fast_episode_windows"]) if "fast_episode_windows" in labels else None
    known = labels.get("fast_counts", [])
    unknown = list(labels.get("fast_unknown_windows", []))
    if episodes is not None:
        if known:
            raise ValueError("use explicit episode reviews or legacy count labels, not both")
        known = episodes["countable"]
        unknown.extend({**row, "reason":row["reasons"][0]} for row in episodes["unscored"])
    lo, hi = span(window_ms)
    for row in [*known, *unknown]:
        a, b = span(row["window_ms"])
        if not lo <= a < b <= hi:
            raise ValueError("count window outside feature span")
    return known, unknown, episodes


def score_counts(inference, labeled_counts, unknown_windows=(), *, exact_status="conditional_unique"):
    from battle_video_review_context import UNKNOWN_STATES
    sides = ("self", "opponent")
    estimates = {}
    assertions = {s: [] for s in sides}
    for window in inference["windows"]:
        a, b = span([window["from_ms"], window["to_ms"]])
        for side, data in window["inference"].items():
            key = (a, b, side)
            if side not in sides or a == b or key in estimates:
                raise ValueError("invalid or duplicate fast count prediction")
            values = data.get("candidate_counts", [])
            if not isinstance(values, list) or len({integer(v) for v in values}) != len(values):
                raise ValueError("invalid or duplicate candidate count")
            if data.get("status") == exact_status and len(values) != 1:
                raise ValueError("unique count requires one value")
            if data.get("status") == exact_status:
                assertions[side].append((a, b))
            estimates[key] = data

    totals = dict.fromkeys(("matched_exact", "overcount", "undercount",
                            "interval_contains_truth", "interval_excludes_truth", "unresolved"), 0)
    by_side = {s: {"counts": totals.copy(), "windows": 0, "assertions_on_unknown": 0,
                   "exact_rate": None} for s in sides}
    scopes = {s: [] for s in sides}
    reasons = Counter()
    for hidden, rows in ((True, unknown_windows), (False, labeled_counts)):
        for row in rows:
            a, b = span(row["window_ms"])
            side = row["side"]
            if side not in sides or a >= b:
                raise ValueError("invalid fast count side or window")
            if any(max(a, c) < min(b, d) for c, d in scopes[side]):
                raise ValueError("count truth overlaps another window for the same side")
            scopes[side].append((a, b))
            estimate = estimates.get((a, b, side), {})
            values = estimate.get("candidate_counts", [])
            unique = estimate.get("status") == exact_status
            part = by_side[side]
            if hidden:
                reason = row.get("reason")
                if reason not in UNKNOWN_STATES | {"actor_unattributed", "hit_unobservable",
                                                   "motion_overlap", "video_gap", "timing_unknown"}:
                    raise ValueError("unknown count interval requires a supported reason")
                reasons[reason] += 1
                if row.get("count") is not None:
                    raise ValueError("unknown count interval cannot include a count")
                part["assertions_on_unknown"] += int(any(a < d and c < b for c, d in assertions[side]))
                continue
            true = integer(row["count"])
            if unique:
                outcome = ("matched_exact" if values[0] == true else
                           "overcount" if values[0] > true else "undercount")
            elif values and estimate.get("status") != "contradiction":
                outcome = "interval_contains_truth" if true in values else "interval_excludes_truth"
            else:
                outcome = "unresolved"
            totals[outcome] += 1
            part["counts"][outcome] += 1
            part["windows"] += 1
            part["exact_rate"] = part["counts"]["matched_exact"] / part["windows"]
    return {"status": "scored" if labeled_counts else "unreviewed", "windows": len(labeled_counts),
            "counts": totals if labeled_counts else None, "by_side": by_side,
            "not_scored_unknown": dict(reasons)}


EVENT_KINDS = {"shield_visible", "move_title_visible", "opponent_hp_drop",
               "self_hp_drop", "classified_audio_effect", "fast_hit_confirmed",
               "result_win", "result_loss", "result_draw", "result_interrupt", "result_unknown"}
EVENT_KINDS.update(f"{side}_{event}" for side in ("self", "opponent")
                   for event in ("fast_start", "fast_hit", "fast_cancel", "switch", "shield"))


def relative_event_labels(labels, source):
    """Normalize once for both scoring and the visual references in audio review."""
    result = {}
    for name, item in labels.get("event_labels", {}).items():
        clock = item.get("label_time_reference", labels.get("label_time_reference", "first_video_frame"))
        if "label_time_reference" in labels and labels["label_time_reference"] != clock:
            raise ValueError("conflicting event label time references")
        if clock == "first_video_frame":
            result[name] = item
            continue
        if clock != "container_pts":
            raise ValueError("unsupported event label time reference")
        if (not source or source != labels.get("source_identity") or
                not re.fullmatch("[a-f0-9]{64}", source.get("sha256", "")) or
                type(source.get("stream_index")) is not int or
                type(source.get("first_video_pts_us")) is not int or
                source.get("measurement_time_reference") != "first_video_frame"):
            raise ValueError("container event labels require the same source identity and first-frame PTS")
        shift = source["first_video_pts_us"]
        normalized = dict(item, label_time_reference="first_video_frame")
        for field in ("events_us", "reviewed_us"):
            normalized[field] = []
            for a, b in item.get(field, []):
                if type(a) is not int or type(b) is not int:
                    raise ValueError("event timestamps must be integer microseconds")
                normalized[field].append([a-shift, b-shift])
        result[name] = normalized
    return result


def score_event_classes(event_data, event_labels, window, tolerance_us):
    output = {}
    for name, annotation in event_labels.items():
        if name not in EVENT_KINDS:
            raise ValueError(f"unsupported event class: {name}")
        windows = annotation.get("reviewed_us", [])
        truth = annotation.get("events_us", [])
        if annotation.get("label_time_reference", "first_video_frame") != "first_video_frame":
            raise ValueError("normalize event labels to the first video frame before scoring")
        if any(a >= window[1] for a, _ in map(span, truth)):
            raise ValueError("event label outside the half-open feature window")
        visibility = annotation.get("visibility", "unspecified")
        if not isinstance(visibility, str) or not visibility.strip():
            raise ValueError("expected a visibility label")
        if any(not window[0]<=a<=b<=window[1] for a,b in map(span,windows)):
            raise ValueError("reviewed event window outside feature span")
        detector = event_data.get(name)
        if detector is None:
            # Missing predictions must not bypass validation of the locked truth.
            score([], truth, windows, tolerance_us)
            output[name] = {**score([],[],[],0),"status":"detector_unavailable"}
        else:
            raw = detector["candidates_us"]
            times = [t for t in raw if window[0] <= integer(t) < window[1]]
            output[name] = {**score(times,truth,windows,tolerance_us),"candidate_method":detector["method"]}
            output[name]["unscored_candidates"] += len(raw) - len(times)
        output[name].update(visibility=visibility, truth_count=len(truth))
    return output


def evaluate(features, labels, tolerance_us, thresholds, measurement=None, inference=None, review_radius_us=None):
    if labels.get("schema") != "battle_video_labels_v1":
        raise ValueError("unsupported independent label schema")
    if features.get("schema") != "battle_video_features_v1":
        raise ValueError("unsupported feature schema")
    sources = [v.get("source_identity") for v in (labels, features, measurement, inference) if v is not None]
    declared = [v for v in sources if v is not None]
    if declared and any(v != declared[0] for v in declared):
        raise ValueError("source identity mismatch between inputs")
    if (inference is not None or "automatic_fast_counts" in features) and any(labels.get(key) for key in (
            "fast_counts", "fast_episode_windows", "fast_unknown_windows")):
        if len(declared) != len(sources) or not re.fullmatch("[0-9a-f]{64}", declared[0].get("sha256", "")):
            raise ValueError("count scoring requires source identity on all inputs")
        if (type(declared[0].get("stream_index")) is not int or
                type(declared[0].get("first_video_pts_us")) is not int or
                declared[0].get("measurement_time_reference") != "first_video_frame"):
            raise ValueError("incomplete source identity")
    channels = labels.get("channels", {})
    streams = {
        "vision": ([r["t_us"] for r in features["video"] if r["visual_candidate"]], True),
        "audio": (features["audio"]["candidates_t_us"], features["audio"]["status"] == "present"),
    }
    for v in thresholds:
        if not math.isfinite(v) or not 0 < v <= 1:
            raise ValueError("threshold outside (0,1]")
        streams[f"vision@{v:g}"] = ([r["t_us"] for r in features["video"]
                                    if r["visual_delta"] is not None and r["visual_delta"] >= v], True)
    if measurement is not None:
        for field in ("self_hp", "opponent_hp"):
            observed = measurement["frames"]
            subject = channels.get(field, {})
            eligible = subject.get("reviewed_us", [])
            start = measurement["options"]["start_ms"] * 1000
            end_ms = measurement["options"]["end_ms"]
            end = end_ms * 1000 if end_ms is not None else max(
                (round(row["t_seconds"] * 1_000_000) for row in observed), default=start)
            if any(not start <= a <= b <= end for a, b in map(span, eligible)):
                raise ValueError("reviewed HUD window outside measurement span")
            streams[field] = (visible_hp_drops(measurement, field), True)
    result = {"schema": "battle_video_evaluation_v1", "tolerance_us": tolerance_us, "channels": {}}
    coverage_window = tuple(int(x * 1000) for x in features["window_ms"])
    for name, (candidates, available) in streams.items():
        anno = channels.get(name.split("@")[0], {})
        windows = anno.get("reviewed_us", [])
        if any(not coverage_window[0] <= a <= b <= coverage_window[1] for a, b in map(span, windows)):
            raise ValueError("reviewed window outside feature extraction span")
        item = score(candidates, anno.get("events_us", []) if available else [],
                     windows if available else [], tolerance_us)
        if not available:
            item["status"] = "source_unavailable"
        result["channels"][name] = item
    if measurement is not None:
        result["hud"] = coverage(measurement)
        result["hud_accuracy"] = score_hud(measurement, labels.get("manual_hud"))
    countable, hidden, new_fast = count_labels(labels, features["window_ms"])
    if new_fast is not None:
        result["fast_episode_review"] = {**new_fast,"prediction_available":inference is not None}
    if inference is not None or countable or hidden:
        result["fast_counts"] = score_counts(inference or {"windows":[]}, countable, hidden)
        # The offline scenario supplies human-selected windows, combatants and moves.
        # Keep the legacy diagnostic, including its assertions on unobservable spans.
        result["fast_counts"]["eligible_for_automatic_accuracy"] = False
        result["automatic_fast_counts"] = score_counts(
            automatic_counts(features), countable, hidden, exact_status="automatic_exact")
        if inference and "reconstruction" in inference:
            result["conditional_reconstruction"] = score_reconstruction(inference, countable, hidden)
    if "event_labels" in labels:
        source = features.get("source_identity")
        if (source and "video_origin_source_pts_us" in features and
                features["video_origin_source_pts_us"] != source.get("first_video_pts_us")):
            raise ValueError("inconsistent event video origin")
        events = relative_event_labels(labels, source)
        event_data = dict(features.get("event_candidates", {}))
        if measurement is not None:
            for side in ("opponent", "self"):
                event_data[f"{side}_hp_drop"] = {"candidates_us":visible_hp_drops(measurement, f"{side}_hp"),
                                                "method":"displayed_hp_decline"}
        result["event_classes"] = score_event_classes(event_data,events,coverage_window,tolerance_us)
    if "audio_audit_windows" in labels:
        result["audio_audit"] = window_audit(features["audio"], labels["audio_audit_windows"],
                                              coverage_window, span, score, tolerance_us)
    if review_radius_us is not None:
        result["audio_review"] = audio_context(features, events if "event_labels" in labels else {}, review_radius_us)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--features", type=Path, required=True)
    p.add_argument("--labels", type=Path, required=True)
    p.add_argument("--measurement", type=Path)
    p.add_argument("--inference", type=Path)
    p.add_argument("--audio-review-radius-us", type=int)
    p.add_argument("--threshold", type=float, action="append", default=[])
    p.add_argument("--tolerance-us", type=int, default=50000)
    args = p.parse_args()
    try:
        parsed = lambda pth: json.loads(pth.read_text())
        data = evaluate(parsed(args.features), parsed(args.labels), args.tolerance_us,
                        args.threshold, parsed(args.measurement) if args.measurement else None,
                        parsed(args.inference) if args.inference else None, args.audio_review_radius_us)
        print(json.dumps(data, indent=2))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(f"Cannot score battle video: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
