"""Validate explicit five-game set observations using the existing record codec."""
import re
from pvpoke_match_record_csv import MatchRecordError,normalize_record,export_csv
from pvpoke_match_observations import build_window

def encode_five_game_records(value):
    if type(value) is not list or not 1<=len(value)<=5:
        raise MatchRecordError('1–5 set observations required')
    records=[normalize_record(r) for r in value]
    sid=records[0]['set_id']
    if type(sid) is not str or not re.fullmatch(r'gbl-set-[0-9a-f]{32}',sid):
        raise MatchRecordError('invalid generated set ID')
    positions=[];status=records[0]['set_status']
    if status not in ('complete','incomplete'):
        raise MatchRecordError('explicit set completion status required')
    for r in records:
        p=r['set_position']
        if (r['source']!='manual' or r['set_id']!=sid or type(p) is not int or not 1<=p<=5
                or r['battle_id']!=f'{sid}:{p}' or r['set_status']!=status or r['outcome'] is None):
            raise MatchRecordError('inconsistent set observation')
        positions.append(p)
    if len(set(positions))!=len(positions):
        raise MatchRecordError('duplicate set position')
    if status=='complete' and set(positions)!=set(range(1,6)):
        raise MatchRecordError('complete five-game set requires five recorded positions')
    build_window([{'record':r} for r in records],time_zone='Asia/Tokyo')
    return sid,export_csv(records)
