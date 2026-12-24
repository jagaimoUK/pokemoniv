#!/usr/bin/env python3
"""Compile downloaded PvPoke snapshots; no network or application credentials.

Usage: python tools/build_flashcard_catalog.py /directory/with/upstream/files
Input names: gamemaster.json, rankings-{1500,2500,10000}.json, move_names.csv.
Review-only: python tools/build_flashcard_catalog.py PINNED_DIR --review-only
    --manifest MANIFEST --previous PREVIOUS_CATALOG_FILE
    --expected-manifest-sha256 HEX --expected-previous-sha256 HEX
    --review-dir NEW_DIRECTORY
The pinned directory additionally contains legacy.csv and presets.json.
This mode creates an unapproved candidate and receipt, NEVER publishes a catalog.
Obtain the two expected digests independently of candidate generation.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
import argparse
import csv
import io
import hashlib
import json
from pathlib import Path
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pvpoke_app_catalog import enrich_catalog
from pvpoke_batch_v2 import charged_move_pool
from pvpoke_flashcards import rows_from_csv
from pvpoke_meta_presets import bundled
from tools.verify_flashcard_catalog import (RAW, FILES, canonical, load, sha,
                                             require, verify_manifest)
from tools.stage_flashcard_catalog import prepare_stage


def normal(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', s).lower() if c.isalnum())


def compile_catalog(raw, retrieved):
    """Compile the captured byte snapshot, without writing any files."""
    gm = load(raw['gamemaster.json'])
    # Upstream duplicate aliases are not independent playable forms.
    raw_species = {p['speciesId']: p for p in gm['pokemon']
                   if 'duplicate' not in (p.get('tags') or ())}
    enriched = {sid: {'name': p['speciesName'], 'fastMoves': p['fastMoves'],
                      'chargedMoves': charged_move_pool(p, 10000)} for sid, p in raw_species.items()}
    enrich_catalog(enriched, raw_species)
    translations = {}
    for row in csv.DictReader(io.StringIO(raw['move_names.csv'].decode('utf-8'))):
        translations.setdefault(row['move_id'], {})[row['local_language_id']] = row['name']
    japanese = {normal(r['9']): r.get('1', r.get('11')) for r in translations.values() if '9' in r}
    moves = {m['moveId']: {'name': m['name'], 'ja': japanese.get(normal(m['name'])) or m['name'],
                          'gain': m.get('energyGain', 0), 'cost': m.get('energy', 0),
                          'turns': m.get('turns') or m.get('cooldown', 0) // 500} for m in gm['moves']}
    species = {sid: {'name': p['name'], 'ja': p.get('name_ja', p['name']),
                     'aliases': p['aliases'], 'fast': [m for m in p['fastMoves'] if moves.get(m, {}).get('gain', 0)>0],
                     'charged': [m for m in p['chargedMoves'] if 0<moves.get(m, {}).get('cost', 0)<=100]}
               for sid, p in enriched.items()}
    leagues = []
    for cap, name in [(1500, 'スーパーリーグ'), (2500, 'ハイパーリーグ'), (10000, 'マスターリーグ')]:
        ranked = load(raw[f'rankings-{cap}.json'])
        rows, invalid = [], []
        for p in ranked:
            sid = p['speciesId']; chosen = p['moveset']; s = species.get(sid)
            if not s or len(chosen) != 3 or chosen[1] == chosen[2] or chosen[0] not in s['fast'] or not all(c in s['charged'] for c in chosen[1:]):
                invalid.append(sid); continue
            rows.append({'species': sid, 'fast': chosen[:1], 'charged': chosen[1:], 'score': p['score']})
        leagues.append({'id': 'rank:' + str(cap), 'name': name, 'rows': rows, 'unavailable': invalid})
    decks = [{'id': 'meta:legacy', 'name': 'これまでのカスタムメタ', 'source': 'meta',
              'rows': rows_from_csv(raw['legacy.csv'].decode('utf-8'))}]
    for entry in load(raw['presets.json'])['items']:
        if entry.get('available') is not False:
            decks.append({'id': 'meta:' + entry['id'], 'name': entry['name'], 'source': 'meta',
                          'rows': rows_from_csv(entry['csv'])})
    hashes = {name: sha(raw[name]) for name in RAW}
    data = {'version': 1, 'retrieved': retrieved, 'timestamp': gm['timestamp'],
            'sources': {'pvpoke': 'https://github.com/pvpoke/pvpoke/tree/master/src/data',
                        'move_names': 'https://github.com/PokeAPI/pokeapi/blob/master/data/v2/csv/move_names.csv', 'sha256': hashes},
            'species': species, 'moves': moves, 'leagues': leagues, 'decks': decks}
    data['revision'] = hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return data


def today():
    return datetime.now(ZoneInfo('Asia/Tokyo')).date().isoformat()


def render(data):
    return (json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')


def build(source):
    # Legacy developer entry point, preserved for existing tooling. Not a
    # reviewed publication path: new release workflows must stage separately.
    raw = {name: (source / name).read_bytes() for name in RAW}
    raw['legacy.csv'] = (ROOT / 'pvpoke_meta_opponents.csv').read_bytes()
    raw['presets.json'] = canonical(bundled())
    data = compile_catalog(raw, today())
    species, moves, decks, leagues = (data[k] for k in ('species', 'moves', 'decks', 'leagues'))
    target = ROOT/'data/flashcard_catalog.json'
    target.write_bytes(render(data))
    print(f'{len(species)} species, {len(moves)} moves, {len(decks)} decks; {target.stat().st_size} bytes')
    print('Rankings:', [(l['id'], len(l['rows']), len(l['unavailable'])) for l in leagues])


def build_review(source, manifest_file, previous_file, review_dir, *,
                 expected_manifest_sha256, expected_previous_sha256):
    # Read each source once; the same bytes are parsed, hashed, and verified.
    raw = {name: (source / name).read_bytes() for name in FILES}
    previous = previous_file.read_bytes()
    manifest = load(manifest_file.read_bytes())
    require(sha(previous) == expected_previous_sha256, "previous catalog anchor mismatch")
    require(sha(canonical(manifest)) == expected_manifest_sha256, "manifest anchor mismatch")
    verify_manifest(raw, manifest)
    candidate = render(compile_catalog(raw, today()))
    stage = prepare_stage(candidate, previous, raw, manifest,
                          expected_previous_sha256=expected_previous_sha256,
                          expected_manifest_sha256=expected_manifest_sha256)
    # A fresh directory and exclusive file creation avoid overwriting any
    # existing snapshot or evidence, even on an explicit bad output path.
    review_dir.mkdir()
    with (review_dir / 'candidate.json').open('xb') as fp:
        fp.write(stage.candidate)
    with (review_dir / 'proposed_receipt.json').open('xb') as fp:
        fp.write(stage.proposed_receipt)
    print('UNAPPROVED review artifacts only:', review_dir)
    print('candidate sha256:', sha(stage.candidate))
    print('proposed receipt sha256:', sha(stage.proposed_receipt))
    return stage


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--review-only', action='store_true')
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--previous', type=Path)
    parser.add_argument('--expected-manifest-sha256')
    parser.add_argument('--expected-previous-sha256')
    parser.add_argument('--review-dir', type=Path)
    args = parser.parse_args(argv)
    review_args = (args.manifest, args.previous, args.expected_manifest_sha256,
                   args.expected_previous_sha256, args.review_dir)
    if args.review_only:
        if not all(review_args):
            parser.error('--review-only requires manifest, previous, both independently obtained anchors, and new review-dir')
        build_review(args.source, args.manifest, args.previous, args.review_dir,
                     expected_manifest_sha256=args.expected_manifest_sha256,
                     expected_previous_sha256=args.expected_previous_sha256)
    else:
        if any(review_args):
            parser.error('review options require --review-only')
        build(args.source)


if __name__ == '__main__':
    main()
