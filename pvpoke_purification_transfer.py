"""Read-only BOX purification handoff over the existing app trust boundary."""
from collections import OrderedDict
from dataclasses import dataclass
import base64
import binascii
import csv
import hashlib
import io
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import threading
import time

from pvpoke_battle_service import _unique_object, _reject_constant
from pvpoke_data_snapshot import FILES
from pvpoke_mega import is_mega_form, load_cpms
from pvpoke_purification_preview import ObservedShadow
from pvpoke_purification_selection import (
    MODE, PROFILE, MAX_ROWS, MAX_OPPONENTS, ObservedRow, compare_observed_shadow, _catalog, _target_moves,
)


SCHEMA = "pokemoniv-box-purification-preview-v1"
APP_PATH, API_PATH = "/app-api/purification-preview", "/api/purification-preview"
MAX_BYTES = 8192
MAX_ENCODED = (MAX_BYTES * 4 + 2) // 3
MAX_REQUEST_BYTES = 12288
TTL_MS, FUTURE_MS = 600_000, 60_000
SID = re.compile(r"[a-z0-9_]{1,64}")
MOVE = re.compile(r"[A-Z0-9_]{1,70}")


@dataclass(frozen=True, slots=True)
class Request:
    nonce: str
    expires_ms: int
    rows: tuple[ObservedRow, ...]
    target: str
    moves: tuple[str, str, str]


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def decode(payload, *, now_ms=None):
    if type(payload) is not dict or set(payload) != {"payload", "sha256", "target", "moves"}:
        raise ValueError("試算リクエストの形式が不正です")
    encoded, digest = payload["payload"], payload["sha256"]
    if (type(encoded) is not str or not 1 <= len(encoded) <= MAX_ENCODED
            or re.fullmatch(r"[A-Za-z0-9_-]+", encoded) is None
            or not isinstance(digest, str) or re.fullmatch(r"[a-f0-9]{64}", digest) is None):
        raise ValueError("読み取りデータの形式または件数が不正です")
    try:
        raw = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
        if (len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != digest
                or base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != encoded):
            raise ValueError
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (UnicodeError, ValueError, binascii.Error, RecursionError):
        raise ValueError("読み取りデータの内容が一致しません") from None
    if (type(data) is not dict or set(data) != {"schema", "nonce", "issued_ms", "profile", "rows"}
            or data["schema"] != SCHEMA or data["profile"] != PROFILE
            or type(data["nonce"]) is not str or re.fullmatch(r"[a-f0-9]{32}", data["nonce"]) is None
            or type(data["issued_ms"]) is not int or type(data["rows"]) is not list
            or not 1 <= len(data["rows"]) <= MAX_ROWS):
        raise ValueError("試算モード、送信時刻または件数が不正です")
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    if not now_ms - TTL_MS <= data["issued_ms"] <= now_ms + FUTURE_MS:
        raise ValueError("有効期限を過ぎました。読み取りアプリから試算データを送り直してください")
    rows = []
    verified_targets = set()
    for i, row in enumerate(data["rows"]):
        if (type(row) is not dict or set(row) != {"row_id","source_species","actual_cp","actual_ivs",
                                                  "actual_status","source_kind","verified_evolution_targets"}
                or type(row["row_id"]) is not int or row["row_id"] != i
                or not _matches(SID,row["source_species"]) or row["source_species"].endswith("_shadow")
                or row["actual_status"] != "shadow" or row["source_kind"] != "box_shadow_badge"
                or type(row["actual_cp"]) is not int or not 10 <= row["actual_cp"] <= 10000
                or type(row["actual_ivs"]) is not list or len(row["actual_ivs"]) != 3
                or any(type(v) is not int or not 0 <= v <= 15 for v in row["actual_ivs"])
                or type(row["verified_evolution_targets"]) is not list
                or len(row["verified_evolution_targets"]) > 8
                or any(not _matches(SID,v) or v.endswith("_shadow") for v in row["verified_evolution_targets"])
                or len(set(row["verified_evolution_targets"])) != len(row["verified_evolution_targets"])):
            raise ValueError("元のBOX行または進化先を確認できません")
        source, iv, cp = row["source_species"], tuple(row["actual_ivs"]), row["actual_cp"]
        evolves = frozenset(row["verified_evolution_targets"])
        # Provenance evidence is an input to a hypothetical calculation, not
        # a server-authenticated attestation or any permission to mutate data.
        rows.append(ObservedRow(i, ObservedShadow(source, "SHADOW", "box_shadow_badge", cp, iv, True),
                                verified_evolutions=evolves))
        verified_targets.update(evolves | {source})
    target, moves = payload["target"], payload["moves"]
    if (not _matches(SID,target) or target not in verified_targets or type(moves) is not list or len(moves) != 3
            or any(not _matches(MOVE,m) for m in moves) or moves[1] == moves[2]):
        raise ValueError("試算する進化先・技を確認してください")
    return Request(data["nonce"], data["issued_ms"] + TTL_MS, tuple(rows), target, tuple(moves))


class ConsumeOnce:
    """Bounded in-memory defense against duplicate work; not a credential."""
    def __init__(self, limit=128):
        self._items = OrderedDict()
        self._lock = threading.Lock()
        self._limit = limit

    def take(self, request, *, now_ms=None):
        now_ms = int(time.time() * 1000) if now_ms is None else now_ms
        with self._lock:
            for nonce, expiry in list(self._items.items()):
                if expiry < now_ms:
                    self._items.pop(nonce)
            if request.nonce in self._items or request.expires_ms < now_ms or len(self._items) >= self._limit:
                return False
            self._items[request.nonce] = request.expires_ms
            return True


def _reference_opponents(meta_path, *, species, cpms, engine):
    from pvpoke_iv_modes import select_opponent_ivs

    with meta_path.open("rb") as source:
        raw = source.read(512 * 1024 + 1)
    if len(raw) > 512 * 1024:
        raise ValueError("対照メタ一覧が大きすぎます")
    rows = [row for row in csv.reader(io.StringIO(raw.decode("utf-8-sig"))) if row]
    if not rows or len(rows) > 5000:
        raise ValueError("対照メタ一覧を確認できません")
    admitted = []
    for fields in rows:
        if len(admitted) == MAX_OPPONENTS:
            break
        if len(fields) != 4:
            continue
        sid = engine.canonical_export_species(fields[0])
        form = species.get(sid)
        moves = tuple(fields[1:])
        if not form or is_mega_form(sid) or not _target_moves(form,moves,purification=False):
            continue
        atk, defense, hp, _ = select_opponent_ivs(form, cpms, "default", moves=moves, cp_cap=1500, level_cap=50)
        row = dict(zip(engine.HEADER,[sid,*moves,atk,defense,hp], strict=True))
        prepared = engine.optimize([row], species, cpms, "試算の対照", cp_cap=1500)
        if prepared:
            admitted.append(prepared[0])
    if not admitted:
        raise ValueError("試算に使える通常GLの対照がありません")
    return admitted, len(rows)


def run(request, *, meta_path, engine):
    # Re-use only already-approved assets. No snapshot installation, network,
    # database, user filesystem path, or durable selection queue.
    gamemaster = engine.DATA / "gamemaster.json"
    expected = FILES["gamemaster.json"][1]
    js = engine.DATA / "Pokemon.js"
    if not js.is_file() or hashlib.sha256(js.read_bytes()).hexdigest() != FILES["Pokemon.js"][1]:
        raise ValueError("厳選の既存データが未確認です")
    species = _catalog(gamemaster, expected)
    cpms = load_cpms(str(js))
    opponents, total = _reference_opponents(meta_path,species=species,cpms=cpms,engine=engine)
    with TemporaryDirectory(prefix="purification-preview-") as folder:
        result = compare_observed_shadow(request.rows, mode=MODE, profile=PROFILE,
                                         league_cap=1500, target_id=request.target, moves=request.moves,
                                         opponents=opponents, gamemaster=gamemaster,
                                         gamemaster_sha256=expected, cpms=cpms,
                                         engine_source=Path(__file__).parent / "vendor/pvpoke", tmp=Path(folder))
    result.update(reference_opponent_count=len(opponents), configured_opponent_count=total)
    return result
