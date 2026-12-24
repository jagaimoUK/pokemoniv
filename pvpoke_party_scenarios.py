"""Versioned observed and hypothetical environments for Party analysis."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import sqlite3

from pvpoke_battle_store import BattleStore
from pvpoke_calculation_version import content_hash
from pvpoke_meta_live import _parse
from pvpoke_batch_v2 import canonical_export_species, valid_charged_pair
from pvpoke_mega import is_mega_form

API_PATH = '/api/party/scenarios'
APP_PATH = '/app-api/party/scenarios'
STAGES = ('current', 'first', 'second')
NAMES = ('現行メタ', '第1段階', '第2段階')
RULESET = 'cp1500-lv50'
MAX_ROWS = 500
MAX_REQUEST_BYTES = 512_000
MAX_WEIGHT = 20
OBSERVATION_SCALE = 5
BUILD = ('species', 'fast', 'charged1', 'charged2')
TABLE = 'party_scenario_revisions_v1'
SCHEMA = f"""CREATE TABLE IF NOT EXISTS {TABLE} (
    owner_scope TEXT NOT NULL, stage TEXT NOT NULL, revision INTEGER NOT NULL,
    body BLOB NOT NULL, digest TEXT NOT NULL,
    PRIMARY KEY(owner_scope, stage, revision)
) WITHOUT ROWID"""


class ScenarioConflict(ValueError):
    """The submitted scenario was prepared against a different saved revision."""


class ScenarioUnavailable(ValueError):
    """The store, calculation version or saved scenario cannot be used safely."""


def store_for(work, owner):
    """Scope by the same server-derived owner as saved practice scenes."""
    if not isinstance(owner, str) or not re.fullmatch(r'instance|oauth:[a-f0-9]{64}', owner):
        raise ValueError('保存先の所有者を確認してください')
    volume = BattleStore.from_volume()
    return ScenarioStore(BattleStore(volume.path, owner_scope=owner.replace(':', '-')))


def game_data_sha(engine):
    return content_hash(engine.DATA / 'gamemaster.json')


def _text(value, limit, *, required=False):
    if type(value) is not str or len(value) > limit or (required and not value.strip()):
        raise ValueError('シナリオの名前・出典・理由を確認してください')
    return value.strip()


def _obj(value, keys):
    if type(value) is not dict or value.keys() != set(keys):
        raise ValueError('シナリオの入力形式を確認してください')
    return value


def _stage(value):
    if value not in STAGES:
        raise ValueError('シナリオを選択してください')
    return value


def _revision(value, *, minimum=1):
    if type(value) is not int or not minimum <= value <= 2**53-2:
        raise ValueError('保存版を選択してください')
    return value


def _weight(value):
    if type(value) not in (int, float) or not 0 <= value <= MAX_WEIGHT or not math.isfinite(value):
        raise ValueError('重要度は0〜20を入力してください')
    return value


def _build(row, catalog, *, optional_moves=False):
    sid, fast, c1, c2 = (row[key] for key in BUILD)
    sid = canonical_export_species(sid) if type(sid) is str else None
    if sid not in catalog:
        raise ValueError('登録済みのポケモン・フォームIDを指定してください')
    if not all(type(move) is str for move in (fast, c1, c2)):
        raise ValueError('技IDを確認してください')
    if not optional_moves and (is_mega_form(sid) or sid.startswith('minior')):
        raise ValueError('通常GLのシナリオで計算できるポケモンを指定してください')
    entry = catalog[sid]
    if (not optional_moves or any((fast, c1, c2))) and (
        fast not in entry['fastMoves'] or not valid_charged_pair(c1, c2, entry['chargedMoves'])
    ):
        raise ValueError(f'{sid} の技構成を確認してください')
    return dict(zip(BUILD, (sid, fast, c1, c2)))


def _rows(value, catalog):
    if type(value) is not list or not 1 <= len(value) <= MAX_ROWS:
        raise ValueError('シナリオは1〜500技構成までです')
    rows, seen, groups = [], set(), {}
    for item in value:
        _obj(item, (*BUILD, 'weight', 'locked', 'reason'))
        build = _build(item, catalog)
        key = _build_key(build)
        weight, locked = _weight(item['weight']), item['locked']
        reason = _text(item['reason'], 400)
        group = (weight, locked, reason)
        if type(locked) is not bool or key in seen or groups.get(build['species'], group) != group:
            raise ValueError('重複する技構成、または同じフォーム内で異なる重要度・固定があります')
        groups[build['species']] = group
        seen.add(key)
        rows.append(dict(build, weight=weight, locked=locked, reason=reason))
    return rows


def _build_key(row):
    return row['species'], row['fast'], *sorted((row['charged1'], row['charged2']))


def _ref(row):
    return {'id': row['id'], 'revision': row['revision']}


def _count(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError('統計の件数は分母以内の整数を指定してください')
    return value


def _stats(value, catalog):
    if value is None:
        return None
    _obj(value, ('source', 'period', 'league', 'adoption_denominator', 'selection_denominator', 'rows'))
    denominators = {metric: _count(value[f'{metric}_denominator'], 10_000_000)
                    if value[f'{metric}_denominator'] is not None else None
                    for metric in ('adoption', 'selection')}
    if any(n == 0 for n in denominators.values()):
        raise ValueError('統計の分母は1以上を指定してください')
    rows = value['rows']
    if type(rows) is not list or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError('統計は1〜500行までです')
    seen, checked = set(), []
    for item in rows:
        _obj(item, (*BUILD, 'adoption', 'selection', 'proposal'))
        build = _build(item, catalog, optional_moves=True)
        key = _build_key(build)
        if key in seen:
            raise ValueError('同じポケモン・フォーム・技構成の統計が重複しています')
        seen.add(key)
        counts = {}
        for metric, denominator in denominators.items():
            number = item[metric]
            if number is not None and denominator is None:
                raise ValueError('件数を記載した統計の分母を入力してください')
            counts[metric] = None if number is None else _count(number, denominator)
        proposal = None if item['proposal'] is None else _weight(item['proposal'])
        checked.append(dict(build, **counts, proposal=proposal))
    return {key: _text(value[key], 150, required=True) for key in ('source', 'period', 'league')} | {
        **{f'{metric}_denominator': n for metric, n in denominators.items()}, 'rows': checked,
    }


def statistics(payload, catalog):
    """Parse one dataset and propose importance without merging observed periods."""
    _obj(payload, ('source', 'period', 'league', 'adoption_denominator', 'selection_denominator', 'csv'))
    content = payload['csv']
    if type(content) is not str or len(content.encode('utf-8')) > 80_000:
        raise ValueError('統計CSVは80KBまでです')
    headings = (*BUILD, 'adoption', 'selection', 'proposal')
    rows = []
    try:
        for line in csv.reader(io.StringIO(content.lstrip('\ufeff')), strict=True):
            line = [field.strip() for field in line]
            if not any(line) or (not rows and tuple(line) == headings):
                continue
            if len(line) != len(headings) or len(rows) == MAX_ROWS:
                raise ValueError('統計CSVは7列、最大500行を指定してください')
            species, fast, charged1, charged2, adoption, selection, proposal = line
            try:
                counts = [int(value) if value else None for value in (adoption, selection)]
            except ValueError as exc:
                raise ValueError('統計CSVの採用件数と選出件数には整数を入力してください') from exc
            try:
                weight = float(proposal) if proposal else None
            except ValueError as exc:
                raise ValueError('統計CSVの手動候補には0〜20の数値を入力してください') from exc
            rows.append(dict(species=species, fast=fast.upper(), charged1=charged1.upper(),
                             charged2=charged2.upper(), adoption=counts[0], selection=counts[1],
                             proposal=weight))
    except csv.Error as exc:
        raise ValueError('統計CSVの入力を確認してください') from exc
    observed = _stats({key: value for key, value in payload.items() if key != 'csv'} | {'rows': rows}, catalog)
    proposals = []
    # Move-specific counts can be subsets of a form-wide count. Never sum them.
    for row in observed['rows']:
        if row['fast']:
            continue
        if row['proposal'] is not None:
            weight, reason = row['proposal'], '入力した変更候補'
        elif row['adoption'] is not None:
            denominator = observed['adoption_denominator']
            weight = OBSERVATION_SCALE * row['adoption'] / denominator
            reason = f'フォーム別の観測採用率 {row["adoption"]}/{denominator} × 提案用係数5'
        else:
            continue
        proposals.append({'species': row['species'], 'weight': weight, 'reason': reason})
    return {'statistics': observed, 'proposals': proposals}


def _verify_locked(previous, rows, unlocked):
    if type(unlocked) is not list or len(unlocked) > MAX_ROWS or any(type(sid) is not str for sid in unlocked):
        raise ValueError('固定解除の指定を確認してください')
    locked = {r['species']: r['weight'] for r in previous if r['locked']}
    if set(unlocked) - locked.keys():
        raise ValueError('固定中だったポケモンだけ解除できます')
    current = {r['species']: (r['weight'], r['locked']) for r in rows}
    if any(current.get(sid) != (w, True) for sid, w in locked.items() if sid not in unlocked):
        raise ValueError('固定中の重要度を変更するには固定を解除してください')


class ScenarioStore:
    def __init__(self, battle_store):
        self.store = battle_store

    def revalidate(self, draft, catalog, gm_sha):
        '''Update a draft's calculation version after checking the current game data.'''
        _stage(draft.get('id'))
        clean = {**draft, 'rows': _rows(draft.get('rows'), catalog), 'gm_sha256': gm_sha}
        if clean['id'] != 'current':
            parent = self.generation_basis(clean['id'], gm_sha)
            clean['baseline'] = _ref(parent)
        else:
            _stats(clean.get('statistics'), catalog)
        return clean

    @property
    def owner(self):
        return self.store.owner_scope

    @staticmethod
    def _exists(db):
        return db.execute('SELECT 1 FROM sqlite_schema WHERE name=? AND type=\'table\'', (TABLE,)).fetchone()

    def _get(self, db, stage, revision=None):
        if stage not in STAGES:
            raise ValueError('シナリオを選択してください')
        if revision is None:
            row = db.execute(f'SELECT revision,body,digest FROM {TABLE} WHERE owner_scope=? AND stage=? ORDER BY revision DESC LIMIT 1',
                             (self.owner, stage)).fetchone()
        else:
            row = db.execute(f'SELECT revision,body,digest FROM {TABLE} WHERE owner_scope=? AND stage=? AND revision=?',
                             (self.owner, stage, revision)).fetchone()
        if row is None:
            return None
        rev, body, digest = row
        if type(body) is not bytes or len(body) > MAX_REQUEST_BYTES or hashlib.sha256(body).hexdigest() != digest:
            raise ScenarioUnavailable('保存したシナリオを確認できません')
        value = json.loads(body)
        if value.get('id') != stage or value.get('revision') != rev:
            raise ScenarioUnavailable('保存したシナリオの版を確認できません')
        return value

    def list(self):
        if not self.store.path.exists():
            return []
        with self.store._reader() as db:
            if not self._exists(db):
                return []
            return [item for stage in STAGES if (item := self._get(db, stage))]

    def resolve_many(self, refs):
        if type(refs) is not list or len(refs) != len(STAGES):
            raise ValueError('3環境の保存版を選択してください')
        for stage, ref in zip(STAGES, refs):
            _obj(ref, ('id', 'revision'))
            if ref['id'] != stage:
                raise ValueError('3環境の保存版を選択してください')
            _revision(ref['revision'])
        if self.store.path.exists():
            with self.store._reader() as db:
                if self._exists(db):
                    result = [self._get(db, stage, ref['revision']) for stage, ref in zip(STAGES, refs)]
                    if all(item is not None for item in result):
                        return result
        raise ScenarioConflict('3環境の保存版を再選択してください')

    def seed(self, stage, gm_sha, *, preset=None, weights=None):
        stage = _stage(stage)
        existing = {item['id']: item for item in self.list()}
        if stage in existing:
            raise ScenarioConflict('別の画面で保存されました。保存版を読み込んでください')
        pos = STAGES.index(stage)
        if pos == 0:
            if preset is None or preset.get('available') is False or preset['cp'] != 1500:
                raise ValueError('通常GLの利用可能なメタを選んでください')
            source = {key: preset[key] for key in ('id', 'sha256', 'name')}
            weights = weights or {}
            rows, seen = [], set()
            for values in _parse(preset['csv'], trusted=True):
                sid = canonical_export_species(values[0])
                build = dict(zip(BUILD, (sid, *values[1:])))
                key = _build_key(build)
                if key in seen or is_mega_form(sid) or sid.startswith('minior'):
                    continue
                seen.add(key)
                weight = _weight(weights.get(sid, 1))
                rows.append(dict(build, weight=weight, locked=False, reason='選択中のメタの重要度'))
            baseline = None
        else:
            parent = existing.get(STAGES[pos-1])
            if parent is None or parent['gm_sha256'] != gm_sha:
                raise ScenarioConflict('前段階を現在のゲームデータで保存してください')
            rows = [row.copy() for row in parent['rows']]
            for row in rows:
                if not row['locked']:
                    row['reason'] = '前段階の保存済み重要度'
            source, baseline = parent['source'], _ref(parent)
        return dict(id=stage, revision=0, name=NAMES[pos], reason='', kind='observation' if not pos else 'hypothesis',
                    ruleset=RULESET, gm_sha256=gm_sha, source=source, baseline=baseline, statistics=None, rows=rows)

    def generation_basis(self, stage, gm_sha):
        pos = STAGES.index(_stage(stage))
        if not pos:
            raise ValueError('予測環境を選択してください')
        saved = {item['id']: item for item in self.list()}
        parent = saved.get(STAGES[pos-1])
        if parent is None or parent['gm_sha256'] != gm_sha:
            raise ScenarioConflict('前段階を現在のゲームデータで保存してください')
        if pos == 2 and parent['baseline']:
            with self.store._reader() as db:
                old = self._get(db, 'current', parent['baseline']['revision'])
            if old is None:
                raise ScenarioUnavailable('第1段階の基準を確認できません')
            previous = {row['species']: row['weight'] for row in old['rows']}
            parent = {**parent, 'increases': {
                row['species']: row['weight'] - previous.get(row['species'], 0) for row in parent['rows']
            }}
        return parent

    def save(self, payload, catalog, gm_sha, resolve_preset):
        _obj(payload, ('draft', 'unlocked'))
        draft = _obj(payload['draft'], ('id', 'revision', 'name', 'reason', 'kind', 'ruleset',
                                       'gm_sha256', 'source', 'baseline', 'statistics', 'rows'))
        stage = _stage(draft['id'])
        rev = _revision(draft['revision'], minimum=0)
        if draft['gm_sha256'] != gm_sha:
            raise ScenarioConflict('ゲームデータが更新されました。保存版を読み込んでください')
        rows = _rows(draft['rows'], catalog)
        name = _text(draft['name'], 80, required=True)
        reason = _text(draft['reason'], 400, required=stage != 'current')
        stats = _stats(draft['statistics'], catalog) if stage == 'current' else None

        with self.store._writer(critical=True) as db:
            db.execute(SCHEMA)
            existing = self._get(db, stage)
            if rev != (existing['revision'] if existing else 0):
                raise ScenarioConflict('別の画面で更新されました。保存版を読み込んでください')
            baseline = None
            if stage == 'current':
                if existing:
                    source, prior = existing['source'], existing['rows']
                else:
                    supplied = _obj(draft['source'], ('id', 'sha256', 'name'))
                    preset = resolve_preset(supplied['id'])
                    if preset['sha256'] != supplied['sha256'] or preset.get('available') is False or preset['cp'] != 1500:
                        raise ScenarioConflict('元のメタが更新されました。選択し直してください')
                    source = {key: preset[key] for key in ('id', 'sha256', 'name')}
                    prior = []
            else:
                parent_id = STAGES[STAGES.index(stage)-1]
                requested = _obj(draft['baseline'], ('id', 'revision'))
                if requested['id'] != parent_id:
                    raise ValueError('前段階の保存版を指定してください')
                parent = self._get(db, parent_id, _revision(requested['revision']))
                latest_parent = self._get(db, parent_id)
                if parent is None or parent['gm_sha256'] != gm_sha or (
                    requested != (existing or {}).get('baseline') and requested != _ref(latest_parent)
                ):
                    raise ScenarioConflict('前段階の保存版が更新されました。変更案を作り直してください')
                source, baseline = parent['source'], _ref(parent)
                prior = existing['rows'] if existing else parent['rows']
            _verify_locked(prior, rows, payload['unlocked'])
            record = {'id': stage, 'revision': rev+1, 'name': name, 'reason': reason,
                      'kind': 'observation' if stage == 'current' else 'hypothesis',
                      'ruleset': RULESET, 'gm_sha256': gm_sha, 'source': source, 'baseline': baseline,
                      'statistics': stats, 'rows': rows}
            body = json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
            if len(body) > MAX_REQUEST_BYTES:
                raise ValueError('シナリオの保存容量を超えました')
            db.execute(f'INSERT INTO {TABLE} VALUES (?,?,?,?,?)',
                       (self.owner, stage, rev+1, body, hashlib.sha256(body).hexdigest()))
        return record


def generate(parent, rows, catalog, compare):
    """Use bounded 1–1 shield legal matchups. Predictions remain separate from observations."""
    candidates = _rows(rows, catalog)
    by_species = {}
    increases = parent.get('increases')
    ranked = sorted(parent['rows'], key=lambda row: (
        -(increases or {}).get(row['species'], 0), -row['weight'],
    ))
    for row in ranked:
        if row['weight'] > 0:
            by_species.setdefault(row['species'], row)
    targets = [row for sid, row in by_species.items() if increases is None or increases.get(sid, 0) > 0][:3]
    targets_by_species = {r['species'] for r in targets}
    challengers = {}
    for row in sorted(candidates, key=lambda row: -row['weight']):
        if not row['locked'] and row['species'] not in targets_by_species:
            challengers.setdefault(row['species'], row)
    challengers = list(challengers.values())[:12]
    if not targets or not challengers:
        return {'baseline': _ref(parent), 'targets': [r['species'] for r in targets], 'proposals': []}
    ratings = compare(challengers, targets)
    if len(ratings) != len(challengers) or any(len(row) != len(targets) for row in ratings):
        raise ScenarioUnavailable('仮説を作るための対面計算を完了できませんでした')
    proposals = []
    for row, scores in zip(challengers, ratings):
        evidence = [{'species': fo['species'], 'rating': score} for fo, score in zip(targets, scores)
                    if type(score) is int and score > 500]
        if not evidence:
            continue
        base = by_species.get(row['species'], row)['weight']
        weight = round(min(MAX_WEIGHT, base + len(evidence) * 0.5), 2)
        if weight > base:
            won = '、'.join(f'{item["species"]} ({item["rating"]})' for item in evidence)
            proposals.append({'species': row['species'], 'weight': weight, 'evidence': evidence,
                              'reason': f'盾1対1の対面候補 {won}。勝った対面1件につき重要度+0.5（仮説）'})
    return {'baseline': _ref(parent), 'targets': [r['species'] for r in targets], 'proposals': proposals}
