"""Optional, non-destructive PvP ranking quotas for box recommendations."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from functools import lru_cache

from pvpoke_mega import is_mega_form

DEFAULT_BANDS = ((95, 4), (90, 3), (80, 2), (70, 1), (0, 0))
SNAPSHOT = Path(__file__).resolve().parent / "data" / "pvpoke_gl_overall_79782032.json"


@lru_cache(maxsize=2)
def _read_snapshot(path, _stamp):
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {}


def load_snapshot():
    try:
        st = SNAPSHOT.stat()
        return _read_snapshot(SNAPSHOT, (st.st_mtime_ns, st.st_size, st.st_ino))
    except (OSError, ValueError):
        return {}


def _score(value):
    return (type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 100)


def _count(value):
    return type(value) is int and 0 <= value <= 20


def validate_quota(value):
    if not isinstance(value, dict) or set(value) - {"bands", "overrides"}:
        raise ValueError("厳選件数の設定が不正です")
    bands = value.get("bands", DEFAULT_BANDS)
    overrides = value.get("overrides", {})
    if (not isinstance(bands, (list, tuple)) or not 1 <= len(bands) <= 12
            or any(not isinstance(b, (list, tuple)) or len(b) != 2 or not _score(b[0])
                   or not _count(b[1]) for b in bands)
            or bands[-1][0] != 0
            or any(a[0] <= b[0] or a[1] < b[1] for a, b in zip(bands, bands[1:]))):
        raise ValueError("境界は100〜0の降順、件数は0〜20で、最下段は0点からにしてください")
    if (not isinstance(overrides, dict) or len(overrides) > 500
            or any(not isinstance(s, str) or not re.fullmatch(r"[a-z0-9_]{1,80}", s)
                   or not _count(n) for s, n in overrides.items())):
        raise ValueError("ポケモン別の厳選件数が不正です")
    return {"bands": [list(b) for b in bands], "overrides": dict(overrides)}


def quota_for_target(species, settings, rules, *, snapshot=None):
    """Use the exact evaluated form, without substituting unrelated leagues.

    Reader import already creates separate jobs for reachable and CP-eligible
    targets. A shadow is never looked up using its normal counterpart.
    """
    if snapshot is None:
        snapshot = load_snapshot()
    if not isinstance(snapshot, dict):
        snapshot = {}
    rules = rules or {}
    cup = rules.get("cup_id")
    league = None
    if rules.get("cp_cap") == 1500:
        if cup == "great_mega":
            league = "mega_gl"
        elif cup in (None, "all", "great", "open_great") and not is_mega_form(species):
            league = "normal_gl"
    entries = snapshot.get(league)
    score = entries.get(species) if isinstance(entries, dict) else None
    if not _score(score):
        score = None
    if species in settings["overrides"]:
        limit, source = settings["overrides"][species], "override"
    elif score is None:
        limit, source = 4, "unavailable"
    else:
        limit = next(n for floor, n in settings["bands"] if score >= floor)
        source = "ranking"
    return {"limit": limit, "score": score, "source": source, "league": league,
            "snapshot": snapshot.get("source_commit")}
