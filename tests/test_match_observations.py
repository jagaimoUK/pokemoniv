import unittest

from pvpoke_match_observations import MatchRecordError, build_window


def record(name, **fields):
    return {"record": {"battle_id": name, "source": "manual", **fields}}


class MatchObservationWindowTests(unittest.TestCase):
    def test_local_day_bounds_and_undated_records(self):
        entries = [
            dict(record("first", played_at="2026-12-07T15:00:00Z"), source_ref="manual-log:1"),
            record("end", played_at="2026-12-08T15:00:00Z"),
            record("date-only", played_at="2026-12-08"),
            record("undated"),
        ]
        window = build_window(entries, time_zone="Asia/Tokyo", start="2026-12-08", end="2026-12-09")
        observed = window["observed"]
        self.assertEqual([entry["record"]["battle_id"] for entry in observed["records"]],
                         ["first", "date-only"])
        self.assertEqual([entry["record"]["battle_id"] for entry in observed["undated"]], ["undated"])
        self.assertEqual(observed["records"][0]["source_ref"], "manual-log:1")
        self.assertIsNone(observed["records"][1]["source_ref"])

    def test_sets_keep_missing_positions_and_do_not_mix_with_simulation(self):
        entries = [
            record("opening", played_at="2026-12-07", set_id="set-1", set_position=1),
            record("third", played_at="2026-12-08", set_id="set-1", set_position=3),
            record("sim", source="simulation", played_at="2026-12-08", set_id="set-1",
                   set_position=1, set_status="complete"),
            record("manual-incomplete", played_at="2026-12-08", set_id="set-2",
                   set_position=1, set_status="incomplete"),
        ]
        window = build_window(entries, time_zone="Asia/Tokyo", start="2026-12-08")
        self.assertEqual(window["observed"]["sets"], [
            {"set_id": "set-1", "status": "incomplete", "battle_ids": ["third"],
             "missing_positions": [2], "partial_window": True},
            {"set_id": "set-2", "status": "incomplete", "battle_ids": ["manual-incomplete"],
             "missing_positions": [], "partial_window": False},
        ])
        self.assertEqual(window["simulated"]["sets"][0]["status"], "complete")
        self.assertEqual(window["simulated"]["sets"][0]["battle_ids"], ["sim"])

    def test_unknown_closure_and_identical_duplicates(self):
        entry = record("a", played_at="2026-12-08", set_id="set", set_position=1)
        result = build_window([entry, entry], time_zone="UTC")["observed"]
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["sets"][0]["status"], "unknown")

    def test_rejects_conflicts_and_invalid_bounds_or_provenance(self):
        a = record("a", set_id="set", set_position=1)
        b = record("b", set_id="set", set_position=1)
        for entries, options in [
            ([a, dict(a, source_ref="different")], {}),
            ([a, b], {}),
            ([dict(a, source_ref="bad\x00text")], {}),
            ([a], {"start": "2026-12-08", "end": "2026-12-08"}),
            ([a], {"start": "20261208"}),
        ]:
            with self.subTest(entries=entries, options=options), self.assertRaises(MatchRecordError):
                build_window(entries, time_zone="UTC", **options)
        with self.assertRaises(MatchRecordError):
            build_window([], time_zone="unknown/not-a-zone")
        with self.assertRaises(MatchRecordError):
            build_window([record("extreme", played_at="0001-01-01T00:00:00+01:00")], time_zone="UTC")
