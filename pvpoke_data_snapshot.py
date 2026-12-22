"""Approved upstream data, separate from the locally modified battle engine."""
import hashlib
import tempfile
from pathlib import Path

SOURCE_REPO = 'pvpoke/pvpoke'
COMMIT = '551be0ea72262a7902443c76a31bfe6677c71525'
SOURCE_UPDATED_AT = '2026-12-08T18:37:35Z'
FILES = {
    'gamemaster.json': ('data/gamemaster.json', '51e2fdfa03995046f45c33211d418d24e37f9f971514cf01ce229c5592b1a776'),
    'Pokemon.js': ('js/pokemon/Pokemon.js', 'a3646035edfe30e8136e8121ed3981aec2bcf094dca582354234b79eca34321e'),
}
SEED = Path(__file__).with_name('data') / 'pvpoke_runtime'


def snapshot_metadata():
    """Return read-only provenance metadata for the approved PvPoke snapshot."""
    return {
        'source_repo': SOURCE_REPO,
        'source_commit': COMMIT,
        'source_updated_at': SOURCE_UPDATED_AT,
        'source_url': f'https://github.com/{SOURCE_REPO}/commit/{COMMIT}',
        'files': {name: {'path': source, 'sha256': expected} for name, (source, expected) in FILES.items()},
    }


def install_snapshot(target, fetch, refresh=False, seed=None, *, commit=COMMIT, files=None):
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    seed = Path(seed) if seed is not None else SEED
    for name, (source, expected) in (FILES if files is None else files).items():
        path = target / name
        if not refresh and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
            continue
        bundled = seed / name
        data = bundled.read_bytes() if bundled.is_file() else None
        if data is None or hashlib.sha256(data).hexdigest() != expected:
            data = fetch(f'https://raw.githubusercontent.com/pvpoke/pvpoke/{commit}/src/{source}')
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f'Approved PvPoke snapshot hash mismatch: {name}')
        # Concurrent readers never see partial data or share a temporary filename.
        with tempfile.NamedTemporaryFile(dir=target, prefix=name + '.', suffix='.tmp', delete=False) as tmp:
            temp = Path(tmp.name)
            try:
                tmp.write(data)
                tmp.flush()
            except Exception:
                temp.unlink(missing_ok=True)
                raise
        try:
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
