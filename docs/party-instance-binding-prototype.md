# Saved party physical identity boundary (Task 40)

## Contract
- The existing party-save dialog provides an explicit private picker. It lists
  observed confirmed-owned candidates with exact form/IV, current CP and
  distinct record labels, not battle-equivalent deduplication. Lookup uses
  the existing indexed owner/form/IV ledger and 32-row cursor pages, not
  the first 128 general candidate rows. The first populated IV slot shows
  one page; other slots load on demand. Unknown, confirmed absent, missing
  CP, unobserved moves, single charged move and empty records are distinct.
  Physical identity is not proof of a usable moveset. An exact late copy
  can be selected. Unloaded or deferred slots do not imply unlinking.
  Explicit "defer" preserves earlier protection evidence as unresolved;
  null is a deliberate unlink, not the default. No guess from same-IV or
  legacy raw IDs.
- `party/save` accepts optional `owned_bindings` with the current owner ledger
  revision and one slot per submitted member. A slot is deliberate null
  unlink, defer, or a physical link. Each physical link contains
  `instance_id`, `revision`, and current observed `current_cp`. The server
  checks confirmed ownership, exact form/IV/CP and revisions; duplicate IDs
  are rejected. Unlink also checks current revisions. `party/owned-candidates`
  exposes the observation revision only in its already authenticated context.
- The sidecar is private to the existing single-owner party database and saved
  atomically with the party revision. The ordinary party response strips raw
  private identity keys, including nested legacy candidate records. Explicit
  authenticated `party/get` with `include_owned_bindings: true` gives the
  revisioned verified/unknown/stale projection. No IDs are added to combatant
  keys. With a legacy save or missing explicit selection the old link is
  preserved only as unresolved protection evidence, not silently attached to
  a same-IV or reordered slot. Save-as is a new record and never infers links.
- New saved parties default protection ON; explicit OFF affects only this
  party. An unsaved draft creates no protection. A protection projection
  conservatively includes all saved protected members, unresolved historical
  links and current observed forms of linked identities.
- The existing authenticated selection workspace fetches a fresh group-only
  protection view (never IDs) before creating its correlated automatic
  Android return. It excludes entire protected Pokédex numbers from discard
  candidates, because a GO search expression cannot prove a physical ID.
  Unknown source or unavailable protection evidence fails closed; keep
  recommendations remain unchanged. Manual fallback regenerates the view
  immediately before returning. The nonpersonal public low-score reader
  endpoint is unchanged. No new deletion/transfer operation is implemented.
- Existing fresh saved-result party hints may count matching verified slots
  based on exact physical links at the captured revisions; response labels
  that count explicitly as snapshot evidence, not a current guarantee. Overlap remains evidence only.
  Improvement or adoption is not asserted.

## Concurrency and limits
The inventory and party DB are distinct. Validation is repeated inside the
party write transaction, and read projections contain party / inventory /
instance revisions with post-read checks. These are not cross-file atomic
transactions. An observation change after save produces stale evidence and
is conservatively protected. A party or inventory change after a return has
already been handed off can still occur; the returned candidate list is not
deletion authority. Real GO confirmation and application behavior remain
separate. The explicit owner-only scope and existing auth preserved.

## Verification gate
Local synthetic tests cover exact physical IDs, stale/unlink, same-IV
replacement, nested raw IDs, group protection, multiple parties, injected
verification races and sidecar rollback, actual local worker HTTP status and
gateway authentication/failure mappings; JS tests cover protected same-query
collisions and failure-closed return. Browser acceptance (320/390px) has been
added to the existing Party Builder workflow; local Chromium executable was
not installed (wrapper points at absent /usr/lib/chromium/chromium).
No browser acceptance success, final CI, APK/device or production state
is claimed here. Actual direct GO sorting/transfer, automatic stock task,
all-candidate manual registration (Q6) and wider Q11 dynamic improvement
computation are not added.
