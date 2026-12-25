"""Owner-scoped saved practice scenes. Legacy match records are read-only."""
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
from time import time

from pvpoke_archive import archive_dir
from pvpoke_calculation_version import content_hash
import pvpoke_team_battle as battle
from pvpoke_tactical_checkpoint_capture import MAX_CHECKPOINT_BYTES, capture_checkpoint
from pvpoke_tactical_fixed_lessons import enabled as history_enabled
from pvpoke_tactical_replay_eligibility import (
    RECORD_ID, ReplayEligibility, inspect_past_replay, restore_verified_checkpoint,
)

OPERATION = "history"
OWNER_HEADER = "X-PvPoke-Record-Owner"
OWNER = re.compile(r"instance|oauth:[a-f0-9]{64}")
MODE = "saved_tactical_replay"
_OUTCOMES = {"self_ko_win": "wins", "opponent_ko_win": "losses", "simultaneous_ko": "draws"}
_LIST_LIMIT = 40
_MAX_DB_BYTES = 16 * 1024 * 1024
_DISK_RESERVE = 12 * 1024 * 1024
_APP_ID = 0x50565448  # PVTH
_ROOT = Path(__file__).resolve().parent
_ENGINE_FILES = (
    "pvpoke_rl_step_client.py", "pvpoke_rl_step_worker.js", "pvpoke_rl_team_env.py",
    "pvpoke_rl_team_native.js", "pvpoke_rl_stateful_native.js", "pvpoke_node_matrix.js",
    "pvpoke_team_practice_review.js", "pvpoke_battle_policy.js", "pvpoke_minior_strategy.js",
)


def owner_for(issuer=None, subject=None):
    # Same stable principal as the existing MatchRecordStore gateway.
    if issuer is None:
        return "instance"
    return "oauth:" + hashlib.sha256(json.dumps([issuer, subject]).encode()).hexdigest()


@lru_cache(maxsize=1)
def engine_revision():
    """Fingerprint the loaded battle implementation without any new setting."""
    source = _ROOT / "vendor/pvpoke/src/js"
    if not (source / "battle/Battle.js").is_file():
        raise OSError("Native battle code is unavailable")
    files = [*(_ROOT / name for name in _ENGINE_FILES), *sorted(source.rglob("*.js"))]
    body = [(path.relative_to(_ROOT).as_posix(), content_hash(path)) for path in files]
    return hashlib.sha256(json.dumps(body, separators=(",", ":")).encode()).hexdigest()[:40]


def quick_history_enabled():
    """Opt in only to saved Quick positions, not to any tactical exercise."""
    return os.environ.get("PVP_QUICK_POSITION_HISTORY_ENABLED") == "1"


def native_history_enabled():
    return history_enabled() or quick_history_enabled()


class HistoryStore:
    def __init__(self, root):
        self.path = root / "tactical_native_history.sqlite3"
        self.legacy = root / "match_records.sqlite3"

    @staticmethod
    def _read(path):
        return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)

    def _check_native_permissions(self):
        if os.name != "nt" and stat.S_IMODE(self.path.stat().st_mode) & 0o077:
            raise OSError("Replay archive permissions are not private")

    @staticmethod
    def _table(db, name):
        return db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (name,)).fetchone()

    @staticmethod
    def _identity(db):
        return (db.execute("PRAGMA application_id").fetchone()[0],
                db.execute("PRAGMA user_version").fetchone()[0])

    def _native_ready(self, db):
        identity = self._identity(db)
        if identity == (_APP_ID, 1):
            return True
        if identity == (0, 0) and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
            return False
        raise ValueError("Unrecognized replay archive")

    def list_native(self, owner):
        items = []
        if self.path.is_file():
            self._check_native_permissions()
            with closing(self._read(self.path)) as db:
                if self._native_ready(db):
                    items = self._list_native(db, owner)
        return items

    def list(self, owner):
        items = self.list_native(owner)
        if self.legacy.is_file():
            with closing(self._read(self.legacy)) as db:
                if self._table(db, "match_records_v1"):
                    items.extend({"kind": "legacy", "battle_id": ident} for (ident,) in db.execute(
                        "SELECT battle_id FROM match_records_v1 WHERE owner=? ORDER BY battle_id LIMIT ?",
                        (owner, _LIST_LIMIT)) if isinstance(ident, str) and RECORD_ID.fullmatch(ident))
        return items

    def _list_native(self, db, owner):
        favorites = self._table(db, "native_favorites")
        results = self._table(db, "native_results")
        if favorites:
            # Keep the original recent window even when every older slot is starred.
            query = """WITH recent AS (
                         SELECT battle_id, saved_at FROM native_checkpoints
                         WHERE owner=?1 ORDER BY saved_at DESC, battle_id LIMIT ?2
                       ), starred AS (
                         SELECT c.battle_id, c.saved_at FROM native_checkpoints c
                         JOIN native_favorites f USING (owner, battle_id)
                         WHERE c.owner=?1 ORDER BY c.saved_at DESC, c.battle_id LIMIT ?2
                       )
                       SELECT r.battle_id, r.saved_at, f.battle_id IS NOT NULL
                       FROM (SELECT * FROM recent UNION SELECT * FROM starred) r
                       LEFT JOIN native_favorites f ON f.owner=?1 AND f.battle_id=r.battle_id
                       ORDER BY 3 DESC, r.saved_at DESC, r.battle_id"""
        else:
            query = """SELECT battle_id, saved_at, 0 FROM native_checkpoints WHERE owner=?
                       ORDER BY saved_at DESC, battle_id LIMIT ?"""
        items = []
        for ident, saved, favorite in db.execute(query, (owner, _LIST_LIMIT)):
            counts = dict.fromkeys(_OUTCOMES.values(), 0)
            if results:
                for outcome, count in db.execute(
                        """SELECT outcome, count(*) FROM native_results WHERE owner=? AND battle_id=?
                           GROUP BY outcome""", (owner, ident)):
                    counts[_OUTCOMES[outcome]] = count
            items.append({"kind": "native", "battle_id": ident, "saved_at": saved,
                          "favorite": bool(favorite), "results": counts})
        return items

    @contextmanager
    def _writer(self, *, create=False):
        if shutil.disk_usage(self.path.parent.parent).free < _DISK_RESERVE:
            raise OSError("Insufficient archive space")
        if create:
            self.path.parent.mkdir(exist_ok=True)
            try:
                descriptor = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(descriptor)
        self._check_native_permissions()
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=1)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            pages = _MAX_DB_BYTES // db.execute("PRAGMA page_size").fetchone()[0]
            db.execute(f"PRAGMA max_page_count={pages}")
            if db.execute("PRAGMA page_count").fetchone()[0] > pages:
                raise OSError("Replay archive quota exceeded")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def save_native(self, owner, archive):
        if type(archive) is not bytes or len(archive) > MAX_CHECKPOINT_BYTES:
            raise ValueError("Invalid checkpoint archive size")
        checkpoint = json.loads(archive)
        ident = checkpoint["battle_id"]
        if not RECORD_ID.fullmatch(ident):
            raise ValueError("Invalid native record ID")
        with self._writer(create=True) as db:
            if not self._native_ready(db):
                db.execute("""CREATE TABLE native_checkpoints (
                    owner TEXT NOT NULL, battle_id TEXT NOT NULL, saved_at INTEGER NOT NULL,
                    checkpoint BLOB NOT NULL, checksum TEXT NOT NULL,
                    PRIMARY KEY (owner, battle_id)
                ) WITHOUT ROWID""")
                db.execute("CREATE INDEX native_recent ON native_checkpoints(owner, saved_at DESC, battle_id)")
                db.execute(f"PRAGMA application_id={_APP_ID}")
                db.execute("PRAGMA user_version=1")
            checksum = hashlib.sha256(archive).hexdigest()
            db.execute("""INSERT INTO native_checkpoints VALUES (?, ?, ?, ?, ?)
                          ON CONFLICT(owner, battle_id) DO NOTHING""",
                       (owner, ident, int(time()), archive, checksum))
            row = db.execute("SELECT checksum FROM native_checkpoints WHERE owner=? AND battle_id=?", (owner, ident)).fetchone()
            if row[0] != checksum:
                raise battle.BattleRequestError(409, "This saved position already exists")
        return {"kind": "native", "battle_id": ident}

    def set_favorite(self, owner, ident, favorite):
        if not self.path.is_file():
            raise battle.BattleRequestError(404, "Saved record not found")
        with self._writer() as db:
            if not self._native_ready(db) or not db.execute(
                    "SELECT 1 FROM native_checkpoints WHERE owner=? AND battle_id=?", (owner, ident)).fetchone():
                raise battle.BattleRequestError(404, "Saved record not found")
            if favorite:
                db.execute("""CREATE TABLE IF NOT EXISTS native_favorites (
                    owner TEXT NOT NULL, battle_id TEXT NOT NULL, PRIMARY KEY(owner, battle_id),
                    FOREIGN KEY(owner, battle_id) REFERENCES native_checkpoints(owner, battle_id)
                ) WITHOUT ROWID""")
                db.execute("INSERT OR IGNORE INTO native_favorites VALUES (?, ?)", (owner, ident))
            elif self._table(db, "native_favorites"):
                db.execute("DELETE FROM native_favorites WHERE owner=? AND battle_id=?", (owner, ident))
        return {"favorite": favorite}

    def save_result(self, owner, record_id, session_id, revision, outcome):
        if outcome not in _OUTCOMES:
            raise ValueError("Invalid completed replay outcome")
        with self._writer() as db:
            if not self._native_ready(db):
                raise ValueError("Replay archive is unavailable")
            db.execute("""CREATE TABLE IF NOT EXISTS native_results (
                owner TEXT NOT NULL, battle_id TEXT NOT NULL, session_id TEXT NOT NULL,
                revision INTEGER NOT NULL, outcome TEXT NOT NULL,
                PRIMARY KEY(owner, session_id, revision),
                FOREIGN KEY(owner, battle_id) REFERENCES native_checkpoints(owner, battle_id)
            ) WITHOUT ROWID""")
            db.execute("CREATE INDEX IF NOT EXISTS native_record_outcomes ON native_results(owner, battle_id, outcome)")
            db.execute("""INSERT INTO native_results VALUES (?, ?, ?, ?, ?)
                          ON CONFLICT(owner, session_id, revision) DO NOTHING""",
                       (owner, record_id, session_id, revision, outcome))
            stored = db.execute("SELECT battle_id, outcome FROM native_results WHERE owner=? AND session_id=? AND revision=?",
                                (owner, session_id, revision)).fetchone()
            if stored != (record_id, outcome):
                raise battle.BattleRequestError(409, "Conflicting saved practice result")

    def get(self, owner, kind, battle_id):
        if kind == "legacy":
            if self.legacy.is_file():
                with closing(self._read(self.legacy)) as db:
                    if self._table(db, "match_records_v1") and db.execute(
                            "SELECT 1 FROM match_records_v1 WHERE owner=? AND battle_id=?",
                            (owner, battle_id)).fetchone():
                        return "legacy", None
            return "missing", None
        if self.path.is_file():
            self._check_native_permissions()
            with closing(self._read(self.path)) as db:
                if not self._native_ready(db):
                    return "missing", None
                row = db.execute("""SELECT substr(checkpoint,1,?), checksum FROM native_checkpoints
                                    WHERE owner=? AND battle_id=?""",
                                 (MAX_CHECKPOINT_BYTES + 1, owner, battle_id)).fetchone()
            if row is not None:
                archive, digest = row
                if (type(archive) is not bytes or len(archive) > MAX_CHECKPOINT_BYTES
                        or hashlib.sha256(archive).hexdigest() != digest):
                    return "invalid", None
                try:
                    return "native", json.loads(archive)
                except (ValueError, RecursionError):
                    return "invalid", None
        return "missing", None


class ReplayRejected(ValueError):
    def __init__(self, status):
        self.status = status


@dataclass(slots=True)
class SavedReplay:
    gamemaster: bytes = field(repr=False)
    checkpoint: dict = field(repr=False)
    store: HistoryStore = field(repr=False)
    owner: str = field(repr=False)
    mode = MODE
    source = "verified_saved_simulation"

    def save_completion(self, battle_id, revision, outcome):
        try:
            self.store.save_result(self.owner, self.checkpoint["battle_id"], battle_id, revision, outcome)
        except battle.BattleRequestError as error:
            return "conflict" if error.status == 409 else "unavailable"
        except (OSError, ValueError, sqlite3.Error):
            return "unavailable"
        return "saved"

    def restore(self, environment):
        seed = self.checkpoint["history"]["seed"]
        status, view = restore_verified_checkpoint(
            environment, self.checkpoint, lambda: environment.reset(seed=seed))
        if status.status != "verified_native_exact":
            raise ReplayRejected(status)
        return view


def _replay(sessions, scope, store, owner, kind, ident, gamemaster):
    saved_kind, checkpoint = store.get(owner, kind, ident)
    if saved_kind == "missing":
        raise battle.BattleRequestError(404, "Saved record not found")
    if saved_kind == "legacy":
        return ReplayEligibility("not_native_source").summary()
    if saved_kind == "invalid" or checkpoint is None:
        return ReplayEligibility("invalid_checkpoint").summary()
    status = inspect_past_replay({"battle_id": ident, "source": "simulation"}, trusted_checkpoint=checkpoint,
                                 engine_revision=engine_revision())
    if status.status != "ready":
        return status.summary()
    history = checkpoint["history"]
    # Practice accepts only its standard 500-decision QuickPracticeEnvironment.
    handoff = history["handoff"]
    if (history["horizon"] != 500 or handoff.get("schema") != "rl-private-3v3-handoff-v1"
            or handoff.get("ruleset_id") != battle.RULESET
            or set(handoff) != {"schema", "ruleset_id", "own_team", "opponent_team"}):
        return ReplayEligibility("unsupported_checkpoint").summary()
    try:
        own, opponent = ([battle.prepared(row) for row in handoff[side]] for side in ("own_team", "opponent_team"))
        if len(own) != 3 or len(opponent) != 3:
            raise ValueError("Invalid stored roster size")
    except (KeyError, TypeError, ValueError):
        return ReplayEligibility("invalid_checkpoint").summary()
    try:
        with gamemaster.open("rb") as source:
            content = source.read(5 * 1024 * 1024 + 1)
    except OSError:
        return ReplayEligibility("verification_unavailable").summary()
    if len(content) > battle.MAX_QUICK_GAMEMASTER_BYTES:
        return ReplayEligibility("version_mismatch").summary()
    expected = history["game_data_sha256"]
    if hashlib.sha256(content).hexdigest() != expected:
        # Normal Quick pins the server's compact JSON; seeded lessons may pin
        # the raw file. Try that exact existing serializer, never a semantic or
        # unchecked substitution for the saved digest.
        try:
            content = battle.quick_gamemaster_bytes(json.loads(content))
        except (ValueError, RecursionError, battle.BattleRequestError):
            return ReplayEligibility("version_mismatch").summary()
        if hashlib.sha256(content).hexdigest() != expected:
            return ReplayEligibility("version_mismatch").summary()

    try:
        state = sessions.start(scope, None, own, opponent, None, quick=True, fixed_replay=SavedReplay(content, checkpoint, store, owner))
    except ReplayRejected as error:
        return error.status.summary()
    return {**ReplayEligibility("verified_native_exact").summary(), "session": state}


def request(sessions, scope, owner, payload, gamemaster):
    quick_allowed = quick_history_enabled() and owner == owner_for()
    if not history_enabled() and not quick_allowed:
        raise battle.BattleRequestError(404, "Tactical history is unavailable")
    if not (os.environ.get("PVP_ARCHIVE_DIR") or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")):
        raise battle.BattleRequestError(503, "対戦履歴の保存先を利用できません")
    store = HistoryStore(archive_dir(Path(".")))
    action = payload.get("action")
    if action == "list" and payload.keys() == {"action"}:
        return {"items": store.list(owner) if history_enabled() else store.list_native(owner)}
    if action == "favorite" and payload.keys() == {"action", "battle_id", "favorite"}:
        ident, favorite = payload["battle_id"], payload["favorite"]
        if isinstance(ident, str) and RECORD_ID.fullmatch(ident) and type(favorite) is bool:
            return store.set_favorite(owner, ident, favorite)
    if action == "save" and payload.keys() == {"action", "battle_id", "revision"}:
        revision = payload["revision"]
        if type(revision) is not int or revision < 0:
            raise battle.BattleRequestError(400, "対戦状態の番号を確認してください")
        saved = capture_checkpoint(sessions, scope, payload["battle_id"], engine_revision=engine_revision(),
                                   expected_revision=revision, allow_quick=quick_allowed,
                                   allow_generated=history_enabled())
        return {"saved": saved.save_to(store, owner, scope)}
    if action == "inspect" and payload.keys() == {"action", "battle_id"}:
        ident = payload["battle_id"]
        if isinstance(ident, str) and RECORD_ID.fullmatch(ident):
            kind, checkpoint = store.get(owner, "native", ident)
            if kind == "native" and checkpoint is not None:
                return {"items": [{"kind": "native", "battle_id": ident}]}
            return {"items": []}
    if action == "replay" and payload.keys() == {"action", "kind", "battle_id"}:
        kind, ident = payload["kind"], payload["battle_id"]
        if (kind == "native" or kind == "legacy" and history_enabled()) and isinstance(ident, str) and RECORD_ID.fullmatch(ident):
            return _replay(sessions, scope, store, owner, kind, ident, gamemaster)
    raise battle.BattleRequestError(400, "対戦履歴の入力を確認してください")
