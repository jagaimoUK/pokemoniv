"""Manual-record descriptive report, from a server-owned raw CSV snapshot only."""
import csv
from datetime import date
from html import escape
import io
from zoneinfo import ZoneInfo
from pvpoke_match_record_csv import SCHEMA as RAW_SCHEMA, MatchRecordError, import_csv
from pvpoke_match_observations import _day
from pvpoke_match_statistics import _outcomes

SCHEMA = 'match-record-summary-v1'
JST = ZoneInfo('Asia/Tokyo')
UNKNOWN = '不明'

def summarize_owned_export(raw, *, start_day=None, end_day=None):
    """Use the authorized export and the same #164 outcome convention."""
    if any(v is not None and type(v) is not date for v in (start_day,end_day)) or (start_day and end_day and start_day>=end_day):
        raise MatchRecordError('invalid report date window')
    rows=import_csv(raw)
    if any(r['source']!='manual' for r in rows):
        raise MatchRecordError('manual observation required')
    filtered=start_day is not None or end_day is not None
    dated=[]; undated=0
    for r in rows:
        if r['played_at'] is None:
            if filtered: raise MatchRecordError('report snapshot/window mismatch')
            undated+=1
            continue
        if filtered:
            day=_day(r['played_at'],JST)
            if (start_day and day<start_day) or (end_day and day>=end_day):
                raise MatchRecordError('report snapshot/window mismatch')
        dated.append(r)
    o=_outcomes(dated)
    slots=[slot for r in dated for field in ('own_roster','opponent_roster') for slot in (r[field] or []) if slot is not None]
    rate=o['win_rate']
    return dict(schema=SCHEMA, raw_schema=RAW_SCHEMA, time_zone='Asia/Tokyo',
        start_day=start_day.isoformat() if start_day else '指定なし',
        end_day_exclusive=end_day.isoformat() if end_day else '指定なし',
        window='任意期間' if filtered else '全期間', scope='手入力記録のみ・リーグ/シーズン指定なし',
        snapshot_rows=len(rows), dated_records=o['records'], undated_in_snapshot=undated,
        undated_owner_count=UNKNOWN if filtered else undated,
        wins=o['wins'], losses=o['losses'], draws=o['draws'], interrupted=o['interrupted'],
        unknown_outcome=o['unknown_outcome'], completed_denominator=o['completed_denominator'],
        win_rate_percent=UNKNOWN if rate is None else f'{rate*100:.1f}',
        league_unknown=sum(r['league'] is None for r in dated),
        season_unknown=sum(r['season'] is None for r in dated),
        leagues_observed=len({r['league'] for r in dated if r['league'] is not None}),
        seasons_observed=len({r['season'] for r in dated if r['season'] is not None}),
        rating_unknown=sum(r['rating'] is None for r in dated),
        own_lead_unknown=sum(r['own_lead'] is None for r in dated),
        opponent_lead_unknown=sum(r['opponent_lead'] is None for r in dated),
        own_roster_unobserved=sum(not any(r['own_roster'] or []) for r in dated),
        opponent_roster_unobserved=sum(not any(r['opponent_roster'] or []) for r in dated),
        observed_roster_slots=len(slots), species_unknown=sum(s['species_id'] is None for s in slots),
        cp_unknown=sum(s['cp'] is None for s in slots),
        fast_move_unknown=sum(s['fast_move'] is None for s in slots),
        charged1_unknown=sum(s['charged_move_1'] is None for s in slots),
        charged2_unknown_or_absent=sum(s['charged_move_2'] is None for s in slots),
        rules_version=UNKNOWN, gamemaster_version=UNKNOWN, engine_version=UNKNOWN,
        analysis_status='未計算（実測記述統計のみ）')

def report_csv(summary):
    out=io.StringIO(newline='')
    writer=csv.DictWriter(out,fieldnames=list(summary),lineterminator='\r\n')
    writer.writeheader();writer.writerow(summary)
    return out.getvalue().encode('utf-8')

def report_html(s):
    def e(v): return escape(str(v),quote=True)
    def row(label,key): return f'<dt>{e(label)}</dt><dd>{e(s[key])}</dd>'
    outcome=(('勝ち','wins'),('負け','losses'),('引き分け','draws'),('中断','interrupted'),('結果不明','unknown_outcome'))
    n=s['dated_records']
    bars=''.join(f'<div class="bar"><span>{e(label)}：{s[k]}</span><meter min="0" max="{max(n,1)}" value="{s[k]}" aria-label="{e(label)}"></meter></div>' for label,k in outcome)
    cover=(('対象原本行数','snapshot_rows'),('日時が判明した対象','dated_records'),('原本内の日時不明','undated_in_snapshot'),('所有者全体の日時不明','undated_owner_count'),('リーグ不明','league_unknown'),('シーズン不明','season_unknown'),('観測リーグ種類数','leagues_observed'),('観測シーズン種類数','seasons_observed'),('レート不明','rating_unknown'),('自分の先発不明','own_lead_unknown'),('相手の先発不明','opponent_lead_unknown'),('自分の編成未観測','own_roster_unobserved'),('相手の編成未観測','opponent_roster_unobserved'),('観測された個体枠','observed_roster_slots'),('種族不明','species_unknown'),('CP不明','cp_unknown'),('通常技不明','fast_move_unknown'),('ゲージ技1不明','charged1_unknown'),('ゲージ技2不明または未登録','charged2_unknown_or_absent'))
    rate=s['win_rate_percent']; rate_text=UNKNOWN if rate==UNKNOWN else f'{rate}%'
    return ('''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>対戦記録 集計</title><style>
    *{box-sizing:border-box}body{font:15px/1.45 sans-serif;margin:0;color:#172334;background:#fff}main{max-width:740px;margin:auto;padding:16px}h1{font-size:1.5rem;margin:0 0 8px}h2{font-size:1.1rem;margin:16px 0 8px}p{margin:6px 0}dl{margin:0;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px 12px}dt,dd{margin:0;overflow-wrap:anywhere}dd{text-align:right;font-variant-numeric:tabular-nums}.number{font-size:1.8rem;font-weight:bold}.bar{display:grid;grid-template-columns:8rem 1fr;gap:8px;align-items:center;margin:4px 0}.bar meter{width:100%;height:18px}section{border-top:1px solid #aaa;margin-top:12px;padding-top:6px;break-inside:avoid}footer{font-size:12px;color:#384657;margin-top:16px}@page{size:A4;margin:13mm}@media print{main{max-width:none;padding:0}body{font-size:10pt;line-height:1.25}h1{font-size:16pt;margin:0 0 3mm}h2{font-size:12pt;margin:2mm 0;break-after:avoid}p{margin:1mm 0}section{break-inside:auto;margin-top:3mm;padding-top:1mm}.bar{margin:1mm 0;break-inside:avoid}.bar meter{height:12px}dl{grid-template-columns:minmax(0,1fr) auto minmax(0,1fr) auto;gap:1mm 3mm}dt,dd{break-inside:avoid}footer{font-size:8.5pt;margin-top:3mm}}@media(max-width:340px){main{padding:10px}.bar{grid-template-columns:7rem 1fr}}
    </style></head><body><main><h1>対戦記録 集計</h1>'''+f'<p>{e(s["window"])}、JST（Asia/Tokyo）。開始日を含み終了日を含まない。</p><p>開始：{e(s["start_day"])} ／ 終了（除外）：{e(s["end_day_exclusive"])}</p><p>{e(s["scope"])}</p><section><h2>記録された勝敗</h2><p class="number">勝率 {e(rate_text)}</p><p>勝ち {s["wins"]} / 確定分母 {s["completed_denominator"]}（勝ち＋負け＋引き分け）</p><p>中断・結果不明・日時不明は分母に含めない。推定実戦勝率ではない。</p>{bars}</section><section><h2>欠損・記録範囲</h2><dl>'+''.join(row(label,key) for label,key in cover)+'</dl><p>欠損数は日時が判明した対象記録の集計。個体・CP・技の欠損は観測された枠のみ数える。未登場・未観測個体は推測しない。日付だけの記録は入力日を保持。期間指定で除外した日時不明は所有者全体の件数を表示しない。</p></section><footer>'+f'出力版 {e(s["schema"])} ／ 元データ {e(s["raw_schema"])}<br>ルール版：{e(s["rules_version"])}、GM版：{e(s["gamemaster_version"])}、評価版：{e(s["engine_version"])}<br>{e(s["analysis_status"])}。原本CSVとは別の集計ファイル。'+'</footer></main></body></html>').encode('utf-8')
