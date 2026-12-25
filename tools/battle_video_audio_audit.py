"""Audit game-recording audio without equating transient timing with source identity."""
import math
import statistics


def window_audit(audio, records, clip, span, score, tolerance):
    groups = {}
    bounds = []
    for record in records:
        name = record["group"]
        if name not in {"shield_scene", "unrelated_control"}:
            raise ValueError("unsupported audio review group")
        start, end = span(record["reviewed_us"])
        if not clip[0] <= start < end <= clip[1]:
            raise ValueError("audio review outside feature span")
        if any(a <= end and start <= b for a, b in bounds):
            raise ValueError("overlapping audio review windows")
        bounds.append((start, end))
        reviewed = record["transient_reviewed"]
        if type(reviewed) is not bool or (not reviewed and "transients_us" in record):
            raise ValueError("unreviewed audio cannot provide truth, including an empty list")
        if reviewed and "transients_us" not in record:
            raise ValueError("reviewed audio requires explicit transient truth")
        identity = record.get("source_identity", "unknown")
        if identity not in {"unknown", "masked", "separately_verified"}:
            raise ValueError("invalid source-identity review")
        evidence = record.get("independent_source_evidence")
        if identity == "separately_verified" and (not isinstance(evidence, str) or not evidence.strip()):
            raise ValueError("independent source evidence is required")
        frames = [r for r in audio.get("frames", []) if start <= r["t_us"] <= end]
        levels = sorted(float(r["rms_dbfs"]) for r in frames)
        if any(not math.isfinite(x) for x in levels):
            raise ValueError("non-finite audio level")
        candidates = [t for t in audio.get("candidates_t_us", []) if start <= t <= end]
        stamps = sorted(r["t_us"] for r in frames)
        gaps = sum(bool(r.get("gap_before")) for r in frames)
        gaps += sum(not 0 < b-a <= 22_000 for a, b in zip(stamps, stamps[1:]))
        available = (audio["status"] in {"present", "silent"} and len(frames) >= 2 and not gaps
                     and stamps[0] - start <= 22_000
                     and end - stamps[-1] <= 22_000)
        status = "usable" if available else "insufficient_decoded_coverage"
        transient = (score(candidates, record["transients_us"], [(start,end)], tolerance)
                     if available and reviewed else None)
        groups.setdefault(name, []).append({
            "reviewed_us": [start, end], "decoded_status": status,
            "generic_candidate_count": len(candidates),
            "generic_rate_per_second": len(candidates) * 1e6 / (end-start) if available else None,
            "blocks": len(levels), "gaps": gaps,
            "mix_p20_dbfs": levels[int(.2*(len(levels)-1))] if levels else None,
            "mix_median_dbfs": statistics.median(levels) if levels else None,
            "mix_peak_block_dbfs": levels[-1] if levels else None,
            "transient_reviewed": reviewed, "generic_transient_score": transient,
            "source_identity": identity, "source_identity_score": None,
        })
    return groups
