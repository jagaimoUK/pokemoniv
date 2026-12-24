import hashlib,json,sqlite3,tempfile,unittest
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo
from pvpoke_match_record_csv import MatchRecordError,import_csv
from pvpoke_match_record_store import MatchRecordStore


class ExtraBoundary(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.path=Path(d.name)/'isolated.sqlite';self.store=MatchRecordStore(self.path)
    def record(self,**kw):
        return dict(battle_id="same",source="manual",notes="original",**kw)
    def corrupt(self,payload):
        self.store.save("owner",self.record())
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE match_records_v1 SET record_json=? WHERE owner='owner'",(payload,))
        return hashlib.sha256(self.path.read_bytes()).hexdigest()
    def assert_read_rejected(self,payload):
        before=self.corrupt(payload)
        with self.assertRaises(MatchRecordError):
            self.store.get("owner","same")
        with self.assertRaises(MatchRecordError):
            self.store.export_owned_csv("owner")
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),before)
    def test_invalid_owner_all_entries_rejected_before_db_create(self):
        for owner in ("",0," ", "x"*257,"abc\x00def"):
            with self.subTest(owner_type=type(owner).__name__):
                with self.assertRaises(MatchRecordError): self.store.save(owner,self.record())
                with self.assertRaises(MatchRecordError): self.store.get(owner,"same")
                with self.assertRaises(MatchRecordError): self.store.export_owned_csv(owner)
                self.assertFalse(self.path.exists())
    def test_duplicate_json_keys_rejected_read_and_export(self):
        self.assert_read_rejected('{"battle_id":"same","source":"simulation","source":"manual"}')
    def test_stored_source_mismatch_rejected_read_and_export(self):
        self.assert_read_rejected('{"battle_id":"same","source":"simulation"}')
    def test_stored_id_mismatch_rejected_read_and_export(self):
        self.assert_read_rejected('{"battle_id":"different","source":"manual"}')
    def test_malformed_json_domain_error(self):
        self.assert_read_rejected('{')
    def test_extreme_offset_window_controlled_error_preserves_unfiltered(self):
        self.store.save("owner",self.record(played_at="0001-01-01T00:00:00+23:59"))
        with self.assertRaises(MatchRecordError):
            self.store.export_owned_csv("owner",start_day=date(2026,1,1),local_zone=ZoneInfo("Asia/Tokyo"))
        self.assertEqual(import_csv(self.store.export_owned_csv("owner"))[0]["played_at"],"0001-01-01T00:00:00+23:59")


if __name__=='__main__': unittest.main()
