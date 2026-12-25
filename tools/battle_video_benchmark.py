"""Lock private labels before reading predictions. No automatic certification."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from statistics import mean, median

from battle_video_score import count_labels, evaluate, relative_event_labels, score_counts, score_event_classes, FIELDS

SPLITS = ("development", "calibration", "frozen")
METRICS = (*FIELDS, "self_fast", "opponent_fast")


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def rate(hits, n):
    if not n:
        return dict(hits=0, n=0, fraction=None, wilson95=None)
    z = 1.95996398454
    p = hits/n
    scale = 1 + z*z/n
    center = (p+z*z/(2*n))/scale
    radius = z*math.sqrt((p*(1-p)+z*z/(4*n))/n)/scale
    return dict(hits=hits, n=n, fraction=p,
                wilson95=[max(0, center-radius), min(1, center+radius)])


def lock(folder):
    # The operator supplies one canonical game key across clips and re-encodes.
    data = (folder/"ledger.json").read_bytes()
    ledger = json.loads(data)
    require(ledger["schema"] == "battle_video_ledger_v1" and ledger["games"], "empty or unknown ledger")
    require(type(ledger["tolerance_us"]) is int and ledger["tolerance_us"] >= 0, "event tolerance")
    groups, hashes, seen = {}, {}, set()
    digest = sha256(data)
    cases = []
    for g in ledger["games"]:
        key, split = g["game"], g["split"]
        require(re.fullmatch(r"[A-Za-z0-9_-]{1,48}", key) and key not in seen, "duplicate or invalid game")
        seen.add(key)
        require(split in SPLITS and g["session"] and g["family"] and g["label_version"], "missing provenance")
        require(isinstance(g["strata"], list) and all(isinstance(t, str) and t for t in g["strata"]),
                "invalid strata")
        if split == "frozen":
            require(g["real"] is True and g["human_blind"] is True and g["adjudicated"] is True and
                    g["used_for_tuning"] is False and g["strata"], "ineligible frozen case")
        blob = (folder/key/"labels.json").read_bytes()
        digest.update(sha256(blob).digest())
        labels = json.loads(blob)
        ident = labels["source_identity"]
        source = ident["sha256"]
        require(re.fullmatch("[a-f0-9]{64}", source) and type(ident["stream_index"]) is int
                and type(ident["first_video_pts_us"]) is int
                and ident["measurement_time_reference"] == "first_video_frame", "invalid origin")
        for group in [("session", g["session"]), ("family", g["family"]), ("file", source)]:
            require(groups.setdefault(group, split) == split, "recording crosses splits")
        a, b = g["window_ms"]
        require(type(a) is int and type(b) is int and 0 <= a < b, "invalid scope")
        if "event_labels" in labels:
            score_event_classes({}, relative_event_labels(labels, ident), [a*1000,b*1000], ledger["tolerance_us"])
        known, unknown, _ = count_labels(labels, (a,b))
        score_counts({"windows":[]}, known, unknown)
        spans = hashes.setdefault(source, [])
        require(not any(a < end and start < b for start, end in spans), "duplicate source window")
        spans.append((a,b))
        hud = labels.get("manual_hud")
        if hud is not None:
            require(hud["tolerance_pp"] == {"hp":3, "gauge":6}, "thresholds changed")
            ref = hud["measurement_ref"]
            require(all(ref[k] == v for k, v in ident.items() if k != "measurement_time_reference"),
                    "label identity mismatch")
            shift = ident["first_video_pts_us"] if ref["label_time_reference"] == "container_pts" else 0
            require(all(a*1000 <= lo-shift < hi-shift <= b*1000 for lo,hi in hud["scored_ranges_us"]),
                    "HUD scope outside game")
            tcol = hud["columns"].index("frame_us")
            require(all(any(lo <= row[tcol] < hi for lo,hi in hud["scored_ranges_us"])
                        for row in hud["samples"]), "HUD sample outside locked scope")
        cases.append((g, labels))
    return digest.hexdigest(), ledger["tolerance_us"], cases


def event_summary(rows):
    """Pool individual detections. Missing detectors are a separate coverage gap."""
    scored = [r for r in rows if r["status"] == "scored"]
    tp, fp, fn = (sum(r[k] for r in scored) for k in ("tp", "fp", "fn"))
    errors = [e for r in scored for e in r["signed_interval_errors_us"]]
    return dict(
        scored_games=len(scored),
        unreviewed_games=sum(r["status"] == "unreviewed" for r in rows),
        unavailable_games=sum(r["status"] == "detector_unavailable" for r in rows),
        unavailable_truth=sum(r["truth_count"] for r in rows if r["status"] == "detector_unavailable"),
        unscored_candidates=sum(r["unscored_candidates"] for r in rows),
        tp=tp if scored else None, fp=fp if scored else None, fn=fn if scored else None,
        precision=tp/(tp+fp) if tp+fp else None, recall=tp/(tp+fn) if tp+fn else None,
        median_signed_interval_error_us=median(errors) if errors else None,
        median_abs_interval_error_us=median(map(abs, errors)) if errors else None,
    )


def event_metrics(games):
    groups = defaultdict(lambda: defaultdict(list))
    for game in games.values():
        for name, row in game["events"].items():
            groups[name][row["visibility"]].append(row)
    metrics = {}
    for name, by_visibility in groups.items():
        metrics[name] = event_summary([row for group in by_visibility.values() for row in group])
        metrics[name]["by_visibility"] = {k:event_summary(rows) for k,rows in by_visibility.items()}
    return metrics


def match_distribution(rows):
    fractions = [r["fraction"] for r in rows if r["n"]]
    return dict(games_without_labels=len(rows)-len(fractions),
                games_at_or_above_95=sum(value >= .95 for value in fractions),
                games_below_95=sum(value < .95 for value in fractions),
                mean=mean(fractions) if fractions else None,
                median=median(fractions) if fractions else None,
                minimum=min(fractions, default=None), maximum=max(fractions, default=None))


def summarize(folder, expected, split, revision):
    actual, tolerance, cases = lock(folder)
    require(expected == actual, "label or ledger changed")
    require(re.fullmatch("[a-f0-9]{40}", revision), "declare exact code revision")
    totals = {k:Counter() for k in METRICS}
    coverage = Counter()
    results, events = {}, defaultdict(Counter)
    for g, labels in cases:
        if g["split"] != split:
            continue
        key = g["game"]
        root = folder/key
        def prediction(name):
            data = json.loads((root/(name+".json")).read_bytes())
            require(data["source_identity"] == labels["source_identity"], "different prediction source")
            return data
        features = prediction("features")
        require(features["window_ms"] == g["window_ms"], "feature scope differs from locked scope")
        hud = prediction("observations") if "manual_hud" in labels else None
        inference = prediction("inference") if (root/"inference.json").exists() else None
        report = evaluate(features, labels, tolerance, [], hud, inference)
        metrics = {}
        for name in METRICS:
            if name in FIELDS:
                row = (report.get("hud_accuracy") or {}).get(name, {})
                counts = row.get("sample_outcomes", {})
                n, hits = row.get("eligible_known_labels",0), counts.get("within_tolerance",0)
            else:
                row = report.get("automatic_fast_counts",{}).get("by_side",{}).get(name[:-5],{})
                counts = row.get("counts",{})
                n, hits = row.get("windows",0), counts.get("matched_exact",0)
            unsafe = row.get("assertions_on_unknown",0)
            metrics[name] = dict(**rate(hits,n), outcomes=counts, assertions_on_unknown=unsafe)
            totals[name].update(hits=hits, n=n, games_with_labels=int(n>0), assertions_on_unknown=unsafe)
        for event, stats in report.get("event_classes", {}).items():
            if stats["status"] == "scored":
                events[event].update({k:stats[k] for k in ("tp","fp","fn")})
            events[event][stats["status"]] += 1
        coverage.update(set(g["strata"]))
        results[key] = dict(metrics=metrics, events=report.get("event_classes",{}),
                            conditional_fast_counts=report.get("fast_counts") if inference else None,
                            conditional_reconstruction=report.get("conditional_reconstruction"),
                            count_unknown=report.get("fast_counts",{}).get("not_scored_unknown",{}),
                            label_version=g["label_version"], strata=g["strata"])
    require(results, "no games in requested split")
    summary = {k:dict(**rate(c["hits"],c["n"]), games_with_labels=c["games_with_labels"],
                      assertions_on_unknown=c["assertions_on_unknown"],
                      by_game=match_distribution([game["metrics"][k] for game in results.values()]))
               for k,c in totals.items()}
    return dict(schema="battle_video_cohort_v1", split=split, ledger_sha256=actual,
                declared_revision=revision, event_tolerance_us=tolerance,
                games=results, metrics=summary, events=events, event_metrics=event_metrics(results), strata=coverage,
                frozen_game_count=len(results) if split == "frozen" else 0,
                insufficient_metrics=[k for k,r in summary.items() if r["games_with_labels"] < 30 or
                                      r["fraction"] is None or r["fraction"] < .95],
                metrics_with_assertions_on_unknown=[k for k,r in summary.items() if r["assertions_on_unknown"]],
                certification="requires_independent_review")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seal")
    parser.add_argument("--split", choices=SPLITS)
    parser.add_argument("--revision")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if not any((args.seal, args.split, args.revision, args.output)):
            print(lock(args.folder)[0])
        else:
            require(all((args.seal, args.split, args.revision, args.output)), "supply all scoring options")
            result = summarize(args.folder, args.seal, args.split, args.revision)
            with args.output.open("x", encoding="utf-8") as out:
                json.dump(result, out, allow_nan=False, indent=2)
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        parser.error("Check private ledger and local predictions: "+type(exc).__name__)
