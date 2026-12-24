"""Prepare an unapproved, immutable catalog review package without live writes.

Expected digests must come from independently verified release inputs, not
candidate content, including the exact previous catalog and pinned manifest.
This module deliberately has no approval store or publication endpoint.
"""
from dataclasses import dataclass
from tools.verify_flashcard_catalog import (
    canonical, load, require, sha, review_receipt, verify_review,
)


@dataclass(frozen=True)
class ReviewStage:
    candidate: bytes
    previous_sha256: str
    manifest_sha256: str
    proposed_receipt: bytes


def prepare_stage(candidate, previous, raw, manifest, *,
                  expected_previous_sha256, expected_manifest_sha256):
    # Freeze the inputs before any parsing and verify trusted anchors.
    require(type(candidate) is bytes and type(previous) is bytes, "catalog bytes required")
    manifest = load(canonical(manifest))
    raw = dict(raw)
    require(sha(previous) == expected_previous_sha256, "previous catalog anchor mismatch")
    require(sha(canonical(manifest)) == expected_manifest_sha256, "manifest anchor mismatch")
    receipt = review_receipt(candidate, previous, raw, manifest)
    require(not receipt["coverage"]["preset_unusable_rows"], "staging blocked: unusable preset rows")
    return ReviewStage(candidate, expected_previous_sha256,
                       expected_manifest_sha256, canonical(receipt))


def verify_reviewed_stage(stage, current_previous, raw, manifest, *,
                          independently_reviewed_receipt,
                          expected_reviewed_receipt_sha256):
    """Check a trusted external review and stale baseline; no writes.

    Caller must authenticate the independent receipt digest at a separate
    release boundary. A receipt or digest from the staging actor cannot
    establish approval. This does not confer publish permission.
    """
    require(type(stage) is ReviewStage, "invalid stage")
    require(type(independently_reviewed_receipt) is bytes, "review receipt required")
    require(sha(independently_reviewed_receipt) == expected_reviewed_receipt_sha256,
            "independent receipt anchor mismatch")
    require(sha(current_previous) == stage.previous_sha256, "stale previous catalog")
    require(sha(canonical(manifest)) == stage.manifest_sha256, "stale manifest")
    require(independently_reviewed_receipt == stage.proposed_receipt, "reviewed bytes differ from stage")
    expected = verify_review(stage.candidate, current_previous, raw, manifest,
                             load(independently_reviewed_receipt))
    require(not expected["coverage"]["preset_unusable_rows"], "review blocked: unusable preset rows")
    return expected
