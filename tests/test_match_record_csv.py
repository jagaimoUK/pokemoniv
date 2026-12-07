import csv
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import pvpoke_match_record_csv as records


EXAMPLE = {
    "battle_id": "synthetic-1", "source": "manual",
    "played_at": "2026-12-07T20:15:00+09:00", "league": "スーパーリーグ",
    "season": "合成, テスト", "set_id": "例", "set_position": 2,
    "set_status": "incomplete", "rating": 0, "outcome": "interrupted",
    "own_lead": "marill", "own_roster": [
        {"species_id": "marill", "cp": 1448, "fast_move": "BUBBLE"}, None,
        {"charged_move_2": "ICE_BEAM"},
    ],
    "opponent_roster": [],
    "notes": '例：「かけひき」,\r\n技名「"テスト"」',
}


def csv_rows(*rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(records.HEADER)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def row(**overrides):
    fields = dict(schema=records.SCHEMA, battle_id="synthetic", source="manual")
    fields.update(overrides)
    return [fields.get(name, "") for name in records.HEADER]


class RecordCSVTest(unittest.TestCase):
    def test_roundtrip_preserves_missing_and_partial_values(self):
        encoded = records.export_csv([EXAMPLE])
        result, = records.import_csv(encoded)
        self.assertEqual(result["played_at"], EXAMPLE["played_at"])
        self.assertEqual(result["notes"], EXAMPLE["notes"])
        self.assertEqual(result["season"], EXAMPLE["season"])
        self.assertEqual(result["rating"], 0)
        self.assertEqual(result["source"], "manual")
        self.assertEqual(result["outcome"], "interrupted")
        self.assertEqual(result["opponent_roster"], [])
        self.assertIsNone(result["opponent_lead"])
        self.assertIsNone(result["own_roster"][0]["charged_move_1"])
        self.assertIsNone(result["own_roster"][1])
        self.assertIsNone(result["own_roster"][2]["species_id"])
        self.assertEqual(records.export_csv([result]), encoded)
        self.assertEqual(records.import_csv(b"\xef\xbb\xbf" + encoded), [result])

    def test_minimum_and_date_only(self):
        result, = records.import_csv(csv_rows(row(played_at="2026-02-28")))
        self.assertEqual(result["played_at"], "2026-02-28")
        self.assertIsNone(result["own_roster"])
        self.assertIsNone(result["outcome"])
        self.assertIsNone(result["rating"])

    def test_formula_and_apostrophe_roundtrip(self):
        for value in ("=1+1", "  +12", "-123", "@abc", "\t123", "\r123", "\n123",
                      "\ufeff＝8", "\u200b＠abc", "'=8", "''word", "'word", "normal"):
            with self.subTest(value=value):
                encoded = records.export_csv([{**EXAMPLE, "notes": value}])
                cells = list(csv.reader(io.StringIO(encoded.decode("utf-8"), newline="")))
                safe_value = cells[1][records.HEADER.index("notes")]
                self.assertEqual(safe_value, value if value == "normal" else "'" + value)
                self.assertEqual(records.import_csv(encoded)[0]["notes"], value)

    def test_idempotent_duplicate_and_conflict(self):
        self.assertEqual(len(records.import_csv(csv_rows(row(), row()))), 1)
        with self.assertRaisesRegex(records.MatchRecordError, "conflicting duplicate"):
            records.import_csv(csv_rows(row(outcome="win"), row(outcome="loss")))
        self.assertEqual(len(records.import_csv(records.export_csv([EXAMPLE, EXAMPLE]))), 1)

    def test_bad_input_is_rejected_without_echoing_data(self):
        for data in (
            b"", b"\xff", b"junk\n", csv_rows(row(schema="unknown-v2")),
            csv_rows(row()[:-1]), csv_rows(row() + ["extra"]),
            csv_rows(row(outcome="private-label")), csv_rows(row(source="")),
            csv_rows(row(source="other")), csv_rows(row(battle_id="=fake")),
            csv_rows(row(rating="1.5")), csv_rows(row(set_position="0")),
            csv_rows(row(played_at="2026-02-30")), csv_rows(row(played_at="2026-01-01T20:00:00")),
            csv_rows(row(played_at="2026-01-01T20:00:00+09:65")),
            csv_rows(row(own_roster="invalid")),
            csv_rows(row(own_roster="null")),
            csv_rows(row(own_roster="[null,null,null,null]")),
            csv_rows(row(own_roster='[{"cp":true}]')),
            csv_rows(row(own_roster='[{"cp":25,"cp":30}]')),
            csv_rows(row(own_roster='[{"private-label":5}]')),
            csv_rows(row(notes="nul\x00text")),
            records.export_csv([]) + b'"unterminated',
        ):
            with self.subTest(data=data[:30]):
                with self.assertRaises(records.MatchRecordError) as raised:
                    records.import_csv(data)
                self.assertNotIn("private-label", str(raised.exception))

    def test_export_rejects_invalid_schema_and_counts(self):
        for extra in ({"owner_scope": "user"}, {"rating": True}, {"set_position": 100},
                      {"notes": "ひ" * 4001}, {"notes": "\ud800"}):
            with self.subTest(extra=tuple(extra)):
                with self.assertRaises(records.MatchRecordError):
                    records.export_csv([{**EXAMPLE, **extra}])
        with patch.object(records, "MAX_BYTES", 320):
            with self.assertRaisesRegex(records.MatchRecordError, "byte limit"):
                records.import_csv(b"x" * 321)
            with self.assertRaisesRegex(records.MatchRecordError, "byte limit"):
                records.export_csv([{**EXAMPLE, "notes": "あ" * 120}])
        with patch.object(records, "MAX_ROWS", 1):
            with self.assertRaisesRegex(records.MatchRecordError, "many records"):
                records.import_csv(csv_rows(row(), row()))

    def test_empty_valid_file_no_records(self):
        self.assertEqual(records.import_csv(records.export_csv([])), [])

    def test_cli_commands_and_rejected_input_produce_no_partial_output(self):
        def run(command, data):
            return subprocess.run(
                [sys.executable, "-m", "pvpoke_match_record_csv", command],
                input=data, capture_output=True, check=False,
            )

        source = json.dumps([EXAMPLE], ensure_ascii=False).encode("utf-8")
        encoded = run("from-json", source)
        self.assertEqual(encoded.returncode, 0, encoded.stderr)
        check = run("validate", encoded.stdout)
        self.assertEqual((check.returncode, check.stdout), (0, b"1 record(s) validated\n"))
        canonical = run("canonicalize", encoded.stdout)
        self.assertEqual((canonical.returncode, canonical.stdout), (0, encoded.stdout))
        exported = run("to-json", canonical.stdout)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        self.assertEqual(json.loads(exported.stdout), records.import_csv(encoded.stdout))
        for command, data in (("to-json", encoded.stdout + b'"bad'),
                              ("from-json", b'[{"source":"manual","source":"video"}]')):
            result = run(command, data)
            self.assertEqual((result.returncode, result.stdout), (2, b""))
            self.assertIn(b"match-record:", result.stderr)

