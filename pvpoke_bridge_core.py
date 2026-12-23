#!/usr/bin/env python3
"""Local, pure-standard-library bridge to existing pvpoke_web.py.

SECURITY: local-only API (127.0.0.1). Do not expose this bridge over the
public Internet without a proper authenticated MCP gateway.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import urllib.error
import urllib.request
import zipfile
from typing import Any
from pvpoke_selection_report import build_selection_report
from pvpoke_selection_digest import build_selection_digest

BASE = os.environ.get('PVP_LOCAL_URL', 'http://127.0.0.1:8765').rstrip('/')
SHIELDS = {'s0', 's1', 's2', 'i0y1', 'i0y2', 'i1y2'}


class BridgeError(RuntimeError):
    pass


def _request(path: str, payload: dict | None = None, headers: dict | None = None,
             expect_bytes: bool = False, timeout: int = 30) -> Any:
    method = 'POST' if payload is not None else 'GET'
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    h = {'User-Agent': 'PvPoke-local-MCP-bridge/1.0'}
    if payload is not None:
        h['Content-Type'] = 'application/json; charset=utf-8'
    if headers:
        h.update(headers)
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            if expect_bytes:
                return body
            content_type = r.headers.get('Content-Type', '')
            if 'application/json' in content_type:
                return json.loads(body.decode('utf-8'))
            return body.decode('utf-8')
    except urllib.error.HTTPError as e:
        detail = e.read(800).decode('utf-8', errors='replace')
        raise BridgeError(f'ローカルアプリ HTTP {e.code}: {detail}') from e
    except urllib.error.URLError as e:
        raise BridgeError(f'ローカルアプリに接続できません: {BASE} ({e.reason})。先に pvpoke_web.py を起動してください') from e


def _token() -> str:
    page = _request('/')
    match = re.search(r"const TOKEN='([^']+)'", page)
    if not match:
        raise BridgeError('ローカル画面の接続用トークンが見つかりません')
    return match.group(1)


def catalog() -> dict:
    out = _request('/api/catalog')
    if not out.get('ready'):
        raise BridgeError('ゲームデータの読み込みが終わっていません: ' + str(out.get('error')))
    # Don't return the enormous catalog to the model; expose presets only.
    result = {'ready': True, 'gamemaster_timestamp': out.get('timestamp'),
              'presets': out.get('presets', []), 'species_count': len(out.get('species', {}))}
    # Keep both status snapshots available even when ChatGPT has a stale
    # cached MCP tool manifest without the new dedicated status tools.
    result['meta_status'] = meta_status()
    result['storage_status'] = storage_status()
    return result


def meta_status() -> dict:
    return _request('/api/meta/status')


def meta_presets() -> dict:
    return _request('/api/meta/presets')


def meta_preset_status(preset_id: str) -> dict:
    from urllib.parse import quote
    if not isinstance(preset_id, str):
        raise BridgeError('メタプリセットを選択してください')
    return _request('/api/meta/preset?id=' + quote(preset_id, safe=''))


def export_meta_preset(preset_id: str, expected_sha256: str) -> dict:
    from urllib.parse import urlencode
    if not isinstance(preset_id, str) or not isinstance(expected_sha256, str):
        raise BridgeError('コピーするメタプリセットを選択してください')
    return _request('/api/meta/preset-export?' + urlencode({
        'id': preset_id, 'sha256': expected_sha256}))


def save_meta_preset(args: dict) -> dict:
    return _request('/api/meta/presets', args,
                    headers={'X-PvPoke-Token': _token()}, timeout=75)


def candidate_name(species: str) -> str:
    """Use game-data English names, never invent form spellings from an ID."""
    cat = _request('/api/catalog')
    item = cat.get('species', {}).get(species, {})
    name = item.get('name')
    if not cat.get('ready') or not isinstance(name, str) or not name:
        raise BridgeError('ゲームデータの英語名が取得できません。データ読込完了を待ってください')
    # Search by the base English species; forms/shadow remain in job identity.
    return re.sub(r'\s*\([^)]*\)', '', name).strip()


def preview_meta_opponents(csv_text: str) -> dict:
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise BridgeError('アップロードするメタ一覧が空です')
    return _request('/api/meta/preview', {'csv': csv_text},
                    headers={'X-PvPoke-Token': _token()}, timeout=75)


def apply_meta_opponents(csv_text: str, expected_previous_sha256: str,
                         expected_sha256: str) -> dict:
    """Browser upload must apply exactly the reviewed proposal to an unchanged snapshot."""
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise BridgeError('メタ一覧が空です')
    if not all(isinstance(v, str) and re.fullmatch(r'[0-9a-f]{64}', v)
               for v in (expected_previous_sha256, expected_sha256)):
        raise BridgeError('メタ確認情報がありません。再度プレビューしてください')
    return _request('/api/meta/sync', {
        'csv': csv_text,
        'expected_previous_sha256': expected_previous_sha256,
        'expected_sha256': expected_sha256,
    }, headers={'X-PvPoke-Token': _token()}, timeout=75)


def sync_meta_opponents(csv_text: str) -> dict:
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise BridgeError('メタ一覧を4列CSVテキストで送ってください')
    return _request('/api/meta/sync', {'csv': csv_text},
                    headers={'X-PvPoke-Token': _token()}, timeout=75)


def storage_status() -> dict:
    return _request('/api/storage/status')


def validate_payload(candidate: dict, ivs: str, opponents: list[dict], shields: str,
                     opponent_iv_mode: str | None = None) -> dict:
    if shields not in ('all', 'equal', 'disadvantage'):
        raise BridgeError('shields は all / equal / disadvantage のどれかです')
    if not isinstance(ivs, str) or not ivs.strip():
        raise BridgeError('個体値リストが空です')
    if not isinstance(opponents, list) or not opponents:
        raise BridgeError('対戦相手を1体以上指定してください')
    if not isinstance(candidate, dict):
        raise BridgeError('candidate はポケモン情報の辞書で指定してください')
    # Detailed validation and CP checks are performed by the existing web app.
    if opponent_iv_mode is not None and opponent_iv_mode not in ('default', 'rank1', 'attack', 'defense'):
        raise BridgeError('自動設定は default / rank1 / attack / defense の4種類です')
    payload = {'candidate': candidate, 'ivs': ivs, 'opponents': opponents, 'shields': shields}
    if opponent_iv_mode is not None:
        payload['opponent_iv_mode'] = opponent_iv_mode
    return payload


def _post(path: str, candidate: dict, ivs: str, opponents: list[dict], shields: str,
          opponent_iv_mode: str | None = None) -> dict:
    payload = validate_payload(candidate, ivs, opponents, shields, opponent_iv_mode)
    result = _request(path, payload, headers={'X-PvPoke-Token': _token()}, timeout=75)
    if not result.get('ok'):
        raise BridgeError(str(result))
    return result


def preview(candidate: dict, ivs: str, opponents: list[dict], shields: str = 'all',
            opponent_iv_mode: str | None = None) -> dict:
    return _post('/api/prepare', candidate, ivs, opponents, shields, opponent_iv_mode)


def start(candidate: dict, ivs: str, opponents: list[dict], shields: str = 'all',
          opponent_iv_mode: str | None = None) -> dict:
    result = _post('/api/run', candidate, ivs, opponents, shields, opponent_iv_mode)
    return {'started': True, 'preview': result['preview'],
            'next': '少し待ってから get_status を呼び、done なら get_results で結果を取得してください'}


def validate_24(candidate: dict, ivs: str, batch_mode: str = 'simple') -> dict:
    if not isinstance(candidate, dict) or any(not candidate.get(k) for k in ('species','fast','charged1')) or not isinstance(candidate.get('charged2'), str):
        raise BridgeError('candidateのspecies・技3つを指定してください')
    if not isinstance(ivs, str) or not ivs.strip():
        raise BridgeError('個体値リストが空です')
    if batch_mode not in ('simple', 'detailed'):
        raise BridgeError('batch_modeはsimple/detailedです')
    return {'candidate': candidate, 'ivs': ivs, 'batch_mode': batch_mode}


def preview24(candidate: dict, ivs: str, batch_mode: str = 'simple', *,
              rules: dict | None = None) -> dict:
    payload = validate_24(candidate, ivs, batch_mode)
    if rules is not None:
        payload['rules'] = rules
    return _request('/api/prepare24', payload,
                    headers={'X-PvPoke-Token': _token()}, timeout=75)


def start24(candidate: dict, ivs: str, batch_mode: str = 'simple', *,
            meta_preset_id: str | None = None, expected_meta_sha256: str | None = None,
            force_recalculate: bool = False, rules: dict | None = None) -> dict:
    payload = validate_24(candidate, ivs, batch_mode)
    if meta_preset_id is not None:
        payload['meta_preset_id'] = meta_preset_id
    if expected_meta_sha256 is not None:
        payload['expected_meta_sha256'] = expected_meta_sha256
    if force_recalculate:
        payload['force_recalculate'] = True
    if rules is not None:
        payload['rules'] = rules
    result = _request('/api/run24', payload,
                      headers={'X-PvPoke-Token': _token()}, timeout=75)
    if not result.get('ok'):
        raise BridgeError(str(result))
    return {'started': True, 'preview': result['preview'],
            'next': 'get_status が done になったら get_24_summary と get_results(mode=...) で分析してください'}


def cancel() -> dict:
    """Stop the current IV worker; the server validates the active job identity."""
    return _request('/api/cancel', {}, headers={'X-PvPoke-Token': _token()}, timeout=15)


def status() -> dict:
    result = _request('/api/status')
    logs = result.get('logs', [])
    if isinstance(logs, list):
        result['logs'] = logs[-8:]
    return result


def _zip() -> zipfile.ZipFile:
    current = status()
    # A new Railway container starts in idle, but may already have a
    # verified completed batch ZIP stored on its persistent volume.
    if current.get('state') != 'done' and not (
        current.get('state') == 'idle' and current.get('has_previous_archive')
    ):
        raise BridgeError('計算がまだ完了していません。get_status で状態を確認してください: ' + str(current.get('state')))
    blob = _request('/download', expect_bytes=True, timeout=40)
    try:
        return zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as e:
        raise BridgeError('ダウンロードしたZIPが壊れています') from e


def results(shield: str = 's1', offset: int = 0, limit: int = 10,
            mode: str | None = None) -> dict:
    if shield not in SHIELDS:
        raise BridgeError('shieldは s0,s1,s2,i0y1,i0y2,i1y2 のいずれかです')
    if mode is not None and mode not in ('default','rank1','attack','defense'):
        raise BridgeError('modeは default, rank1, attack, defense のいずれかです')
    if not (isinstance(offset, int) and offset >= 0 and isinstance(limit, int) and 1 <= limit <= 20):
        raise BridgeError('offset は0以上、limit は1〜20を指定してください')
    with _zip() as z:
        filename = f'{mode}_{shield}.csv' if mode else f'pvpoke_{shield}.csv'
        if filename not in z.namelist() and mode is None and f'default_{shield}.csv' in z.namelist():
            raise BridgeError('24条件のZIPです。mode=default/rank1/attack/defense を明示してください')
        if filename not in z.namelist():
            raise BridgeError(f'{filename} はZIPにありません（実行時に選択したシールド条件を確認してください）')
        lines = list(csv.reader(io.StringIO(z.read(filename).decode('utf-8-sig'))))
        if len(lines) < 2 or len(lines[0]) < 5:
            raise BridgeError('CSVの列構成が不正です')
        header = lines[0]
        valid_headers = (['Wins', 'Losses', 'Draws', 'Average'],
                         ['rating_gt500', 'rating_lt500', 'rating_eq500', 'mean_rating'])
        if header[-4:] not in valid_headers:
            raise BridgeError('CSVの集計列が予想と異なります')
        counts_are_estimates = header[-4:] == valid_headers[1]
        opponents = header[1:-4]
        items = []
        for row in lines[offset+1:offset+1+limit]:
            if len(row) != len(header):
                raise BridgeError('CSVの列数が一致しません')
            items.append({
                'candidate': row[0],
                'ratings': [{'opponent': name, 'rating': float(rate)}
                            for name, rate in zip(opponents, row[1:-4])],
                'wins': int(row[-4]), 'losses': int(row[-3]), 'draws': int(row[-2]),
                'average': float(row[-1]),
            })
        manifest = None
        if 'manifest.json' in z.namelist():
            manifest = json.loads(z.read('manifest.json').decode('utf-8'))
        return {'shield': shield, 'mode': mode, 'counts_estimated_from_rating': counts_are_estimates,
                 'total_candidates': len(lines)-1, 'opponent_count': len(opponents),
                'offset': offset, 'returned': len(items), 'has_more': offset+len(items) < len(lines)-1,
                'manifest': {k: manifest.get(k) for k in ('gamemaster_timestamp','cp_cap','max_level','shield_pairs')}
                if isinstance(manifest, dict) else None,
                'rows': items}


def selection_report(mode: str = 'default', focus_opponents: list[str] | None = None,
                     max_flips: int = 120) -> dict:
    """Analyze all six shield matrices with a single ZIP download.

    Unlike get_results, this returns compact rankings and crossover evidence.
    It never changes or recalculates the underlying battle results.
    """
    with _zip() as archive:
        return build_selection_report(archive, mode, focus_opponents, max_flips)


def selection_digest(mode: str = 'default', focus_opponents: list[str] | None = None,
                     highlight_limit: int = 20, review_limit: int = 8,
                     focus_limit: int = 20) -> dict:
    """Return a compact server-side evidence digest from all saved ratings."""
    with _zip() as archive:
        return build_selection_digest(archive, mode, focus_opponents,
                                      highlight_limit, review_limit, focus_limit)


def summary24(offset: int = 0, limit: int = 20, mode: str | None = None) -> dict:
    if not (isinstance(offset, int) and offset >= 0 and isinstance(limit, int) and 1 <= limit <= 50):
        raise BridgeError('offsetは0以上、limitは1〜50です')
    if mode is not None and mode not in ('default','rank1','attack','defense'):
        raise BridgeError('modeは default/rank1/attack/defense のいずれかです')
    with _zip() as z:
        if 'ranking_summary.csv' not in z.namelist():
            raise BridgeError('一括計算の集計ファイルがありません。start_24_conditionsで実行してください')
        text = z.read('ranking_summary.csv').decode('utf-8-sig')
        data = list(csv.DictReader(io.StringIO(text)))
        if mode:
            data = [row for row in data if row.get('opponent_iv_mode') == mode]
        manifest = json.loads(z.read('manifest.json').decode('utf-8'))
        cache_stats = manifest.get('matchup_cache', {'enabled': False})
        return {'mode':mode,'total_rows':len(data),'offset':offset,
                'matchup_cache': cache_stats,
                'engine': manifest.get('engine', {'selected':'legacy'}),
                'returned':len(data[offset:offset+limit]),
                'has_more':offset+limit<len(data), 'rows':data[offset:offset+limit]}


def selection_pool(species_ids: list[str]) -> dict:
    if not isinstance(species_ids, list) or not 1 <= len(species_ids) <= 128 or any(
        not isinstance(item, str) or not item.strip() for item in species_ids
    ):
        raise ValueError('species_ids must contain 1..128 non-empty species IDs')
    return _request(
        '/api/missing-analysis',
        {'action': 'selection_pool', 'species_ids': [item.strip().lower() for item in species_ids]},
        headers={'X-PvPoke-Token': _token()},
        timeout=15,
    )


def healthcheck() -> dict:
    out = {'server_url': BASE, 'catalog': catalog(), 'status': status()}
    out['status']['logs'] = out['status'].get('logs', [])[-3:]
    return out


if __name__ == '__main__':
    try:
        print(json.dumps(healthcheck(), ensure_ascii=False, indent=2))
    except BridgeError as e:
        raise SystemExit('接続確認エラー: ' + str(e)) from e


