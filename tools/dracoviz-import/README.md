# Dracoviz visible-page observation prototype

Scope: an inert DOM adapter only. This is not an application import route,
browser extension, authenticated connector, or automated browser service.
It performs no network or storage operations and does not read hidden data.
Use the normal site/browser path with the user's authorization.

The snapshot uses the provider's native tournament identifier. Participant
indices are unique only within that snapshot, not persistent account IDs.
Do not bind accounts by display name or generate PGTM UUIDs for this source.
Raw CP and move labels (including no icon, explicit None, or unknown CP)
must remain distinct from legal simulator inputs. Validate species, forms,
and moves via the current roster catalog before connecting to calculation.
Do not use an invalid observed CP as a simulated level.

Visible match-score rows are raw set-level observations. A score alone does not
establish selected Pokémon or the ordering of individual games; preserve bye
and edited-score indicators and do not count them as played matches.

For a large tournament snapshot, do not write all participants into the
existing personal opponent registry. Its bounded CSV and owner quotas still
apply. Next implementation step: owner-scoped versioned source snapshots,
idempotent imports, explicit same-name/correction bindings, and selected
roster projection via the existing registry/catalog. No production integration
is proposed by this prototype.

Tests:
- `node --test tools/dracoviz-import/test-unit.cjs` (DOM-shaped fixture)
- `CHROMIUM_PATH=/path/to/chromium node --test tools/dracoviz-import/test.cjs`
  (synthetic browser fixtures; needs installed Playwright/Chromium).
- On an authorized real public page, evaluate the read-only function in that
  page's DOM; compare participant count, roster count, CP coverage, raw move
  labels/types and score-row structure. Avoid exporting real data into logs,
  test fixtures or PRs.

The browser tests were prepared but could not start in the isolated test
environment because its Chromium binary was missing. The DOM-shaped tests
do not constitute smartphone or end-to-end application acceptance.

## Isolated persistence and selected roster preview

`snapshot_store.py` is a separate SQLite prototype, not registered with an
application endpoint or a live database. Its caller must pass an independently
verified owner; do not use a client-provided owner. The raw payload is a
canonical observation: participant order is normalized for deterministic
same-content re-import; duplicate indistinguishable participants remain
separate occurrences. Original DOM indices are invalid after normalization.
Always show and select the persisted canonical participant record from
`read_snapshot` and pass its corresponding `participantToken` with the
selected index. A token checks row consistency, not authentication.

Identical imports do not create another revision. An explicit attribution
override relocates a captured roster only to a unique, empty participant in
the same saved snapshot. It leaves the original observation intact. New
revisions do not automatically carry attribution overrides. Repeating a
confirmed attribution does not duplicate it; a contradictory assignment
is rejected. An undo/replacement UX requires separate explicit design.

`imported_at` records server insertion time; `observed_at` stays unknown.
The last imported revision is not necessarily the newest official observation.
Never automatically overwrite a saved opponent or past game from a late import.

Bracket rows and header visibility have separate coverage. An empty or
unobserved bracket is not evidence of zero played matches. The snapshot does
not create individual game records, picks, or winning paths. The pure selected
roster preview uses the existing catalog validator (no writes or calculation).
It retains metadata in the snapshot and stops on an invalid observed CP,
contradictory form markers or explicitly impossible Weather Ball type.

`python -m unittest discover -s tools/dracoviz-import -p test_snapshot_store.py`
runs owner isolation, immutable revisions, correction, token/reorder, late
arrival, concurrent repeat and projection synthetic tests. For HTTP integration,
enforce request byte limits before JSON parsing; authenticate ownership and
verify the acquisition/source separately. Do not expose raw identifiers,
trainer names, or local data to external AI. The private real-data checks
are not committed to this repository.

For the selected roster, pass both the canonical participant token and the
reviewed derived roster token obtained from the same saved view. The latter
changes after an attribution correction. A fresh read rejects a stale review
rather than appearing to have approved the replacement. The future write
route must revalidate the snapshot/source/slots in its own owner-scoped
transaction; this prototype has no write-to-registry path. Dracoviz's
Mud-Slap display resolves to the canonical MUD_SLAP ID (registry still
checks legality); typed observation conflicts are not silently resolved.

The local browser installation was unavailable (download returned HTTP 403);
the dedicated isolated CI is the next place to execute synthetic Chromium
fixtures. The branch is intentionally isolated from the shared preview
deployment.

## Private candidate stage and explicit-save boundary

The isolated private gateway defaults both the route and its mutation feature
to disabled. If enabled only in a test/specially reviewed server context,
a verified allowed OAuth subject, exact Origin, request framing/size and
existing admission/concurrency limits apply before either candidate command.
`stage-dracoviz-public` accepts only a canonical public tournament URL;
the injected server-only acquisition callback receives just that URL, never
an owner, bearer, cookie or raw client snapshot. A single acquisition slot
prevents overlapping jobs. Only bounded UTF-8 worker JSON matching the
requested provider/native ID is accepted; duplicate keys, non-finite values
and invalid canonical observations fail without creating a candidate.
`save-dracoviz-candidate` uses the explicit candidate reference and optional
reviewed own participant index; it reuses the atomic owner-scoped receipt
and snapshot storage. Stage alone never opens the history DB.

The callback is an internal trust boundary, not a network API or user-selected
process. A real worker adapter must use a pinned script and fixed argv (no
shell or credentials), independent bounded deadline and incremental stdout cap
of 6 MB, verified exit status and guaranteed subprocess tree cleanup. Actual
provider acquisition, route enablement, user authentication, live save and
analysis have not been enabled or verified. The tests use a synthetic
trusted worker, the existing signed synthetic OAuth handler and a disposable
SQLite store; no live provider or user data is used.

The isolated `dracoviz_actions.js` bridge maps the approved component's
operations to the exact private gateway JSON commands through a caller-supplied
verified owner transport. It does not find or create credentials and has no
network default. Responses are bounded, typed, generation-checked and
abortable; failed requests are not silently replayed. A synthetic browser
fixture connects the actual bridge to a mock transport to verify list,
stage, explicit save and roster review; downstream analysis stays disabled.

`public_worker.py` is a fail-closed live-binding candidate: it cannot invoke
the public worker. Its separate synthetic tests exercise fixed configuration,
bounded stdout, monotonic deadline, environment isolation and ordinary
process-group cleanup. True detached-descendant containment and actual
provider/runtime setup remain unverified; see PUBLIC_WORKER_CANDIDATE.md.
