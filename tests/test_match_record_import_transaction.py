import concurrent.futures
import hashlib
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from pvpoke_match_record_csv import MatchRecordError, export_csv, normalize_record
from pvpoke_match_record_store import MatchRecordStore, MatchRecordConflict


def r(key, outcome='win', source='manual'):
    return dict(battle_id=key,source=source,outcome=outcome,played_at='2026-12-24')


class AtomicImport(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/'isolated.sqlite'
        self.store=MatchRecordStore(self.path)

    def import_rows(self,owner,*rows):
        return self.store.import_owned_csv(owner,export_csv(rows))

    def test_reimport_and_reopen(self):
        self.assertEqual(self.import_rows('A',r('x'),r('y')),dict(inserted=2,unchanged=0))
        self.assertEqual(self.import_rows('A',r('x'),r('y')),dict(inserted=0,unchanged=2))
        fresh=MatchRecordStore(self.path)
        self.assertEqual(fresh.get('A','y'),normalize_record(r('y')))
        self.assertEqual(fresh.import_owned_csv('A',fresh.export_owned_csv('A')),dict(inserted=0,unchanged=2))

    def test_late_conflict_rolls_back_all(self):
        self.store.save('A',r('x'))
        self.store.save('B',r('x','loss'))
        before=hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(MatchRecordConflict):
            self.import_rows('A',r('z'),r('x','loss'),r('w'))
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),before)
        self.assertIsNone(self.store.get('A','z'))
        self.assertIsNone(self.store.get('A','w'))
        self.assertEqual(self.store.get('A','x')['outcome'],'win')
        self.assertEqual(self.store.get('B','x')['outcome'],'loss')

    def test_reject_before_db_side_effect(self):
        valid=export_csv([r('x')])
        conflict=export_csv([r('x','loss')]).splitlines(keepends=True)[1:]
        for data in (export_csv([r('x'),r('y',source='simulation')]),valid+b'bad\n',valid+b''.join(conflict)):
            with self.assertRaises(MatchRecordError):
                self.store.import_owned_csv('A',data)
            self.assertFalse(self.path.exists())
        for owner in ('',0,' ', 'A\x00B'):
            with self.assertRaises(MatchRecordError):
                self.store.import_owned_csv(owner,valid)
            self.assertFalse(self.path.exists())
        self.assertEqual(self.import_rows('A'),dict(inserted=0,unchanged=0))
        self.assertFalse(self.path.exists())

    def test_same_id_other_owner_independent(self):
        self.import_rows('A',r('x'))
        self.import_rows('B',r('x','loss'))
        self.assertEqual(self.store.get('A','x')['outcome'],'win')
        self.assertEqual(self.store.get('B','x')['outcome'],'loss')

    def test_identical_duplicate_rows_count_once(self):
        raw=export_csv([r('x')])
        self.assertEqual(self.store.import_owned_csv('A',raw+b''.join(raw.splitlines(keepends=True)[1:])),dict(inserted=1,unchanged=0))

    def test_legacy_payload_not_rewritten(self):
        raw=json.dumps(normalize_record(r('x')),ensure_ascii=False,indent=2)
        self.store.save('A',r('x'))
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE match_records_v1 SET record_json=? WHERE owner='A'",(raw,))
        self.assertEqual(self.import_rows('A',r('x')),dict(inserted=0,unchanged=1))
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT record_json FROM match_records_v1").fetchone()[0],raw)
        # The preexisting single-record save byte comparison is unchanged.
        with self.assertRaises(MatchRecordConflict):
            self.store.save('A',r('x'))

    def test_corrupt_existing_record_rollback(self):
        self.store.save('A',r('x'))
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE match_records_v1 SET record_json=? WHERE owner='A'",('{"source":"simulation","battle_id":"x"}',))
        before=hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(MatchRecordError):
            self.import_rows('A',r('new'),r('x'))
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),before)

    def test_concurrent_identical_imports(self):
        gate=threading.Barrier(2)
        def work():
            gate.wait(timeout=2)
            return MatchRecordStore(self.path).import_owned_csv('A',export_csv([r('x'),r('y')]))
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=[pool.submit(work) for _ in range(2)]
            self.assertEqual(sorted(f.result(timeout=5)['inserted'] for f in results),[0,2])
        self.assertEqual(self.store.get('A','x'),normalize_record(r('x')))

    def test_concurrent_competing_imports(self):
        gate=threading.Barrier(2)
        def work(key,outcome):
            gate.wait(timeout=2)
            try:
                self.import_rows('A',r(key),r('x',outcome))
                return key
            except MatchRecordConflict:
                return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            result=[pool.submit(work,'win_only','win'),pool.submit(work,'loss_only','loss')]
            winners=[f.result(timeout=5) for f in result]
        self.assertEqual(sum(x is not None for x in winners),1)
        for key in ('win_only','loss_only'):
            self.assertEqual(self.store.get('A',key) is not None,key in winners)


if __name__=='__main__':
    unittest.main()
