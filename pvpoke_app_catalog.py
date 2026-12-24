"""Japanese aliases and validated PvPoke defaults for the active game data."""
from collections import defaultdict
import json
from pathlib import Path

from pvpoke_app_defaults import NAMES_JA, GL_MOVES, SOURCES
from pvpoke_app_labels import assign_nickname_codes, japanese_form_suffix
from pvpoke_app_sizes import pumpkin_aliases, pumpkin_display_name
from pvpoke_mega import base_species_id, is_mega_form

# Officially unlocked on October 13, but absent from the pinned PvPoke tag data.
# https://pokemongo.com/news/fall-marathon-buddy-trek-2026
SUPER_MAX_CATALOG_OVERRIDES = frozenset({"manectric_mega"})

# Fallback Japanese names for recently added official moves not yet in flashcard_catalog.json.
MOVE_JA_FALLBACKS = {
    'SOAK': 'みずびたし',
    'CHILLING_WATER_PLUS': 'ひやみず+',
    'MOONBLAST_PLUS': 'ムーンフォース+',
}


def load_pvpoke_gl_update_info() -> dict:
    """Load validated GL recommendations with visible fallback status."""
    path = Path(__file__).resolve().parent / 'data' / 'pvpoke_recommended_moves.json'
    if not path.is_file():
        return {
            'status': 'fallback_missing',
            'moves': {},
            'commit': '',
            'source_commit_date': '',
            'updated_at': '',
            'source_url': '',
            'error': None,
        }
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
        if raw.get('schema') != 1 or raw.get('league') != 'great':
            raise ValueError('unexpected schema or league')
        moves = raw.get('moves')
        if not isinstance(moves, dict):
            raise ValueError('moves map missing')
        return {
            'status': 'ok',
            'moves': moves,
            'commit': str(raw.get('source_commit', ''))[:12],
            'source_commit': str(raw.get('source_commit', '')),
            'source_commit_date': str(raw.get('source_commit_date', '')),
            'updated_at': str(raw.get('updated_at', '')),
            'source_url': str(raw.get('source_url', '')),
            'error': None,
        }
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return {
            'status': 'fallback_invalid',
            'moves': {},
            'commit': '',
            'source_commit_date': '',
            'updated_at': '',
            'source_url': '',
            'error': f'{type(exc).__name__}: {str(exc)[:160]}',
        }


def load_pvpoke_gl_updates() -> tuple[dict, str]:
    """Best-effort public ranking overlay; the pinned snapshot is always a fallback."""
    info = load_pvpoke_gl_update_info()
    return info['moves'], info['commit']


def legal_moves(moves, entry):
    return (isinstance(moves, (list, tuple)) and len(moves) == 3
            and moves[0] in entry.get('fastMoves', [])
            and moves[1] in entry.get('chargedMoves', [])
            and ((moves[2] == '' and len(set(entry.get('chargedMoves', []))) == 1)
                 or (moves[2] in entry.get('chargedMoves', []) and moves[1] != moves[2])))


def _recommendation_slots(moves):
    if isinstance(moves, (list, tuple)) and len(moves) == 2:
        return (*moves, '')
    return moves


def enrich_catalog(payload: dict, species: dict) -> None:
    updated, updated_commit = load_pvpoke_gl_updates()
    by_dex = defaultdict(list)
    for sid, p in species.items():
        by_dex[p.get('dex')].append(sid)
    for sid, entry in payload.items():
        raw = species[sid]
        tags = raw.get('tags') or ()
        if is_mega_form(sid) or 'mega' in tags:
            entry['default_mega_level'] = 4 if 'supermega' in tags or sid in SUPER_MAX_CATALOG_OVERRIDES else 3
        ja = NAMES_JA.get(raw.get('dex'))
        aliases = []
        if ja:
            siblings = by_dex[raw.get('dex')]
            plain = [x for x in siblings if '_' not in x]
            if not plain:
                plain = [x for x in siblings if not any(
                    word in x.split('_') for word in ('shadow', 'mega', 'galarian', 'alolan', 'hisuian', 'paldean'))]
            if plain == [sid]:
                aliases.append(ja)
            region = next((label for word, label in (
                ('galarian', 'ガラル'), ('alolan', 'アローラ'),
                ('hisuian', 'ヒスイ'), ('paldean', 'パルデア')) if word in sid.split('_')), None)
            shadow = 'shadow' in sid.split('_')
            if region:
                names = [region + ja, ja + '(' + region + ')']
                if shadow:
                    names = (['shadow ' + x for x in names] + ['シャドウ' + x for x in names]
                             + [x + gap + '(シャドウ)' for x in names for gap in ('', ' ')])
                aliases.extend(names)
            elif shadow:
                base = sid.removesuffix('_shadow')
                if base in plain:
                    aliases.extend(['shadow ' + ja, 'シャドウ' + ja, ja + ' shadow',
                                    ja + '(シャドウ)', ja + ' (シャドウ)'])
            english = entry.get('name') or sid
            suffix = english[english.find('('):] if '(' in english else ''
            localized = japanese_form_suffix(suffix)
            if suffix:
                # Accept the source display form with or without the space
                # preceding parentheses, regardless of Japanese/English suffix.
                aliases.extend([ja + suffix, ja + ' ' + suffix, ja + localized, ja + ' ' + localized])
            if sid.endswith('_mega_x'):
                aliases.extend(['メガ' + ja + 'X', 'メガ' + ja + ' X', 'メガ' + ja + '(X)', ja + '(X)', ja + ' (X)'])
            elif sid.endswith('_mega_y'):
                aliases.extend(['メガ' + ja + 'Y', 'メガ' + ja + ' Y', 'メガ' + ja + '(Y)', ja + '(Y)', ja + ' (Y)'])
            elif 'primal' in sid:
                aliases.extend(['ゲンシ' + ja, 'ゲンシ ' + ja])
            elif 'mega' in sid:
                aliases.extend(['メガ' + ja, 'メガ ' + ja])
            eng_base = english[:english.find('(')].strip() if '(' in english else english
            if eng_base:
                if sid.endswith('_mega_x'):
                    aliases.extend(['Mega ' + eng_base + ' X', 'Mega ' + eng_base + 'X'])
                elif sid.endswith('_mega_y'):
                    aliases.extend(['Mega ' + eng_base + ' Y', 'Mega ' + eng_base + 'Y'])
                elif 'primal' in sid:
                    aliases.extend(['Primal ' + eng_base, 'Primal' + eng_base])
                elif 'mega' in sid:
                    aliases.extend(['Mega ' + eng_base, 'Mega' + eng_base])
            entry['name_ja'] = ja + localized if suffix else ja + ((' (' + region + ')') if region else '')
            if sid == 'oinkologne' and 'oinkologne_male' not in species:
                # PvPoke's unsuffixed ID is the male form. Android always writes its sex.
                aliases.extend([ja + '(オス)', ja + ' (オス)'])
            # Minior begins PvP battles in Meteor Form and changes to Core mid-battle.
            # Unlike regional forms, an unqualified Japanese name is unambiguous here.
            if sid == 'minior_meteor':
                entry['name_ja'] = ja + ' (流星)'
                aliases.extend([ja, ja + '(流星)', ja + ' (流星)',
                                ja + ' 流星', ja + ' 流星フォルム'])
            elif sid == 'minior_core':
                entry['name_ja'] = ja + ' (コア)'
                aliases.extend([ja + '(コア)', ja + ' (コア)',
                                ja + ' コア', ja + ' コアフォルム'])
        pumpkin_name = pumpkin_display_name(sid)
        if pumpkin_name:
            entry['name_ja'] = pumpkin_name
            aliases.extend(pumpkin_aliases(sid))
        entry['aliases'] = list(dict.fromkeys(aliases))
        moves = _recommendation_slots(updated.get(sid))
        move_source = 'PvPoke GL overall / ' + updated_commit
        if not legal_moves(moves, entry):
            # A delayed or partial ranking must not erase the last valid default.
            moves = _recommendation_slots(GL_MOVES.get(sid))
            move_source = 'PvPoke GL overall / ' + SOURCES['retrieved']
            if not moves and ('mega' in sid or 'primal' in sid):
                base_moves = _recommendation_slots(updated.get(base_species_id(sid)))
                if legal_moves(base_moves, entry):
                    moves = base_moves
                    move_source = '通常形態の推奨技を継承'
                else:
                    base_moves = _recommendation_slots(GL_MOVES.get(base_species_id(sid)))
                    if base_moves:
                        moves = base_moves
                        move_source = '通常形態の推奨技を継承'
        if not moves and sid in ('minior_meteor', 'minior_core'):
            # An explicit, GameMaster-validated provisional moveset until a
            # curated PvPoke GL recommendation becomes available.
            moves = ('ROLLOUT', 'POWER_GEM', 'ACROBATICS')
            move_source = 'メテノ暫定技（最適技を保証しない）'
        if legal_moves(moves, entry):
            entry['default_moves'] = dict(zip(('fast', 'charged1', 'charged2'), moves))
            entry['default_moves_source'] = move_source

    assign_nickname_codes(payload)

