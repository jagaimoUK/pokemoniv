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
