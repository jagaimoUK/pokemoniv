"""Private, read-only coverage audit before using observed match records."""
from collections import Counter
from collections.abc import Mapping


BASIS = {"manual": "owner_attestation", "video": "recording_permission",
         "public": "reuse_permission"}
ACTIVE_STATES = ("approved", "revoked", "unreviewed")
KNOWN_OUTCOME = {"win", "loss", "draw"}


def coverage(window, reviews):
    """Use only an authenticated owner's material and registry resolved server-side.

    Input is a normalized match-observation-window-v1 snapshot from the
    trusted caller; do not accept raw request windows or raw permissions.
    An approved registry entry documents scope already checked elsewhere, never
    infers consent from a file URL, the source enum, or this report. Its only
    purpose here is research eligibility, with no import, export, or save action.
    """
    if not isinstance(reviews, Mapping):
        raise ValueError("trusted source review mapping required")
    if not isinstance(window, Mapping) or window.get("schema") != "match-observation-window-v1":
        raise ValueError("normalized observation window required")
    groups = window
    summary = {}
    for group in ("observed", "simulated"):
        counts = Counter()
        for bucket in ("records", "undated"):
            for item in groups[group][bucket]:
                record, ref = item["record"], item["source_ref"]
                source = record["source"]
                counts[f"{source}:{bucket}"] += 1
                if (group == "simulated") != (source == "simulation"):
                    raise ValueError("source and normalized observation group conflict")
                if group == "simulated":
                    counts["excluded_simulation"] += 1
                    continue
                if source not in BASIS:
                    raise ValueError("invalid normalized observation source")
                if not ref:
                    counts["missing_source_reference"] += 1
                    continue
                review = reviews.get(ref)
                if review is None:
                    counts["unreviewed_source"] += 1
                    continue
                if (not isinstance(review, Mapping) or review.get("source") != source
                        or review.get("basis") != BASIS[source]
                        or review.get("scope") != "match_research"
                        or review.get("state") not in ACTIVE_STATES):
                    counts["scope_or_basis_mismatch"] += 1
                    continue
                if review["state"] != "approved":
                    counts["revoked_source" if review["state"] == "revoked" else "unreviewed_source"] += 1
                    continue
                counts["source_approved"] += 1
                if bucket == "undated":
                    counts["approved_undated"] += 1
                elif record["outcome"] not in KNOWN_OUTCOME:
                    counts["approved_without_completed_outcome"] += 1
                else:
                    counts["eligible_descriptive_outcome"] += 1
                    if record["league"] is None or record["season"] is None:
                        counts["eligible_missing_league_or_season"] += 1
        summary[group] = dict(sorted(counts.items()))
    return {"schema": "match-research-source-coverage-v1", "period": groups["period"], **summary}
