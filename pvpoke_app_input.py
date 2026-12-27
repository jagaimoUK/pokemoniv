"""Import grouped species/movesets from pasted IV commands or PvPoke CSV.

Parsing validates the entire paste before returning anything to the form.
It never starts a battle, guesses unknown species, or mixes species' ratings.
"""
from __future__ import annotations

from pvpoke_input_limits import MAX_CANDIDATES, MAX_IMPORT_CHARS, MAX_APP_REQUEST_BYTES

import csv
import io
import json
from pathlib import Path
from functools import lru_cache
import re
import unicodedata

from pvpoke_app_sizes import FAMILIES
from pvpoke_form_rules import battle_entry_species, battle_entry_notice
from pvpoke_app_selection import search_string
from pvpoke_selection_quota import load_snapshot, validate_quota
from pvpoke_mega import (compute_cp, load_cpms, base_species_id, can_mega_evolve, discover_reachable_forms,
                         evaluate_gl_mega_score_70_or, is_mega_form, is_shadow_form)

from pvpoke_app_catalog import legal_moves

FIELDS = ('species', 'fast', 'charged1', 'charged2')
TRIPLE = re.compile(r'^\d{1,2}\s*[,/]\s*\d{1,2}\s*[,/]\s*\d{1,2}$')


def app_presets(species: dict, legacy: list[dict], meta_text: str) -> list[dict]:
    """Use all valid active meta movesets, retaining the previous quick picks."""
    rows, seen = [], set()
    candidates = list(legacy)
    for fields in csv.reader(io.StringIO(meta_text)):
        if len(fields) == 4:
            sid, *moves = [x.strip() for x in fields]
            if sid.endswith('_shadow-shadow'):
                sid = sid[:-7]
            candidates.append(dict(zip(FIELDS, [sid, *moves])))
    for candidate in candidates:
        sid = candidate.get('species')
        p = species.get(sid, {})
        if (candidate.get('fast') not in p.get('fastMoves', [])
                or not legal_moves(tuple(candidate.get(k) for k in FIELDS[1:]), p)):
            continue
        key = tuple(candidate[k] for k in FIELDS)
        if key in seen:
            continue
        seen.add(key)
        rows.append({**candidate, 'key': '|'.join(key),
                     'name': candidate.get('name') or p.get('name') or sid})
    return rows


def load_gl_import_rankings() -> tuple[dict, dict]:
    data = load_snapshot()
    normal, mega = data.get('normal_gl'), data.get('mega_gl')
    return tuple(scores if isinstance(scores, dict) else {} for scores in (normal, mega))


def parse_import(text: str, catalog: dict, current: dict | None = None,
                 registered_movesets: dict | None = None, *, all_species_mode: bool = False,
                 rankings: tuple[dict, dict] | None = None,
                 ranking_quota: dict | None = None) -> dict:
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_IMPORT_CHARS:
        raise ValueError('ポケモン名と個体値、またはCSVを貼り付けてください')
    if type(all_species_mode) is not bool:
        raise ValueError('全種モードの指定が不正です')
    species = catalog.get('species', {})
    presets = catalog.get('app_presets') or catalog.get('presets', [])
    current = current or {}
    if not isinstance(current, dict):
        raise ValueError('現在のポケモン情報が不正です')
    registered_movesets = {} if registered_movesets is None else registered_movesets
    if not isinstance(registered_movesets, dict) or len(registered_movesets) > 500:
        raise ValueError('登録技構成の形式を確認してください')
    def normalized(word):
        return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', word).strip().casefold())
    aliases = {}
    for sid, entry in species.items():
        for name in [sid, entry.get('name'), entry.get('name_ja'), *entry.get('aliases', [])]:
            if name:
                aliases.setdefault(normalized(name), set()).add(sid)
    for entry in catalog.get('presets', []):
        if entry.get('name'):
            aliases.setdefault(normalized(entry['name']), set()).add(entry['species'])
    def resolve(word):
        key = normalized(word)
        if key in (*FAMILIES, *FAMILIES.values()):
            raise ValueError(f'{word}: サイズを指定してください（こだましゅ/XS、ちゅうだましゅ/通常、おおだましゅ/XL、ギガだましゅ/XXL）')
        if key.endswith('_shadow-shadow'):
            key = key[:-7]
        # A generic Minior name refers to its in-battle starting (Meteor)
        # form, even if a preset happens to label Core simply as "メテノ".
        if key in ('メテノ', 'minior') and 'minior_meteor' in species:
            return 'minior_meteor'
        matches = aliases.get(key, set())
        return next(iter(matches)) if len(matches) == 1 else None
    ordered_aliases = sorted((x for x in aliases if len(aliases[x]) == 1), key=len, reverse=True)
    def targets(word):
        word = normalized(re.sub(r'^これ以降\s*', '', word))
        exact = resolve(word)
        if exact:
            return [exact]
        found = []
        while word:
            match = next((a for a in ordered_aliases if word.startswith(a)
                          and (len(word) == len(a) or word[len(a)] in ' ,、と・/')), None)
            if match is None:
                return None
            sid = resolve(match)
            if sid not in found:
                found.append(sid)
            word = word[len(match):].lstrip(' ,、と・/')
        return found or None
    sections = []
    section = {'species': None, 'moves': None, 'ivs': [], 'levels': False, 'records': []}
    sections.append(section)
    mode, header = None, None
    def change_section(sids, moves=None, force=False):
        nonlocal section
        if not force and section['species'] is None:
            section['species'], section['moves'] = sids, moves or section['moves']
        else:
            section = {'species': sids, 'moves': moves, 'ivs': [], 'levels': False, 'records': []}
            sections.append(section)
    def add_iv(parts, line):
        if len(parts) != 3 or any(not re.fullmatch(r'\d{1,2}', x.strip()) for x in parts):
            raise ValueError(f'{line}行目: 個体値は攻撃,防御,HPの3つです')
        triple = tuple(int(x) for x in parts)
        if any(x > 15 for x in triple):
            raise ValueError(f'{line}行目: 個体値は0〜15です')
        section['ivs'].append(triple)
        return triple

    def add_record(iv, cp, source, line, status=None, tallest=False):
        if not re.fullmatch(r'\d{1,5}', str(cp)) or not 1 <= int(cp) <= 10000:
            raise ValueError(f'{line}行目: 読み取りCPは1〜10000です')
        sid = resolve(source)
        if sid is None:
            raise ValueError(f'{line}行目: CPを読み取った元のポケモンを特定できません: {source}')
        name = species[sid].get('name', sid).removesuffix(' (Shadow)')
        iv_text = '/'.join(map(str, iv))
        shadow = is_shadow_form(sid)
        if status is not None and (status not in ('normal', 'shadow', 'purified') or
                                   shadow != (status == 'shadow')):
            raise ValueError(f'{line}行目: 読み取った元のポケモンと区分が矛盾しています')
        suffix = {'normal': '&!shadow&!purified', 'purified': '&purified'}.get(status, '')
        record = {'ivs': iv_text, 'cp': int(cp), 'species': sid,
                  'search_string': search_string(name, iv_text, shadow, sid) + f'&cp{int(cp)}' + suffix}
        if status is not None:
            record['pokemon_status'] = status
        if tallest:
            record['tallest'] = True
        section['records'].append(record)

    def record_identity(record):
        return (record['species'], record['cp'], record['ivs'], record.get('pokemon_status'))
    text = unicodedata.normalize('NFKC', text).replace('\ufeff', '').replace('、', ',')
    # Hyphens separated by whitespace are list/paragraph separators, never a
    # negative-IV sign or the export spelling "_shadow-shadow".
    text = re.sub(r'\s+[-–—]\s+', '\n', text)
    iv_pattern = r'\d{1,2}\s*[,/]\s*\d{1,2}\s*[,/]\s*\d{1,2}'
    for number, raw in enumerate(text.splitlines(), 1):
        line = re.sub(r'^[-•]\s+', '', raw.strip())
        if not line or line in ('-', '–', '—') or line.startswith('```'):
            continue
        command = re.fullmatch(r'(?:個体値厳選|個体値リスト|重要個体値)(?:\s+([ds]))?', line, re.I)
        if command:
            if command.group(1) or line == '個体値厳選':
                new_mode = 'detailed' if (command.group(1) or '').lower() == 'd' else 'simple'
                if mode and mode != new_mode:
                    raise ValueError('計算モードが混在しています')
                mode = new_mode
            continue
        observed = re.fullmatch(r'(' + iv_pattern + r')\s+CP\s*(\d+)\s*\|\s*(.+)', line, re.I)
        if observed:
            iv = add_iv(re.split(r'\s*[,/]\s*', observed[1]), number)
            source, *fields = map(str.strip, observed[3].split('|'))
            tallest = bool(fields and normalized(fields[-1]) == 'tallest')
            if tallest:
                fields.pop()
            if len(fields) > 1:
                raise ValueError(f'{number}行目: 読み取った個体の区分が不正です')
            add_record(iv, observed[2], source, number, normalized(fields[0]) if fields else None, tallest)
            continue
        groups = re.findall(iv_pattern, line)
        if groups and not re.sub(iv_pattern, '', line).strip():
            for group in groups:
                add_iv(re.split(r'\s*[,/]\s*', group), number)
            continue
        if line.startswith('#'):
            sids = targets(re.sub(r'^#+\s*', '', line))
            if not sids:
                raise ValueError(f'{number}行目: 種名・フォルムを特定できません: {line}')
            change_section(sids, force=True)
            header = None
            continue
        cleaned = re.sub(r'^(?:ポケモン|種族|species)\s*:\s*', '', line, flags=re.I)
        sid = resolve(cleaned)
        if sid:
            if section['species'] != [sid] or section['ivs']:
                change_section([sid])
            continue
        move_line = re.sub(r'^(?:技構成|技|moves)\s*:\s*', '', line, flags=re.I)
        fields = [x.strip() for x in next(csv.reader([move_line]))]
        if fields and fields[0].casefold() == 'species' and len(fields) >= 7:
            header = [x.casefold() for x in fields]
            continue
        if header is not None:
            if len(fields) != len(header):
                raise ValueError(f'{number}行目: CSVの列数が一致しません')
            row = dict(zip(header, fields))
            if not {*FIELDS, 'atk', 'def', 'hp'} <= row.keys():
                raise ValueError('CSVにはspecies,fast,charged1,charged2,atk,def,hp列が必要です')
            sid = resolve(row['species'])
            if not sid:
                raise ValueError(f'{number}行目: ポケモンが見つかりません')
            change_section([sid], tuple(row[k].upper() for k in FIELDS[1:]), force=True)
            add_iv([row[k] for k in ('atk', 'def', 'hp')], number)
            # Only an explicitly observed CP is a search constraint. A simulator's
            # generic `cp` column may be powered-up CP and must never be inferred.
            if row.get('source_cp'):
                add_record(section['ivs'][-1], row['source_cp'], row.get('source_species') or row['species'], number)
            section['levels'] = 'level' in row
            continue
        if len(fields) in (4, 7, 8) and resolve(fields[0]):
            sid, moves = resolve(fields[0]), tuple(x.upper() for x in fields[1:4])
            if len(fields) == 4 and section['species'] == [sid] and section['moves'] is None:
                section['moves'] = moves
            else:
                change_section([sid], moves, force=section['species'] is not None)
            if len(fields) in (7, 8):
                add_iv(fields[-3:], number)
                section['levels'] = len(fields) == 8
            continue
        if (len(fields) == 3 and all(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', x) for x in fields[:2])
                and (fields[2] == '' or re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', fields[2]))):
            if section['moves'] is not None and section['ivs'] and section['moves'] != tuple(x.upper() for x in fields):
                raise ValueError('同じ区間内に異なる技指定があります。見出しで区間を分けてください')
            section['moves'] = tuple(x.upper() for x in fields)
            continue
        raise ValueError(f'{number}行目を読み取れません: {line[:80]}。分からない部分を修正してください')
    def valid(sid, moves):
        p = species[sid]
        return legal_moves(moves, p)
    def selected_registered(sid):
        """Browser-owned enabled configurations; never trust unvalidated move IDs."""
        rows = registered_movesets.get(sid, [])
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError(f'{species[sid].get("name_ja") or sid}: 登録技構成の形式を確認してください')
        selected = []
        for row in rows:
            if not isinstance(row, dict) or row.get('species') != sid:
                raise ValueError(f'{species[sid].get("name_ja") or sid}: 登録技構成の種類が一致しません')
            if row.get('enabled') is False:
                continue
            values = tuple(row.get(k) for k in FIELDS[1:])
            if not all(isinstance(value, str) for value in values) or not valid(sid, values):
                raise ValueError(f'{species[sid].get("name_ja") or sid}: 登録技構成が現在のPvPokeデータと一致しません。設定で確認してください')
            selected.append(row)
        return selected

    normal_scores, mega_scores = load_gl_import_rankings() if rankings is None else rankings
    quota_settings = validate_quota(ranking_quota) if ranking_quota is not None else None
    quota_overrides = quota_settings["overrides"] if quota_settings else {}
    score_floor = min((floor for floor, count in quota_settings["bands"] if count),
                      default=70) if quota_settings else 70
    reachable, verdicts = {}, {}
    mega_by_base = {}
    for sid in species:
        if is_mega_form(sid) and not is_shadow_form(sid):
            mega_by_base.setdefault(base_species_id(sid), []).append(sid)
    jobs, notices = {}, []
    filtered = set()

    # An observed CP belongs to the owned form, not to the battle target.
    # Never let the optimizer solve an impossible evolution by lowering PL.
    table = catalog.get('cpms')
    if not table and any(part['records'] for part in sections) and any(
            p.get('baseStats') for p in species.values()):
        table = load_cpms()
    cp_held = set()
    over_cap, uncertain = set(), set()

    @lru_cache(maxsize=8192)
    def owned_levels(owned, iv_text, cp):
        stats = species[owned].get('baseStats')
        if not stats or not table:
            return ()
        iv = dict(zip(('attack', 'defense', 'hp'), map(int, iv_text.split('/'))))
        # Only observed player levels, including the best-buddy boost.
        lo, hi = 2, min(102, len(table) + 1)
        while lo <= hi:
            mid = (lo + hi) // 2
            if compute_cp(stats, iv, mid / 2, table) <= cp:
                lo = mid + 1
            else:
                hi = mid - 1
        matches = []
        while hi >= 2 and compute_cp(stats, iv, hi / 2, table) == cp:
            matches.append(hi / 2)
            hi -= 1
        return matches

    def observed_target(row, target):
        if target == row['species']:
            return row['cp'], row['cp']
        levels = owned_levels(row['species'], row['ivs'], row['cp'])
        stats = species[target].get('baseStats')
        if not levels or not stats:
            return None, None
        iv = dict(zip(('attack', 'defense', 'hp'), map(int, row['ivs'].split('/'))))
        cps = [compute_cp(stats, iv, level, table) for level in levels]
        return min(cps), max(cps)

    def cleanup_scope(row):
        # GO IV filters use buckets, not exact IVs. Be conservative with
        # status changes, but never block unrelated species with the same CP.
        return row['search_string'].split('&', 1)[0].casefold(), row['cp']

    # An observation is not a tag instruction. Remove marked rows, and
    # any same-species/CP overlap that GO could return for a normal search,
    # before jobs, regular recommendations, rename or discard see them.
    tallest_by_identity = {}
    for part in sections:
        for row in part["records"]:
            if row.get("tallest"):
                tallest_by_identity[record_identity(row)] = row
    held_scopes = {cleanup_scope(row) for row in tallest_by_identity.values()}
    tallest_overlap = {}
    if held_scopes:
        withheld_bare = False
        for part in sections:
            parsed_ivs = {tuple(map(int, row["ivs"].split("/"))) for row in part["records"]}
            withheld_bare |= any(iv not in parsed_ivs for iv in part["ivs"])
            remaining = []
            for row in part["records"]:
                if cleanup_scope(row) not in held_scopes:
                    remaining.append(row)
                elif not row.get("tallest"):
                    tallest_overlap[record_identity(row)] = row
            remaining_ivs = {tuple(map(int, row["ivs"].split("/"))) for row in remaining}
            # Ambiguous bare IV searches have no source/CP and may include
            # the tallest even if their evaluation target is another form.
            part["ivs"] = [iv for iv in part["ivs"] if iv in remaining_ivs]
            part["records"] = remaining
        if tallest_overlap:
            notices.append(f"TALLEST候補と同じ種・CPで個体を区別できないため、通常の読み取り{len(tallest_overlap)}件を保留しました。元の入力は変更していません")
        if withheld_bare:
            notices.append("TALLEST候補の保護のため、元の種とCPがない個体値は今回の計算対象外です")

    def target_parts(part):
        sids = part['species'] or [current.get('species')]
        records = part['records']
        if not records:
            yield from ((sid, part['ivs'], [], False) for sid in sids)
            return
        observed_ivs = {tuple(map(int, row['ivs'].split('/'))) for row in records}
        bare_ivs = [iv for iv in part['ivs'] if iv not in observed_ivs]
        assigned = {sid: [] for sid in sids}
        if part['moves'] is None:
            for row in records:
                owned = row['species']
                if owned not in reachable:
                    forms = discover_reachable_forms(owned, species, ())
                    normal_forms = [owned, *forms['evolutions']]
                    mega_forms = (sid for base in normal_forms for sid in mega_by_base.get(base, ())
                                  if not is_shadow_form(owned))
                    reachable[owned] = tuple(dict.fromkeys([*normal_forms, *mega_forms]))
                for sid in reachable[owned]:
                    assigned.setdefault(sid, []).append(row)
        for sid in sids:
            for row in records:
                owned = row['species']
                if is_mega_form(sid) and (is_shadow_form(owned) or (
                        owned != sid and not can_mega_evolve(owned, sid, species))):
                    raise ValueError('読み取った元のポケモンから指定メガ形態へ進化できません')
                if part['moves'] is not None or (sid is not None and
                        is_shadow_form(sid) == is_shadow_form(owned)):
                    # An explicit legacy heading assigns its rows to each named
                    # target. Only newly inferred targets require family links.
                    assigned[sid].append(row)
        for sid, rows in assigned.items():
            rows = list({record_identity(r): r for r in rows}.values())
            ivs = [tuple(map(int, row['ivs'].split('/'))) for row in rows]
            if sid in sids:
                ivs = [*bare_ivs, *ivs]
            if not ivs:
                continue
            if rows and part['moves'] is None and not all_species_mode:
                if sid not in verdicts:
                    # Regular GL has no Mega entry. Use the corresponding normal
                    # form's score in that league and the exact form in Mega GL.
                    normal_score = normal_scores.get(base_species_id(sid))
                    mega_score = mega_scores.get(sid)
                    verdict = evaluate_gl_mega_score_70_or(
                        normal_gl_overall=normal_score,
                        mega_gl_overall=mega_score, threshold=max(1, score_floor),
                        all_species_mode=score_floor < 1)
                    if quota_overrides.get(sid, 0) > 0:
                        verdict = {**verdict, "keep": True, "reason": "ranking_quota_override"}
                    if verdict['keep'] and verdict['reason'] == 'ranking_unverified' and normal_score is None and mega_score is None:
                        if sid not in reachable:
                            forms = discover_reachable_forms(sid, species, ())
                            normal_forms = [sid, *forms['evolutions']]
                            mega_forms = (m for base in normal_forms for m in mega_by_base.get(base, ())
                                          if not is_shadow_form(sid))
                            reachable[sid] = tuple(dict.fromkeys([*normal_forms, *mega_forms]))
                        if any(target != sid for target in reachable[sid]):
                            verdict = {**verdict, 'keep': False, 'reason': 'unranked_pre_evolution'}
                    verdicts[sid] = verdict
                if not verdicts[sid]['keep']:
                    filtered.add(sid)
                    if not bare_ivs or sid not in sids:
                        continue
                    ivs, rows = bare_ivs, []
            if rows:
                target = battle_entry_species(sid, species)
                checked = []
                for row in rows:
                    if not table and target != row['species']:
                        # Legacy text-only parser callers have no game catalog.
                        # They can parse the syntax, but cannot certify a target.
                        checked.append({**row, 'cp_review': True})
                        continue
                    lo, hi = observed_target(row, target)
                    # Only the actual Mega battle rules may lower a target's CP.
                    # Explicit Mega jobs are checked with the frozen rules in the UI.
                    if hi is None or (hi > 1500 and not is_mega_form(target)):
                        (over_cap if lo is not None and lo > 1500 else uncertain).add(
                            (target, record_identity(row)))
                        cp_held.add(cleanup_scope(row))
                        continue
                    checked.append({**row, 'target_cp_max': hi})
                rows = checked
                ivs = [tuple(map(int, row['ivs'].split('/'))) for row in rows]
                if sid in sids:
                    ivs = [*bare_ivs, *ivs]
                if not ivs:
                    continue
            yield sid, ivs, rows, bool(rows and part['moves'] is None)

    def verdict_basis(sid):
        if all_species_mode:
            return None
        v = verdicts.get(sid)
        if not v:
            return None
        n_score = v.get('normal_gl_overall')
        m_score = v.get('mega_gl_overall')
        if n_score is not None and 'normal_gl' in v.get('matched_leagues', ()):
            if is_mega_form(sid):
                return f'通常形態 {n_score:g}点（メガGL対象）'
            return f'通常GL {n_score:g}点'
        if m_score is not None and 'mega_gl' in v.get('matched_leagues', ()):
            return f'メガGL {m_score:g}点'
        return None

    for index, part in enumerate(sections):
        if not part['ivs']:
            if part['moves'] is not None:
                raise ValueError('技を指定した区間に個体値がありません。対象の見出しと同じ区間に置いてください')
            continue
        for observed_sid, target_ivs, target_records, reader_target in target_parts(part):
            sid = battle_entry_species(observed_sid, species)
            if sid not in species:
                raise ValueError('個体値に対応するポケモンを指定してください')
            p, warnings = species[sid], []
            entry_notice = battle_entry_notice(observed_sid)
            if entry_notice:
                warnings.append(entry_notice)
            if part['species'] is None:
                warnings.append('ポケモン名の指定がないため現在フォームの種類を使います')
            moves, source, charged3 = part['moves'], '入力で指定', None
            if moves is None:
                # An explicit form choice takes precedence only for unnamed input.
                # Named species use their saved enabled movesets before a catalog default.
                use_current = (part['species'] is None and sid == current.get('species')
                               and any(k in current for k in FIELDS[1:]))
                registered = [] if use_current else selected_registered(sid)
                if use_current:
                    # A partial or malformed explicit form is not a missing
                    # moveset. Never silently substitute a recommendation.
                    if (not all(isinstance(current.get(k), str) and current[k] for k in FIELDS[1:3])
                            or not isinstance(current.get('charged2'), str)):
                        raise ValueError(f'{p.get("name_ja") or sid}: 現在フォームの技構成を確認してください')
                    moves = tuple(current[k].upper() for k in FIELDS[1:])
                    charged3 = current.get('charged3')
                    source = '現在フォームの技構成'
                elif registered:
                    # The browser planner expands ALL enabled configurations.
                    # The parser only needs one valid initial candidate.
                    moves = tuple(registered[0][k] for k in FIELDS[1:])
                    charged3 = registered[0].get('charged3')
                    source = 'ポケモンごとの厳選設定'
                elif p.get('default_moves'):
                    moves = tuple(p['default_moves'][k] for k in FIELDS[1:])
                    source = p.get('default_moves_source', 'PvPoke GL推奨技')
                else:
                    choices = {tuple(v[k] for k in FIELDS[1:]) for v in presets if v['species'] == sid}
                    if len(choices) != 1 and reader_target:
                        fast = p.get('fastMoves', [])
                        charged = list(dict.fromkeys(p.get('chargedMoves', [])))
                        if fast and charged:
                            choices = {(fast[0], charged[0], charged[1] if len(charged)>1 else '')}
                            source = 'GameMaster暫定技（ランキング推奨未取得）'
                    if len(choices) != 1:
                        raise ValueError(f'{p.get("name_ja") or p.get("name") or sid}: 検証済みの推奨技がありません。この種類だけ技構成を指定してください')
                    moves = next(iter(choices))
                    if source == '入力で指定':
                        source = '登録済みの唯一の技構成'
                if charged3 is not None:
                    if not isinstance(charged3, str) or (charged3 and (
                            'mega' not in (p.get('tags') or ()) or charged3 in moves[1:]
                            or charged3 not in (p.get('extraChargedMoves') or []))):
                        raise ValueError(f'{p.get("name_ja") or sid}: 追加ゲージ技を確認してください')
                warnings.append('技省略: ' + source + ' → ' + ','.join((*moves, charged3) if charged3 else moves))
            if not valid(sid, moves):
                raise ValueError(f'{p.get("name_ja") or sid}: 技構成が現在のPvPokeデータと一致しません')
            key = (sid, *moves, charged3)
            if key not in jobs:
                candidate = dict(zip(FIELDS, key))
                if charged3 is not None:
                    candidate['charged3'] = charged3
                jobs[key] = {'candidate': candidate, 'name': p.get('name_ja') or p.get('name') or sid,
                             '_ivs': [], 'warnings': [], 'source_sections': [], 'moves_source': source, 'source_records': []}
            job = jobs[key]
            if reader_target and is_mega_form(sid):
                job['reader_mega'] = True
            job['_ivs'].extend(target_ivs)
            job['source_records'].extend(target_records)
            job['source_sections'].append(index)
            if part['levels']:
                warnings.append('貼り付け元のレベルは使わず計算時にCP1500以下へ調整します')
            job['warnings'] = list(dict.fromkeys([*job['warnings'], *warnings]))
    if filtered:
        notices.append(f'ランキング{score_floor:g}点未満の評価対象: ' + '、'.join(
            species[sid].get('name_ja') or species[sid].get('name') or sid for sid in sorted(filtered)))
    cp_notes = []
    if over_cap:
        cp_notes.append(f'現在のCPまたは進化後CPが1500を超えるため対象外：{len(over_cap)}件')
    if uncertain:
        cp_notes.append(f'元のCP・個体値から進化後の参加可否を確定できないため保留：{len(uncertain)}件')
    if cp_notes:
        notices.extend(cp_notes)
        if not jobs and not tallest_by_identity:
            raise ValueError('計算対象がありません。' + '。'.join(cp_notes))
    if not jobs and filtered and not tallest_by_identity:
        raise ValueError('ランキング判定で計算対象がありません。全種モードで再取り込みできます')
    if not jobs and not tallest_by_identity:
        raise ValueError('個体値がありません。攻撃,防御,HPの順に貼り付けてください')
    for job in jobs.values():
        job['source_records'] = list({record_identity(r): r for r in job['source_records']}.values())
        # A GO search may group different exact IVs/statuses. A missing target
        # is never evidence of dominance. Protect overlapping observed CPs even
        # when the entire target job was dropped and the queue is restored.
        for record in job['source_records']:
            if cleanup_scope(record) in cp_held:
                record['cp_review'] = True
        original = job.pop('_ivs')
        unique = list(dict.fromkeys(original))
        if len(unique) > MAX_CANDIDATES:
            raise ValueError(job['name'] + f': 1種類・1技構成につき{MAX_CANDIDATES}通りまでです。切り捨てずに入力を分けてください')
        if len(unique) != len(original):
            job['warnings'].append(f'重複する個体値{len(original)-len(unique)}件をまとめました')
        job.update(ivs='\n'.join(','.join(map(str, iv)) for iv in unique),
                   candidate_count=len(unique), batch_mode=mode)
        basis = verdict_basis(job['candidate']['species'])
        if basis:
            job['selection_basis'] = basis
    excluded_reasons = []
    for sid in sorted(filtered):
        name = species[sid].get('name_ja') or species[sid].get('name') or sid
        reason = verdicts.get(sid, {}).get('reason')
        excluded_reasons.append(
            f'{name}（ランキング外）' if reason == 'unranked_pre_evolution' else f'{name}（70点未満）'
        )
    values = list(jobs.values())
    output = {'jobs': values, 'group_count': len(values), 'batch_mode': mode,
              'total_candidate_count': sum(x['candidate_count'] for x in values), 'warnings': notices}
    if tallest_by_identity:
        # Deliberately omit search_string: the future dedicated tag flow
        # must re-identify the current individual in Pokémon GO itself.
        def advisory(rows):
            return [{k: row[k] for k in ("ivs", "cp", "species", "pokemon_status", "tallest") if k in row}
                    for row in rows]
        output["tallest_records"] = advisory(tallest_by_identity.values())
        if tallest_overlap:
            output["tallest_review_records"] = advisory(tallest_overlap.values())
    if cp_notes:
        output['cp_notices'] = cp_notes
    if excluded_reasons:
        output['excluded_pre_evolutions'] = excluded_reasons
    if len(values) == 1:
        output.update(values[0])
        if cp_notes:
            output['warnings'] = [*output['warnings'], *cp_notes]
    return output
