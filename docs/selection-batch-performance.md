# Large selection benchmark (2026-12-13)

Baseline: main `9274642`. Both runs use the approved game snapshot and the
vendored direct Node engine on the same isolated machine. The synthetic input
is 128 distinct Quagsire IVs (Python Random seed 2491, sampled from
`itertools.product(range(16), repeat=3)`), Mud Shot / Aqua Tail / Stone Edge,
and the same bundled 87 opponent sets. Detailed mode exercises all four
opponent IV policies and six shield combinations (267,264 ratings).

| Measurement | Baseline | Change |
|---|---:|---:|
| Detailed preparation (`--prepare`) | 3.11 s | 0.50 s |
| CLI detailed batch (`--run`, empty outputs, matchup cache disabled) | 40.05 s | 34.68 s |
| Recommendation from the existing archives (separate check) | 0.60 s | 0.56 s |

27 CSV / exclusion archive entries are byte-identical and the complete
recommendation objects are equal. The benchmark measures compute on one
isolated machine, not the production VM, request queue, or the user's browser.
Peak Node RSS varied between runs; no memory reduction is claimed.

- One exact CP scan now serves all three ranked IV modes, reusing it only
  across the same species/form and IV floor. Default IVs, ties, CP rounding,
  special HP and all shield cases remain as before.
- The direct batch worker reads one content-verified GameMaster for the
  entire job. A new worker refuses a mismatched digest; unpinned callers
  still read and check the source each time.
- Direct matrix no longer builds an unused in-memory TeamRanker export.
  The actual archive CSV is still generated. No change to the engine rules.
- The calculation identity changes when these files change, so old pair
  caches naturally refresh. Never reuse unknown-version results. The
  existing persisted work queue, cache limits, chunk size, and process
  concurrency are unchanged.

For further diagnosis, distinguish one uncached moveset from a queue of
several species and movesets. Simple mode runs six conditions rather than
24 but changes the evaluation coverage, so it was not used as an automatic
shortcut. Larger chunks and parallel processes need production-equivalent
timing and memory headroom before changing defaults.
