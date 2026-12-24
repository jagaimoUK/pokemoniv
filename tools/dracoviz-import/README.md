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
transaction; the isolated registry binding does this on the owner-scoped DB, but no live route is activated. Dracoviz's
Mud-Slap display resolves to the canonical MUD_SLAP ID (registry still
checks legality); typed observation conflicts are not silently resolved.

The local browser installation was unavailable (download returned HTTP 403);
the dedicated isolated CI has run synthetic Chromium fixtures on earlier candidate commits; check each new exact commit separately. The branch is intentionally isolated from the shared preview
deployment.

## Isolated UI and public acquisition candidate

The three-step mobile component (saved/public event -> coverage review -> registration frequency and roster analysis) is intentionally not mounted in the live product. All transport callbacks are explicit, and unavailable login/acquisition/analysis is visibly disabled. `snapshot_summary.py` counts teams with six observed slots, including raw invalid CP observations, never inferred selections or win rates. The `reviewed_preview.py` adapter accepts a server-verified private actor and exact immutable snapshot/participant/reviewed tokens. UI fixtures use synthetic transport and cannot establish real login or analysis.

`acquire-public.cjs` is a separate experimental browser worker, not a new production route. It observes only the requested exact public page and strict same-origin static resources; it rejects redirects, credentialed or arbitrary URLs, fetch/XHR and WebSockets, and has bounded input/output/response bytes and timeout. Do not confuse that strict fixture path with real provider readiness. Normal public browser rendering may need additional first-party page-initiated communication: validate the ordinary public UI separately, do not discover/replay hidden API endpoints. No automatic retry or snapshot on incomplete observation; unsupported access must be shown as unavailable and retain existing saved data. No authentication, session transfer, account creation or Vertex usage in this worker. Before a real service can run it, require a separate non-root sandboxed runtime, OS-level host egress/process/resource limits and hard timeout, bounded private IPC and no logging of raw snapshots; do not install a browser in the existing production runtime or bypass its disabled browser policy. Synthetic CI only validates fixtures and UI width (320/390); actual mobile sign-in and end-to-end provider acquisition remain unverified.

The private read gateway is a detached candidate using the existing actual Handler methods and OAuth verification at loopback in synthetic tests. Only paginated saved versions, selected snapshot summary, and reviewed roster preview are supported. It is disabled by default, has no product route registration, uses owner-scoped read-only SQLite, rejects root key, cookie/session-only, malformed requests/foreign owner and stale tokens, and does not call a paid provider. The list contract is `{entries,next_before}` with a bounded server cursor. The detached explicit candidate mutation helper preserves the immutable source, a short-lived opaque owner-bound candidate, and the user's confirmed exact participant in one SQLite transaction with a durable hashed-receipt idempotency check. A saved read returns the confirmed participant only when both current reviewed tokens still match; a correction does not silently transfer identity. It has no production route/worker dispatch and does not establish provider or account access. Actual public acquisition and authorized app integration remain pending. UI refinements are based on the earlier rendered synthetic 320/390 screenshots: primary action visibility, coverage status, compact roster rows, registration frequency bars, and explicit partial/unavailable states. New screenshots remain synthetic and do not prove real provider or device use.

The staged candidate expires after five minutes, is capacity bounded, and cannot be saved without explicit server-verified owner and candidate reference. Staging creates no persistent data. Failed save rolls back new data, retains the candidate until expiry, and requires an explicit retry; repeat receipt returns the saved view, but differing input is rejected. Only the hashed reference is durable. No automatic import, analysis, or live route is activated.
