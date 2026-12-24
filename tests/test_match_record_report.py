import csv, io, tempfile, unittest
from datetime import date
from pathlib import Path
from pvpoke_match_record_csv import MatchRecordError, export_csv, import_csv
from pvpoke_match_record_store import MatchRecordStore
from pvpoke_match_record_report import JST, UNKNOWN, summarize_owned_export, report_csv, report_html

def r(i,when,outcome=None,**kw):
    return dict(battle_id=i,source='manual',played_at=when,outcome=outcome,**kw)

class MatchRecordReportTests(unittest.TestCase):
    def test_denominator_known_undated_and_unknown(self):
        raw=export_csv([r('win','2026-12-24','win',rating=0,notes='<script>private-notes</script>',
                      own_roster=[{'species_id':'fixture','cp':None,'fast_move':'TACKLE'},None]),
                        r('loss','2026-12-24','loss'),r('draw','2026-12-24','draw'),
                        r('stop','2026-12-24','interrupted'),r('unknown','2026-12-24','unknown'),
                        r('none','2026-12-24'),r('no-date',None,'win')])
        s=summarize_owned_export(raw)
        self.assertEqual((s['snapshot_rows'],s['dated_records'],s['undated_owner_count']),(7,6,1))
        self.assertEqual((s['wins'],s['losses'],s['draws'],s['interrupted'],s['unknown_outcome'],s['completed_denominator']),(1,1,1,1,2,3))
        self.assertEqual(s['win_rate_percent'],'33.3');self.assertEqual(s['rating_unknown'],5)
        self.assertEqual((s['observed_roster_slots'],s['cp_unknown'],s['charged2_unknown_or_absent']),(1,1,1))
        self.assertEqual((s['own_roster_unobserved'],s['opponent_roster_unobserved']),(5,6))
        self.assertEqual(s['engine_version'],UNKNOWN)
        c=report_csv(s);h=report_html(s)
        self.assertEqual(next(csv.DictReader(io.StringIO(c.decode('utf-8'))))['completed_denominator'],'3')
        for value in [b'private-notes',b'<script>',b'fixture']:
            self.assertNotIn(value,c);self.assertNotIn(value,h)
        self.assertIn(b'<meter',h);self.assertIn(b'Content-Security-Policy',h)
        self.assertIn('未計算'.encode(),h);self.assertIn('JST'.encode(),h)
        with self.assertRaises(MatchRecordError): import_csv(c)
        self.assertEqual(len(import_csv(raw)),7)
    def test_jst_filter_from_actual_owner_raw_and_no_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'records.sqlite';store=MatchRecordStore(db)
            for row in [r('x','2026-12-23T15:00:00Z','win'),r('y','2026-12-24T15:00:00Z','loss'),r('date','2026-12-24','draw'),r('undated',None,'win')]:store.save('A',row)
            store.save('B',r('foreign','2026-12-24','win'));before=db.read_bytes()
            start,end=date(2026,12,24),date(2026,12,25)
            raw=store.export_owned_csv('A',start_day=start,end_day=end,local_zone=JST)
            s=summarize_owned_export(raw,start_day=start,end_day=end)
            self.assertEqual({r['battle_id'] for r in import_csv(raw)},{'x','date'})
            self.assertEqual((s['dated_records'],s['wins'],s['draws'],s['losses']),(2,1,1,0))
            self.assertEqual(s['undated_owner_count'],UNKNOWN);self.assertEqual(s['win_rate_percent'],'50.0')
            self.assertEqual({r['battle_id'] for r in import_csv(store.export_owned_csv('A',start_day=start,end_day=end))},{'y','date'})
            self.assertEqual(db.read_bytes(),before)
            with self.assertRaises(MatchRecordError):summarize_owned_export(store.export_owned_csv('A'),start_day=start,end_day=end)
    def test_no_denominator_or_non_manual(self):
        for raw in [export_csv([]),export_csv([r('undated',None,'win')]),export_csv([r('x','2026-12-24','interrupted')])]:
            s=summarize_owned_export(raw);self.assertEqual(s['completed_denominator'],0);self.assertEqual(s['win_rate_percent'],UNKNOWN)
            self.assertIn('勝率 不明'.encode(),report_html(s))
        with self.assertRaises(MatchRecordError):summarize_owned_export(export_csv([dict(r('x','2026-12-24'),source='simulation')]))
        with self.assertRaises(MatchRecordError):summarize_owned_export(b'invalid')
    def test_duplicate_conflict_and_date_mismatch(self):
        x=r('x','2026-12-24','win');raw=export_csv([x]);row=raw.split(b'\r\n',1)[1]
        self.assertEqual(summarize_owned_export(raw+row)['dated_records'],1)
        with self.assertRaises(MatchRecordError):summarize_owned_export(raw+export_csv([dict(x,outcome='loss')]).split(b'\r\n',1)[1])
        with self.assertRaises(MatchRecordError):summarize_owned_export(raw,start_day=date(2026,12,25))
