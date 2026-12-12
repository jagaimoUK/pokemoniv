import unittest

from pvpoke_practice_pool_provenance import (
    PracticePoolProvenance as Provenance,
    SAVED_PRACTICE_PROVENANCE as SAVED,
    pick_saved_practice_id,
)


class PracticePoolProvenanceTests(unittest.TestCase):
    def test_observation_is_a_sample_not_a_population_estimate(self):
        observed = Provenance("observed", "owner_sample", "recorded_encounter_share",
                              period_start="2026-03-01", period_end="2026-03-31",
                              sample_size=20, observed_matches=0, rate_ppm=0)
        self.assertEqual(observed.rate_ppm, 0)
        for source, metric in (("observed", "population_encounter_estimate"),
                               ("manual", "recorded_encounter_share"),
                               ("external_estimated", "recorded_encounter_share"),
                               ("generated", "adoption_share")):
            with self.subTest(source=source, metric=metric), self.assertRaises(ValueError):
                Provenance(source, "source", metric)

    def test_manual_and_generated_do_not_carry_counts_or_rates(self):
        for kind in ("manual", "generated"):
            for numbers in ({"sample_size": 10}, {"rate_ppm": 0}):
                with self.subTest(kind=kind, numbers=numbers), self.assertRaises(ValueError):
                    Provenance(kind, "source", **numbers)

    def test_external_metrics_preserve_their_distinct_labels_and_unknowns(self):
        for metric in ("adoption_share", "submission_share", "population_encounter_estimate"):
            external = Provenance("external_estimated", "approved_registry_key", metric, rate_ppm=125_000)
            self.assertEqual((external.metric, external.sample_size, external.period_start),
                             (metric, None, None))
        unmeasured = Provenance("observed", "owner_sample", "recorded_encounter_share")
        self.assertIsNone(unmeasured.rate_ppm)

    def test_observed_rate_requires_period_and_positive_denominator(self):
        fields = dict(period_start="2026-03-01", period_end="2026-03-31", sample_size=44, observed_matches=11, rate_ppm=250_000)
        for invalid in ({"period_end": None}, {"period_start": "2026-04-01"},
                        {"period_start": "2026-02-30"}, {"period_start": "20260301"},
                        {"sample_size": 0}, {"sample_size": True}, {"sample_size": None},
                        {"rate_ppm": 1_000_001}, {"rate_ppm": 0.25}, {"rate_ppm": True},
                        {"observed_matches": 45}, {"observed_matches": None}, {"rate_ppm": 25_000}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Provenance("observed", "owner_sample", "recorded_encounter_share",
                           **{**fields, **invalid})

    def test_source_key_is_a_registry_tag(self):
        for bad in ("", "https://example.invalid/", "person@example.invalid", "saved party"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Provenance("manual", bad)

    def test_saved_draw_keeps_v1_result_and_rejects_other_sources(self):
        existing = {"practice-draw-id-0": SAVED, "practice-draw-id-1": SAVED}
        reversed_pool = dict(reversed(tuple(existing.items())))
        # Pin the exact pre-refactor choices, not merely two equal results.
        for seed, expected in zip((0, 1, 4294967295),
                                  ("practice-draw-id-1", "practice-draw-id-0", "practice-draw-id-1")):
            self.assertEqual(pick_saved_practice_id(existing, seed), expected)
            self.assertEqual(pick_saved_practice_id(reversed_pool, seed), expected)
        for other in (Provenance("manual", "different_source"),
                      Provenance("observed", "owner_sample", "recorded_encounter_share"),
                      Provenance("external_estimated", "approved_registry_key", "adoption_share"),
                      Provenance("generated", "synth_fixture")):
            with self.subTest(other=other), self.assertRaises(ValueError):
                pick_saved_practice_id({**existing, "other": other}, 1)
