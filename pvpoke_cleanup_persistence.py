"""Persistence for public cleanup ranking snapshots only."""
import json
import math
import os
import re
import tempfile
from datetime import date
from pathlib import Path

MAX_BYTES = 500_000


def cache_path():
    root = os.environ.get('PVP_ARCHIVE_DIR') or os.environ.get('RAILWAY_VOLUME_MOUNT_PATH')
    return (Path(root) if root else Path.home() / 'pvpoke_automation_web') / 'cleanup-ranking-cache-v1.json'


def validate_snapshot(snapshot):
    if not isinstance(snapshot, dict) or not re.fullmatch(r'[0-9a-f]{40}', snapshot['source_commit']):
        raise ValueError('Invalid source commit')
    date.fromisoformat(snapshot['source_date'])
    counts, rows, edges = snapshot['counts'], snapshot['rows'], snapshot['edges']
    if len(counts) != 2 or any(type(n) is not int or n <= 0 for n in counts) or not rows:
        raise ValueError('Invalid ranking counts')
    seen = set()
    for d, a, b, released in rows:
        if type(d) is not int or not 1 <= d <= 9999 or d in seen or type(released) is not bool:
            raise ValueError('Invalid species row')
        if any(s is not None and (type(s) not in (int, float) or not math.isfinite(s) or not 0 <= s <= 100) for s in (a, b)):
            raise ValueError('Invalid score')
        seen.add(d)
    parents = set()
    for d, children in edges:
        if type(d) is not int or not 1 <= d <= 9999 or d in parents or not isinstance(children, list):
            raise ValueError('Invalid evolution row')
        if any(type(c) is not int or not 1 <= c <= 9999 or c == d for c in children):
            raise ValueError('Invalid evolution edge')
        parents.add(d)
    return snapshot


def load_cache(path, seed):
    """Never prefer corrupt, older or obviously incomplete data to the seed."""
    if path is None:
        return seed, None
    try:
        with path.open('rb') as f:
            raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('Oversized cache')
        data = json.loads(raw)
        if data['schema'] != 1:
            raise ValueError('Unknown cache schema')
        current = validate_snapshot(data['current'])
        if (current['source_date'] < seed['source_date'] or
                any(a < b * .9 for a, b in zip(current['counts'], seed['counts'])) or
                len(current['rows']) < len(seed['rows']) * .9):
            return seed, None
        previous = data.get('previous')
        if previous is not None:
            validate_snapshot(previous)
        return current, previous
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return seed, None


def save_cache(path, current, previous):
    validate_snapshot(current)
    if previous is not None:
        validate_snapshot(previous)
    raw = json.dumps({'schema': 1, 'current': current, 'previous': previous}, separators=(',', ':'), allow_nan=False).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError('Oversized cache')
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.cleanup-ranking-', delete=False) as f:
            temp = Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
