import io
import json
import unittest

from pvpoke_match_record_csv import MAX_BYTES, MatchRecordError, export_csv
from tools.match_record_import_preflight import main, preflight


def row(battle_id, **extra):
    return {"battle_id": battle_id, "source": "manual", **extra}


class MatchRecordImportPreflightTests(unittest.TestCase):
    def test_mixed_new_and_identical_skip_are_counted_without_exposing_records(self):
        existing = row("private-record", notes="private-note", opponent_roster=[None, {"cp": 38}])
        incoming = export_csv([existing, existing, row("new-record")])
        before = export_csv([existing, row("old-record")])
        actual = preflight(incoming, before)
        self.assertEqual(actual, {
            "schema": "match-record-import-preflight-v1", "status": "ready",
            "would_insert": 1, "new_candidates": 1, "unchanged": 1, "conflicts": 0,
            "non_manual": 0, "writes": 0,
        })
        self.assertNotIn("private", repr(actual))

    def test_one_existing_conflict_blocks_every_other_new_record(self):
        existing = row("same-id", rating=None)
        result = preflight(export_csv([row("new-id"), row("same-id", rating=0)]), export_csv([existing]))
        self.assertEqual(
            (result["status"], result["new_candidates"], result["would_insert"], result["conflicts"], result["writes"]),
            ("blocked", 1, 0, 1, 0),
        )

    def test_non_manual_source_blocks_even_with_valid_manual_records(self):
        incoming = export_csv([row("new-id"), row("experimental", source="simulation")])
        result = preflight(incoming, export_csv([]))
        self.assertEqual((result["status"], result["would_insert"], result["non_manual"]), ("blocked", 0, 1))
        self.assertNotIn("experimental", repr(result))
        with self.assertRaisesRegex(MatchRecordError, "only owner-authored"):
            preflight(export_csv([]), incoming)

    def test_bad_snapshot_cannot_yield_a_ready_result(self):
        with self.assertRaisesRegex(MatchRecordError, "snapshot:"):
            preflight(export_csv([row("new-id")]), b"not a snapshot")
        with self.assertRaisesRegex(MatchRecordError, "input:"):
            preflight(b"x" * (MAX_BYTES + 1), export_csv([]))

    def test_cli_only_opens_read_mode_and_separates_blocked_from_invalid(self):
        before = export_csv([row("same-id", notes="old")])
        changed = export_csv([row("same-id", notes="new")])
        opened = []

        def opener(corrupted=False):
            def open_input(name, mode):
                opened.append((name, mode))
                if name == "private-path":
                    return io.BytesIO(changed)
                if corrupted:
                    raise OSError("secret snapshot path")
                return io.BytesIO(before)
            return open_input

        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["private-path", "existing"], stdout=out, stderr=err, open_input=opener()), 3)
        self.assertEqual(opened, [("private-path", "rb"), ("existing", "rb")])
        self.assertEqual(json.loads(out.getvalue())["writes"], 0)
        self.assertNotIn("same-id", out.getvalue())
        self.assertEqual(err.getvalue(), "")
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["private-path", "existing"], stdout=out, stderr=err, open_input=opener(True)), 2)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("secret", err.getvalue())
