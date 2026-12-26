# Offline battle-video prototypes (Notion 175–177)

These local CLIs run after a match, without HTTP, app integration, remote AI,
database writes, training changes, or changes to the Android/engine code.
Only generated specimens are used in automated tests. Do not upload recordings,
frames, generated reports or player identifiers to this repository, even when
they are local test input. No real-world recognition accuracy is implied.

Design: [#179, sections 5, 7 and 8](https://github.com/jagaimoUK/pokemoniv/pull/179).
Existing match records in [#181](https://github.com/jagaimoUK/pokemoniv/pull/181)
and observation/provenance in [#188](https://github.com/jagaimoUK/pokemoniv/pull/188)
remain independent. The JSON schemas below carry observations and derived
results separately. They do not create a battle record or a verified label.

## 175: measure the bars

Requires Python 3.12, local FFmpeg and FFprobe. The input is not modified.
Define a layout profile using normalized coordinates and palette samples from a
lawfully obtained source. Never reuse synthetic coordinates as a game profile.

```sh
python tools/battle_video_measure.py recording.mp4 \
  --profile local-layout.json --output-dir local-observations \
  --start-ms 0 --end-ms 9000 --fps 10
```

Use `--fps all` for native frames. The output directory contains
`observations.json` and `observations.csv`. A profile has `fields` with the four
keys below; each definition provides a `kind` (`bar` for HP, `arc` for
charge), normalized `roi: [left,top,right,bottom]`, lists of RGB triplets
`fill`/`empty`, and optional color tolerance. The synthetic test includes a
complete sample profile. `excluded_ranges_ms` may mark known switches, charged
animations and other unsuitable intervals by inclusive start/exclusive end
with a reason. Pixel measurements do not automatically detect those phases.
`battle_video_observations_v1` has relative
presentation times (`t_ms`, with finer precision in `t_seconds`), raw pixel
ratios `self_hp`, `opponent_hp`, `self_charge_1`, and `self_charge_2` (0–1 or
null), quality flags, smoothed values and change candidates. The displayed full
charge circle implies at least its cost, not necessarily exactly that energy.
A gap is not a move. Layout, hue, preview/transition/overlay recognition,
rendering delay and OCR must be calibrated or checked on real footage before
any accuracy claim. Existing Android OCR is tied to IV detail/box layouts and
Android APIs; the isolated tools do not move or modify it.

## 176: constrain move counts

The prototype takes the observation JSON and an explicit local scenario. The
scenario declares roster/GM assumptions and windows during which the state is
known; uncertain intervals must remain uncertain.

```sh
python tools/battle_video_infer.py local-observations/observations.json \
  local-scenario.json --gm local-pinned-gamemaster.json --output local-inference.json
```

The scenario has schema `battle_video_inference_scenario_v1`. Use
`roster.self`/`roster.opponent` objects keyed by local combatant ID. Each
entry describes a `species` (form ID), a known `fast` move if available, and
the ordered `charged` slots for self. Optional CP/level/IV/initial-energy
constraints narrow the starting hypothesis. `windows` refer to exact
observation timestamps `from_ms`/`to_ms`, the active `self`/`opponent` IDs,
`kind` (steady or uncertain), and an annotated `turn_budget`. Use
`radial_energy_calibrated: true` only after independently verifying the pixel
arc-to-energy mapping; default is off. Tests include example scenarios. A
supplied `gamemaster_sha256` is checked; otherwise the report pins the file
used, but cannot assert it was the match's GM version. The report distinguishes
conditional uniqueness, unresolved candidates and inconsistency, never
writing training data. An annotated turn count/move/charge or buff stage is not
automatically detected.
The local engine/GM adapter
reads move data rather than guessing move parameters from video or modifying
the battle engine. Input hypotheses are not observations. Opponent energy or
unseen information is never promoted to observed evidence. Counts are
marginal hypotheses, not a joint event replay or a claimed move-start time.
Unsupported dynamic and mega-form transitions remain unresolved.
The clock guard uses the elapsed frame time plus declared slack (default
500 ms); a scenario's turn budget is not proof that the video clock was synced.

A public-data smoke test used the [PvPoke 2026-12-03 GameMaster](https://github.com/pvpoke/pvpoke/blob/25cfce538f253dd0acbd01499be9782363546fbf/src/data/gamemaster.json),
SHA-256 `1891ff078e9affde57b528676508fc3586d4a992858382adba0a917f2585ae4e`,
with seven synthetic observation windows using actual legal 1–5-turn moves.
The tool itself neither downloads GM data nor verifies the version of any
real video.


## 177: inspect only ambiguous intervals

```sh
python tools/battle_video_features.py recording.mp4 --start-ms 1800 --end-ms 5300 \
  --output local-features.json --frames-dir local-native-frames --bgm unknown
```

- Extracts every available source frame in the half-open interval as PNG with
  the timestamp manifest when requested. VFR and missing frames are not
  interpolated; this is not a fixed-rate transcode. Interval cap: 120 seconds;
  image export cap: 1,800 frames per call. Existing output paths are refused.
- `battle_video_features_v1` records one shared video-origin timebase in µs,
  adjacent-frame luminance changes, audio RMS and candidate increases. Audio
  RMS windows span at most 20 ms within each native decoded frame; this avoids
  reporting a long codec frame's whole loudness at its first timestamp.
  Audio timestamps come from native PTS plus sample offsets. Gaps are not
  interpolated or scored as onsets.
  `no_track`, `silent`, `no_samples_in_window`, `failed`, and `present` are
  separate outcomes. The thresholds are heuristic; BGM/dialogue/overlaps can
  produce candidates. Listed offsets are coincidences, not confirmed A/V
  transport latency or game-engine hit times.
- Optional `--observations-json` takes 175 output from the **same original**
  (caller-asserted; not content-verified). The alignment records time bounds
  between consecutive trustworthy bar observations, plus nearby visual/audio
  candidate offsets. A bad frame/gap does not create a fabricated bar change.
- Optional `--metadata-json` accepts `move_id`, `form_id`, `gm_version`,
  `device`, `recording_conditions`, `label_source`, and `confidence`; the
  output verification status is always `unverified`. Use locally reviewed
  source footage and annotations to validate Scratch/Dragon Breath later.
  Neither the simulator's effects nor AI guesses are training labels.

## Local validation

```sh
python -m unittest discover -s tests -p 'test_battle_video_*.py' -v
```

Use separately supplied, consented recordings only on a local machine.
Compare a small manually labeled time window without changing the source or
promoting tentative output into practice tasks 160/168 or CPU evaluation 166.


### Synthetic ground-truth integration, not real-video accuracy

`test_one_turn_truth_with_independent_audio_and_false_visual_cues` generates a
2.65 s local 360×800 MP4 and runs all three CLIs. The fixture defines the three
landed 1-turn hits, three audio-cue start times shifted +80 ms, one unrelated
flash and tone, and a masked switch interval. It checks that the original is
unchanged. Timing errors measure the start of a detected visual/audio feature
window against a synthetic cue; they are **not** battle-action start-time errors.
A flash's ending edge can count as an extra candidate even when its start matches.

One local run (Python 3.12.16 / FFmpeg 7.1.6 / Node 24.24.0), in the
order self HP, opponent HP, charge 1, charge 2:

- HP/charge: 172/172 eligible values reported; all 40 excluded values left
  unknown. Maximum differences: 0.159 / 0.061 / 0.429 / 0.455 percentage points.
- Landed Water Gun count: 3/3 in the calibrated window (error 0). Inference
  kept the switch window unresolved and rejected an impossible clock budget.
- Visual candidates: 3/3 matched within ±20 ms, maximum absolute error 0 ms,
  5 extra candidates. Audio: 3/3 within ±25 ms, maximum absolute error 16 ms,
  1 extra candidate. The regression prior to bounding audio windows missed
  all three audio onsets at that tolerance (44–68 ms early).
- Offline CLI wall time including process startup and optional native frame
  extraction: measurement ≈0.38 s, inference ≈0.14 s, features ≈0.49 s; these
  depend on machine/codec and do not estimate Android or real-match performance.

### Later connection to match records and review

First independently label short source intervals, hold back a recording from
calibration, and compare both hits/misses and extra cues by device and capture
conditions before considering a specialized recognition model. Keep the
#162 post-recording extraction path optional, preserve the original media and
its timebase, and keep win/loss unknown when the result is not visible.
If this clears real-video validation, preview time ranges as candidate
bookmarks beside a match record without writing it or promoting candidates
automatically. A user-confirmed label can link to a review clip; a replay
would additionally require an explicit compatible battle state and should
not synthesize hidden roster information, a winner, or move start times.
The opt-in [private review handoff](battle-video-review.md) is separate from
training and scoring. It supports a conditional 1v1 exercise with explicit assumptions.

### Independent local evaluation

Keep playback annotations separate from detector outputs. Do not commit recordings,
frame images, clip-specific annotations, or calibrated profiles containing private
recording details. A label like a visible HP drop is not a move attribution,
a player input, or a verified hit sound.

Run:

```sh
python tools/battle_video_score.py --features local/features.json --labels local/labels.json \
  --measurement local/observations.json --threshold .04 --threshold .065 --threshold .10 \
  --tolerance-us 50000
```

The input label schema is `battle_video_labels_v1`. Define separate
`channels` (`vision`, `audio`, `self_hp` and/or `opponent_hp`). Each channel
has `reviewed_us` (inclusive intervals completely reviewed for that event
class) and `events_us` (inclusive intervals bracketing independent labels).
Use the same event class when comparing signals; e.g. vision candidates and
measured HP drops can both be scored against *visible HP-drop onset*.
No reviewed window means unscored, not zero. Unknown audio never inherits
a visual label. Optional `fast_counts` entries contain `window_ms`, `side`
and integer `count` and score against `--inference` for exactly corresponding
windows; include no entries for windows with uncertain attribution or count.
Count intervals and unknowns are not treated as exact predictions.

Measure camera/layout phases separately. Optional `frame_size: [width, height]`
requires that file dimensions match. A field can have `unavailable` set to
`not_visible`, `uncalibrated_display` or `occluded`, producing an explicit
null instead of a guessed zero. Optional HP `track_y` (`radius` relative to full
height, `rim` RGB palette, `tolerance`) uses the calibrated horizontal bar
and observes both rim strokes before reading a vertically shifted bar.
A missing or tied outline leaves that frame unknown; static bars don't
require tracking. Measure a non-battle/cut-scene mask separately. A visible
charge depth (vertical fill) isn't interchangeable with the older arc
metric or an absolute energy count.

For alternate HP bar geometry, optionally add a small, pre-calibrated
`track_x_offsets` (relative full width) and/or `track_width_scales`.
This checks both side strokes in addition to the upper/lower strokes and
rejects tied geometries rather than swapping to another bar. Apply each
configuration only to its known layout. `active_ranges_ms` is an optional
per-field list of half-open reviewed layout intervals; outside them the
field is unknown.

For a circular button with bottom-up color fill, use charge-field
`kind: "vertical"`. `roi` defines sampled interior rows. Optional
`depth_extent_y: [top, bottom]` records the full visible button's
normalized vertical extent, allowing conservative interval outputs when
the true fill line is outside the sampled rows. The reported
`field_quality.display_depth_fraction` (or `display_depth_bounds`)
describes UI geometry only. Its corresponding `raw` is null by design,
so the inference code cannot mistake the vertical depth for arc fraction
or actual energy. Do not score bounded readings as exact percentages.

### Score visually identified events separately (experimental)

`tools/battle_video_shield.py` accepts the same local MP4 and clip window
as the feature extractor. In a calibrated portrait crop it detects
persistent diagonal violet strokes on the field, then emits
`event_candidates.shield_visible` with the original frame PTS. Compare with
`--method color_baseline` on the same labels. Do not interpret this
candidate as a verified tap, a shield-stock change, a blocked attack
outcome or an audio hit. A gap erases the prior state, and a window
that begins with a shield already visible does not generate an onset.

In independent label JSON add `event_labels` keyed by event kind, e.g.
`shield_visible`, `move_title_visible`, `opponent_hp_drop`,
`classified_audio_effect`, or `fast_hit_confirmed`. Each uses its own
`reviewed_us` and `events_us`. Only a same-kind detector can be scored.
No detector or no reliable annotation means unavailable or unreviewed,
not zero. The coarse audio-peak and motion-change streams do not become
event-class labels. Automatic OCR/audio identification is not implemented.

With `--observations-json`, the feature extractor checks the source identity
and matches the video presentation times and frame indices. The experimental
`stable_hp_rise_v1` detector records `self_switch` and `opponent_switch`
candidates at the first higher reading. Four samples must have consecutive
gaps of at most 750 ms. A rise of at least 15 percentage points must separate
two pairs with variation of at most 3 points each. Simultaneous rises are
excluded. This misses switches to lower HP and can misclassify HUD changes.
Keep independent labels blind to these predictions and to the review UI.

Event labels use microseconds from the first video frame by default.
For container timestamps set `label_time_reference` to `container_pts`
on the event class or the label document. The two declarations must agree
when both are present. The evaluator subtracts the verified
`source_identity.first_video_pts_us` from both reviewed windows and event
intervals before scoring or finding nearby audio peaks. A stream link time
also includes the broadcast offset and cannot be used directly. The end
of the feature window is exclusive.

The cohort report groups `event_metrics` by kind and `by_visibility`.
Precision and recall pool individual matches. Signed timing errors are
negative for early detections and positive for late ones, with zero inside
the labeled interval. Both timing medians pool all matches. A missing
detector contributes to `unavailable_truth` and `unavailable_games`.
Inspect these alongside recall. Missing detectors cannot establish correct
recognition. Visibility describes viewing conditions and does not decide
eligibility. Exclude unjudgeable intervals from `reviewed_us` and record
their reasons in the independent review notes.

Use `fast_unknown_windows` entries with `window_ms`, `side` and
`reason` to record unscorable counts (actor attribution, visibility,
overlap, missing frames or unresolved timing). A known zero is still a
valid separate count label. The score refuses a count label overlapping
an explicitly unknown window of the same side.

### Fixed-denominator review of HP and visual charge depth

Strict HUD annotation supplies `manual_hud.measurement_ref` with the local
source SHA-256, video stream index, `first_video_pts_us`, and
`label_time_reference` (either `first_video_frame` or `container_pts`).
Its `scored_ranges_us` are fixed, half-open intervals in that declared
time reference. Use the original identified file when comparing runs:
changing/re-encoding the source creates a new identity and requires
a separately reviewed label set. Do not publish real file hashes or
private labels in a PR. For repeated presentation times, include
`frame_index` only when the independently observed index is known for
that exact source; otherwise matching is ambiguous, not a guess.

The rate denominator is the number of known labels inside the reviewer
scope, not the number of detector outputs. Frame absent, duplicate PTS
without a unique index, mismatched time/index, detector abstention,
or a measurement run cropped more tightly than the reviewer window all
remain denominator entries and are separately reported. Unknown truth
and labels outside review scope are separate and do not contribute
to the denominator. A bounded depth reading is not scored as a point
estimate; the interval success rate is separate. Legacy labels without
a source/scope are reported as unverified and not suitable for a fixed
comparison across different extraction windows.

For independently reviewed normal moves, optionally supply
`fast_episode_windows` instead of pre-counted `fast_counts`. Each entry
has a `side`, a millisecond-aligned `window_us`, a `fully_reviewed`
boolean and an explicit `events` list. Every known effect needs an
attacker, a start interval, an outcome interval, and a `hit_visible` or
`cancel_visible` class. The tool never fills missing starts or hits from
species or move duration. Incomplete, ambiguous and overlapping
intervals remain unscored. A verified empty reviewed window can still
be scored as zero. A prediction comparison requires `--inference` with
matching windows and sides.

`--audio-review-radius-us 250000` emits a local-only amplitude envelope
(RMS, frame-relative offsets and audio gaps) around candidate audio
onsets and independently annotated visual events. Observed nearby
visual classes are separate references. A correlated jackknife or
transient is not automatically named as a combat sound, and a visual
event without a detected audio onset does not imply silence.

### Optional opponent HP outline localization

For a reviewed normal portrait HUD phase, an opponent bar profile can
set `opponent_outline: [left, top, right, bottom]` to a normalized search
band rather than measuring at the fixed `roi`. Both upper/lower strokes,
both sides, relative dimensions, and interior fill have to be consistent.
The mode requires explicit `active_ranges_ms`, cannot overlap the
player HP search space, and cannot be combined with `track_y` for
the same field. Mask cinematics, switch and shield overlays in the
usual exclusions; a plausible bar in those phases is not automatically
the current opponent. Multiple candidate outlines, transient orange
damage bands, hidden edges and inconsistent fill leave the reading unknown.
The fixed ROI path is unchanged when this option is absent.

### Mixed soundtrack controls (optional)
Add `audio_audit_windows` to independently curated local labels. Each non-overlapping record declares `group` (`shield_scene` or `unrelated_control`), `reviewed_us` (same origin as the feature window), and `transient_reviewed`. If true also provide `transients_us` (explicit empty array only for an independently reviewed negative); if false omit that field. `source_identity` defaults to `unknown`; use `masked` for indistinguishable overlap, or `separately_verified` only alongside `independent_source_evidence`. The extractor still produces no source identification or score for any source.
The score CLI distinguishes decoded temporal coverage, generic audible transient detection versus a separate independent reference, and source identity. Mix level percentiles and candidate rates compare scene/control without attributing audio; they are not ambient-noise measurements, raw peaks, or sound-source fingerprints. Missing segments and internal gaps are not silence. Use visual reviewed controls and native PTS separately; do not publish private clip annotations.
