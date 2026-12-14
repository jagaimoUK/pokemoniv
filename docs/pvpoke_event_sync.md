# PvPoke GameMaster / Great League recommendations: event-aware updates

This mechanism stages reviewable data changes, never production deployments.
It does not modify the saved opponent meta presets, teams, IV histories,
archives, Android exchange contract, or manually selected move sets.

## Adoption rules (official moves only)

1. **Official release required**: Only adopt upstream PvPoke commits whose move
   additions, move balance changes, and newly released species match official
   Pokémon GO announcements (GBL season updates, Community Days, Raid Days, or
   officially live events). Never distribute provisional, datamined-only, or
   unreleased moves/species.
2. **Automatic exclusions**: `tools/pvpoke_event_sync.py` excludes any species
   with `released: false`, tag `unreleased`, or tag `duplicate` (cup-only
   duplicate entries such as `swalotm`) from `data/pvpoke_recommended_moves.json`,
   and reports `unreleased_changes` and `duplicate_additions` in `diff_summary`
   so reviewers can reject provisional commits before approval.
3. **Provenance & content diff**: Every update records `source_repo`,
   `source_commit`, `source_commit_date`, `source_url`, `updated_at`,
   `previous_commit`, `audit`, and `diff_summary` (GameMaster move/species diffs
   and GL recommendation diffs) in `data/pvpoke_recommended_moves.json` and the
   CI step summary.
4. **Failure visibility & old-version preservation**:
   - Any calendar outage, upstream HTTP error, schema error, missing move
     reference, CPM mismatch, or hash mismatch returns a non-zero exit code,
     prints a structured JSON failure report (`status: "failed"`,
     `failure_stage`, `error`, `previous_preserved: true`), and writes the
     Markdown failure summary (`--summary-out`) to `$GITHUB_STEP_SUMMARY`.
   - `pvpoke_data_snapshot.py` and `data/pvpoke_recommended_moves.json` are
     written atomically via temporary files only after full validation passes;
     failed runs leave the previous approved snapshot byte-for-byte intact.
   - At runtime, `pvpoke_data_snapshot.install_snapshot()` verifies SHA256
     before replacing on-disk `gamemaster.json` / `Pokemon.js`, and
     `pvpoke_app_catalog.load_pvpoke_gl_update_info()` falls back to the pinned
     `GL_MOVES` table while exposing `recommendations_status` (`ok`,
     `fallback_missing`, or `fallback_invalid`) in `/api/catalog`'s
     `game_data_meta`.

## Sources and cadence

- Event dates: GO Calendar community day, event, GBL and season ICS feeds
  from https://gocalendar.info/. Feed outages are reported, not treated as
  proof of no events.
- PvPoke sources: the upstream commit pinned as a single 40-char SHA.
  GameMaster and Pokemon.js are obtained from the same revision.
  Great League recommended moves are obtained from
  `rankings/all/overall/rankings-1500.json` at that same revision.
- Calendar-only checks: 10:17 and 18:17 JST daily. PvPoke source is fetched
  only within one day before and two days after an event START, or on Monday
  (weekly fallback). Long seasons are NOT checked for their whole duration.
- A manual `workflow_dispatch` with `force=true` or local
  `--force --commit <sha>` can check or stage a verified commit immediately.

## Generated files

Only two generated source files are staged:

- `pvpoke_data_snapshot.py`: SHA256 pins, approved upstream commit, and
  `SOURCE_UPDATED_AT`.
- `data/pvpoke_recommended_moves.json`: legal GL recommended movesets plus
  provenance and diff summary.

The GitHub Action writes the manual compare/Draft PR link and exact commit SHA
to `$GITHUB_STEP_SUMMARY` before calling `gh pr create`, so even if GitHub
Actions PR creation is disallowed by repository settings, the validated branch
link remains visible and the step fails loudly instead of silently deploying.

## Before accepting an automated proposal

1. Review `diff_summary` and confirm all new moves/species against official
   Pokémon GO announcements (check `unreleased_changes` and
   `duplicate_additions`).
2. Run unit and cross-app catalog regression tests:
   - `python -m unittest tests/test_pvpoke_event_sync.py tests/test_move_catalog_regression.py -v`
3. Verify target species (e.g. Clefable `MYSTICAL_FIRE`, Kingambit
   `KOWTOW_CLEAVE`), preserved manual opponent moves, existing saved presets,
   and battle-engine compatibility.
4. Merge and deploy only after explicit approval; independently confirm the
   production catalog and recommended moves.

Useful local commands:

    python -m unittest tests/test_pvpoke_event_sync.py tests/test_move_catalog_regression.py -v
    python tools/pvpoke_event_sync.py --force
    python tools/pvpoke_event_sync.py --force --commit <40-hex-sha> --apply
