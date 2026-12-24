# Flashcard catalog review-to-publish boundary (isolated design, not enabled)

## Existing paths and constraints

- `tools/build_flashcard_catalog.py` still has the historical developer build
  path which writes the checkout's `data/flashcard_catalog.json`. The isolated
  `--review-only` path writes only a candidate and an unapproved receipt to a
  new directory. Neither path grants release authority.
- `.github/workflows/pvpoke-event-sync.yml` and its tool generate upstream
  data **draft proposals**, with manual source review required; they do not
  deploy. They are not an approval service for a flashcard candidate.
- `pvpoke_flashcards.public_catalog()` is a cached read of the packaged
  catalog. A successful filesystem swap alone is not proof that a running
  Web process, offline Android data, or a deployed image has updated.
- Do not connect this prototype to the legacy CLI, scheduler, runtime data
  path, production deployment, or existing protected Drafts. No network,
  credential, live file, or published catalog changes are part of the proof.

## Proposed separate approval and publication

1. Producer reads frozen source bytes, builds a new review package, and
   proposes the candidate, manifest and receipt. Store exact SHA256 digests
   of candidate, canonical manifest, receipt, and previous catalog. The
   producer has no release authority; its own receipt/digest or CI success
   is **never** approval.
2. An independently authorized reviewer checks the complete actual source
   changes, source repository/path/commit bytes, newly usable or removed
   entries, released/unreleased status, distinct Japanese aliases and move
   IDs, and singleton moves. Review the exact candidate head, not a floating
   PR or stale commit; explicitly approve the above digests and target
   repository/base. Any changed candidate, source, receipt, or baseline
   requires fresh review. Record reasons and evidence. A self-review,
   arbitrary command-line hash, or uploaded receipt cannot confer authority.
3. Prefer an authorized protected-branch merge of the exact reviewed draft
   proposal over a direct disk publisher: the trusted controller must read
   the independent review from the service itself, validate the repository,
   target ref, reviewed commit, effective non-dismissed review state,
   authorized independent reviewer identity and matching digests, and
   successful required checks at the exact final head. A candidate-supplied
   reviewer name or token is not proof. If the repo does not enforce these
   conditions, retain the current manual owner approval path. Do not
   manufacture approval or change branch protection. Actual authorization
   provider/role and policy are not established in this isolated task.
4. Re-read the target main/ref and baseline from trusted state immediately
   before a conditional atomic commit/ref update; reject if either differs
   from the reviewed baseline. Do not force, retry blindly, or merge a newer
   revision against a stale review. The Git commit can carry the catalog and
   its provenance/review evidence together, so no independently mutable
   second catalog/receipt file is a publication authority. Only a separate
   authorized release may run the normal verified deployment procedure.
5. If a future controlled local replacement is needed before packaging,
   use one exclusive writer domain (the legacy CLI must not write there).
   Hold a stable sidecar lock on the file for the complete baseline read,
   receipt verification, candidate write, and replacement. The candidate
   temporary file must share the target filesystem; write/flush/fsync it,
   read back the exact expected bytes, replace atomically, then fsync the containing directory on supported
   systems. Never delete the previous file before replacement. Read errors
   or validation failures fail closed. Retain a recoverable independently
   verified previous revision. A failure before replace retains the old
   file; a failure after replace may leave the new file visible but its
   crash durability unconfirmed. Reinspect and reconcile, never report a
   clean failure or automatically retry. Filesystem advisory locks only
   coordinate cooperating writers, not hostile or legacy direct writes.

## Evidence and remaining conditions

`tests/test_flashcard_publish_boundary.py` is a test-only file-mechanics
proof against temporary synthetic fixtures. It has no runtime entry point,
production target, privileged reviewer integration, or credential. Matching
receipt bytes in a synthetic test demonstrate data binding, not authorization.
The fixture proof uses POSIX locking/atomic replacement and tests stale
baseline, substituted receipt, two independent candidate attempts, partial
read/write, mid-write, silent short-write, detected out-of-band baseline change and replace failure, and ambiguous post-replace failure.

Next: verify the actual independent reviewer/approval path and protection
rules, validate official release evidence and missing catalog cases,
independently review this implementation choice, and run the final exact
candidate CI. Actual Git merge, runtime replacement, crash durability,
Windows/NFS behavior, cache invalidation, and production deployment remain
unverified; the isolated test neither starts nor authorizes them.
