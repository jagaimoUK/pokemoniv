"""Public, search-only ranking snapshot; independent of battle/ownership data."""
import json
import logging
import math
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from pvpoke_cleanup_persistence import cache_path, load_cache, save_cache

SEED = Path(__file__).with_name('data') / 'cleanup_rankings.json'
EVOLUTIONS = SEED.with_name('pokemon_species_evolutions_20261019.json')
API = 'https://api.github.com/repos/pvpoke/pvpoke/commits?'
RAW = 'https://raw.githubusercontent.com/pvpoke/pvpoke/'
NORMAL = 'src/data/rankings/all/overall/rankings-1500.json'
MEGA = 'src/data/rankings/mega/overall/rankings-1500.json'
GM = 'src/data/gamemaster/pokemon.json'
JST = timezone(timedelta(hours=9))


def build_snapshot(normal, mega, pokemon, evolution_nodes, commit, source_date):
    ids, by_dex, released, edges = {}, {}, set(), {}
    for row in pokemon:
        sid, dex = row['speciesId'], row['dex']
        if not isinstance(sid, str) or sid in ids or type(dex) is not int or not 1 <= dex <= 9999:
            raise ValueError('Invalid species catalog')
        ids[sid] = dex
        by_dex.setdefault(dex, [None, None])
        if row.get('released') is True:
            released.add(dex)
    def edge(a, b):
        if a != b:
            edges.setdefault(a, set()).add(b)
    for dex, parent in evolution_nodes:
        if parent is not None:
            edge(parent, dex)
    for row in pokemon:
        for target in (row.get('family') or {}).get('evolutions', []):
            if target in ids:
                edge(row['dex'], ids[target])
    counts = []
    for index, rankings in enumerate((normal, mega)):
        seen = set()
        for row in rankings:
            sid, score = row['speciesId'], row['score']
            if sid not in ids or sid in seen or type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 100:
                raise ValueError('Invalid ranking')
            seen.add(sid)
            scores = by_dex[ids[sid]]
            scores[index] = score if scores[index] is None else max(scores[index], score)
        if not seen:
            raise ValueError('Empty ranking')
        counts.append(len(seen))
    return {'source_commit': commit, 'source_date': source_date, 'counts': counts,
            'rows': [[d, *scores, d in released] for d, scores in sorted(by_dex.items())],
            'edges': [[d, sorted(targets)] for d, targets in sorted(edges.items())]}


def protected_dex(snapshot):
    edges = dict(snapshot['edges'])
    high = {d for d, a, b, _ in snapshot['rows'] if any(s is not None and s >= 70 for s in (a, b))}
    # Reverse reachability: all ancestors of any strong form are protected.
    parents = {}
    for d, children in edges.items():
        for child in children:
            parents.setdefault(child, set()).add(d)
    protected, stack = set(high), list(high)
    while stack:
        for parent in parents.get(stack.pop(), ()):
            if parent not in protected:
                protected.add(parent)
                stack.append(parent)
    return protected


def selected_dex(snapshot):
    protected = protected_dex(snapshot)
    return {d for d, _, _, released in snapshot['rows'] if released and d not in protected}


def candidate_dex(snapshot):
    protected = protected_dex(snapshot)
    return {d for d, _, _, released in snapshot['rows'] if released and d in protected}


def search_query(dexes):
    ranges = []
    for dex in sorted(set(dexes)):
        if ranges and dex == ranges[-1][1] + 1:
            ranges[-1][1] = dex
        else:
            ranges.append([dex, dex])
    return ','.join(str(a) if a == b else f'{a}-{b}' for a, b in ranges) + '&!#curr' if ranges else ''


def payload(snapshot, previous=None, status='saved'):
    dexes = selected_dex(snapshot)
    unknown = sorted(d for d, a, b, _ in snapshot['rows'] if d in dexes and a is None and b is None)
    query = search_query(dexes)
    if len(query) > 2000:
        raise ValueError('一括検索式が文字数制限を超えました')
    candidates = candidate_dex(snapshot)
    candidate_query = search_query(candidates)
    if len(candidate_query) > 2000:
        raise ValueError('厳選候補の一括検索式が文字数制限を超えました')
    old = selected_dex(previous) if previous else dexes
    return {'format': 'pokemoniv-search-queue-v1', 'mode': 'latest_overall', 'threshold': 70,
            'source_date': snapshot['source_date'], 'source_commit': snapshot['source_commit'],
            'ranking_status': status, 'excluded_favorites': False, 'excluded_xxl': False,
            'selected_count': len(dexes), 'unranked_review_count': len(unknown), 'unranked_dex': unknown,
            'added_dex': sorted(dexes - old), 'removed_dex': sorted(old - dexes),
            'candidate_query': candidate_query, 'candidate_count': len(candidates),
            'single_query_complete': True, 'original_query_count': int(bool(query)),
            'optimized_query_count': int(bool(query)), 'main_query_species_count': len(dexes),
            'items': [{'search': query, 'confidence': 'unranked_review' if unknown else 'ranked'}] if query else [],
            'notice': '検索候補のみ。未掲載は未評価です。CP・お気に入り制限なし、curr除外。博士送りは行いません。'}


def get_json(url):
    req = Request(url, headers={'User-Agent': 'pokemoniv-cleanup-rankings', 'Accept': 'application/json'})
    with urlopen(req, timeout=8) as response:
        body = response.read(5_000_001)
    if len(body) > 5_000_000:
        raise ValueError('Oversized ranking response')
    return json.loads(body)


def fetch_snapshot(previous, fetch=get_json):
    head = fetch(API + 'per_page=1')[0]
    commit = head['sha']
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('Invalid upstream commit')
    if commit == previous['source_commit']:
        return previous
    dates = [fetch(API + urlencode({'per_page': 1, 'sha': commit, 'path': p}))[0]['commit']['committer']['date'] for p in (NORMAL, MEGA)]
    source_date = max(datetime.fromisoformat(x.replace('Z', '+00:00')) for x in dates).astimezone(JST).date().isoformat()
    data = [fetch(RAW + commit + '/' + p) for p in (NORMAL, MEGA, GM)]
    nodes = json.loads(EVOLUTIONS.read_text(encoding='utf-8'))['nodes']
    candidate = build_snapshot(*data, nodes, commit, source_date)
    if any(new < old * .9 for new, old in zip(candidate['counts'], previous['counts'])) or len(candidate['rows']) < len(previous['rows']) * .9:
        raise ValueError('Suspiciously incomplete ranking snapshot')
    payload(candidate)  # validate search before replacing a usable snapshot
    return candidate


class RankingCache:
    def __init__(self, seed, loader=fetch_snapshot, clock=time.monotonic, storage=None):
        self.storage = storage
        self.current, self.previous = load_cache(storage, seed)
        self.dirty = False
        self.loader, self.clock = loader, clock
        self.lock = threading.Lock()
        self.last_attempt = None
        self.running = False
        self.status = 'saved'

    def _refresh(self):
        try:
            candidate = self.loader(self.current)
            # Validate the entire response before publishing, including both queries.
            payload(candidate)
            previous = self.current if candidate != self.current else self.previous
            status = 'checked'
            dirty = self.dirty or candidate != self.current
            if self.storage is not None and dirty:
                try:
                    save_cache(self.storage, candidate, previous)
                    dirty = False
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    logging.warning('Cleanup ranking cache save failed: %s', type(exc).__name__)
                    status = 'checked_memory'
            with self.lock:
                self.previous, self.current = previous, candidate
                self.dirty, self.status = dirty, status
        except Exception as exc:
            logging.warning('Cleanup ranking refresh failed: %s', type(exc).__name__)
            with self.lock:
                self.status = 'fallback'
        finally:
            with self.lock:
                self.running = False

    def get(self, force=False):
        with self.lock:
            now = self.clock()
            interval = 60 if force else 21600
            start = not self.running and (self.last_attempt is None or now - self.last_attempt >= interval)
            if start:
                self.running, self.last_attempt = True, now
        if start:
            if force:
                self._refresh()
            else:
                threading.Thread(target=self._refresh, daemon=True).start()
        with self.lock:
            return payload(self.current, self.previous, 'refreshing' if self.running else self.status)


_cache = None
_init_lock = threading.Lock()


def latest_cleanup_payload(force=False):
    global _cache
    with _init_lock:
        if _cache is None:
            seed = json.loads(SEED.read_text(encoding='utf-8'))
            _cache = RankingCache(seed, storage=cache_path())
    return _cache.get(force=force)
