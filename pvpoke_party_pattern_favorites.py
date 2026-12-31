"""Owner-scoped saved opponent orders. Reuses #215 snapshots, never writes saved parties."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import json
import re
import sqlite3


MAX_FAVORITES = 64


def _text(value, maximum):
    if (not isinstance(value, str) or not value or len(value) > maximum
            or not value.isprintable() or value.strip() != value):
        raise ValueError("Invalid favorite identity")
    return value


def _ids(value, count):
    if not isinstance(value, (list, tuple)) or len(value) != count:
        raise ValueError("Invalid roster or opponent order")
    ids = tuple(_text(item, 240) for item in value)
    if len(set(ids)) != count:
        raise ValueError("Duplicate member")
    return ids


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SelectionContext:
    """Build only from the server's normalized selection job and resolved rules."""

    own_roster: tuple
    enemy_roster: tuple
    cup_id: str
    cp_cap: int
    max_level: int
    max_megas_in_six: int
    max_megas_in_three: int
    calculation_version: str
    evaluation_version: str
    selection: dict | None = None

    def __post_init__(self):
        for field in ("own_roster", "enemy_roster"):
            object.__setattr__(self, field, _ids(getattr(self, field), 6))
        _text(self.cup_id, 100)
        _text(self.evaluation_version, 100)
        if not isinstance(self.calculation_version, str) or not re.fullmatch(
            r"[a-f0-9]{64}", self.calculation_version
        ):
            raise ValueError("An exact calculation version is required")
        for field, maximum in (("cp_cap", 100_000), ("max_level", 100),
                               ("max_megas_in_six", 6), ("max_megas_in_three", 3)):
            value = getattr(self, field)
            minimum = 1 if field in ("cp_cap", "max_level") else 0
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError("Invalid selection rules")
        if self.max_megas_in_three > self.max_megas_in_six:
            raise ValueError("Invalid Mega limits")

    def payload(self):
        return {
            **({"selection": self.selection} if self.selection is not None else {}),
            "schema": 1, "scope": "opponent_show_six_ordered_three",
            "own_roster": self.own_roster, "enemy_roster": self.enemy_roster,
            "rules": {"cup_id": self.cup_id, "cp_cap": self.cp_cap,
                      "max_level": self.max_level,
                      "max_megas_in_six": self.max_megas_in_six,
                      "max_megas_in_three": self.max_megas_in_three},
            "calculation_version": self.calculation_version,
            "evaluation_version": self.evaluation_version,
        }


class PatternFavorites:
    """Independent store. The caller supplies the authenticated owner and verified job."""

    def __init__(self, path):
        self.path = path

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS opponent_pattern_favorites (
                owner TEXT NOT NULL, id TEXT NOT NULL,
                context_id TEXT NOT NULL, snapshot TEXT NOT NULL,
                PRIMARY KEY(owner, id)
            )""")
            yield db

    def save(self, owner, context: SelectionContext, order, *, legal_orders):
        owner = _text(owner, 128)
        order = _ids(order, 3)
        if not set(order) <= set(context.enemy_roster):
            raise ValueError("Order is outside this roster")
        # Only the exact order returned by the resolved selection job is eligible.
        if not any(tuple(item) == order for item in legal_orders):
            raise ValueError("Order was not offered by this selection")
        payload = context.payload()
        context_id = _hash(payload)
        snapshot = {"context": payload, "ordered_three": order}
        favorite_id = _hash(snapshot)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            found = db.execute("SELECT 1 FROM opponent_pattern_favorites WHERE owner=? AND id=?",
                               (owner, favorite_id)).fetchone()
            if not found:
                count = db.execute("SELECT count(*) FROM opponent_pattern_favorites WHERE owner=?",
                                   (owner,)).fetchone()[0]
                if count >= MAX_FAVORITES:
                    raise ValueError("Favorite limit reached")
                db.execute("INSERT INTO opponent_pattern_favorites VALUES(?,?,?,?)",
                           (owner, favorite_id, context_id, _json(snapshot)))
        return favorite_id

    def list(self, owner, context: SelectionContext):
        owner = _text(owner, 128)
        current_id = _hash(context.payload())
        result = {"current": [], "stale": []}
        with self._db() as db:
            for favorite_id, context_id, snapshot in db.execute(
                    """SELECT id,context_id,snapshot FROM opponent_pattern_favorites
                       WHERE owner=? ORDER BY id""", (owner,)):
                result["current" if context_id == current_id else "stale"].append(
                    {"id": favorite_id, **json.loads(snapshot)})
        return result

    def remove(self, owner, favorite_id):
        owner = _text(owner, 128)
        if not isinstance(favorite_id, str) or not re.fullmatch(r"[a-f0-9]{64}", favorite_id):
            raise ValueError("Invalid favorite ID")
        with self._db() as db:
            return bool(db.execute("DELETE FROM opponent_pattern_favorites WHERE owner=? AND id=?",
                                   (owner, favorite_id)).rowcount)


def selection_snapshot(args, own, enemy, policy, engine, version):
    # No party name, registry bearer, inventory IDs or client-supplied result.
    keys = ("id", "species", "fast", "charged1", "charged2", "charged3", "atk", "def",
            "hp", "level", "cp", "mega_level", "state")
    return dict(own_roster=[p["id"] for p in own], enemy_roster=[p["id"] for p in enemy],
                cup_id=policy["effective_cup"], cp_cap=engine.CP_CAP, max_level=engine.MAX_LEVEL,
                max_megas_in_six=policy["max_megas_in_six"], max_megas_in_three=policy["max_megas_in_three"],
                calculation_version=version,
                selection={"match": _hash(args["pattern_match"]) if "pattern_match" in args else None,
                           "cards": [{k:p[k] for k in keys if k in p} for p in own + enemy]})


def _changes(saved, current):
    old, now = saved.get("selection", {}), current["selection"]
    changes = []
    if old.get("match") != now["match"]:
        changes.append("試合")
    if old.get("own") != now["own"]:
        changes.append("自分の選出順")
    if old.get("cards") != now["cards"]:
        changes.append("編成・技")
    if saved["rules"] != current["rules"]:
        changes.append("ルール")
    if (old.get("source") != now["source"] or
            any(saved[k] != current[k] for k in ("calculation_version", "evaluation_version"))):
        changes.append("計算版")
    return changes or ["選出条件"]


def request(builder, owner, payload, version):
    from pvpoke_party_core import EVALUATION_VERSION
    from pvpoke_tactical_history import OWNER
    from pvpoke_party_opponent_contrast import tactics_revision
    op = payload.get("op")
    if (not isinstance(owner, str) or not OWNER.fullmatch(owner)
            or op not in ("save", "list", "remove")
            or set(payload) != ({"op", "job_id"} | ({"order"} if op == "save" else {"id"} if op == "remove" else set()))):
        raise ValueError("Invalid favorite request")
    job = builder.run_status(payload["job_id"], run_owner=owner, internal=True)
    result = job.get("result", {})
    preview = result.get("opponent_preview") or result.get("review", {})
    source = preview.get("pattern_source", {})
    snapshot = job.get("_pattern")
    if (job["status"] != "done" or not snapshot or not version
            or snapshot["calculation_version"] != version or snapshot["evaluation_version"] != EVALUATION_VERSION
            or not source.get("tactics") or source["tactics"] != tactics_revision(version)):
        raise ValueError("Expired selection")
    snapshot["selection"].update(own=preview["selected"]["selection"], source=source)
    ctx = SelectionContext(**snapshot)
    allowed = [row["selection"] for row in preview["opponent_patterns"]]
    if len(set(ctx.selection["own"])) != 3 or not set(ctx.selection["own"]) <= set(ctx.own_roster):
        raise ValueError("Invalid own selection")
    store = PatternFavorites(builder.path.with_name("opponent_pattern_favorites.sqlite3"))
    if op == "save":
        store.save(owner, ctx, payload["order"], legal_orders=allowed)
    if op == "remove" and not store.remove(owner, payload["id"]):
        raise ValueError("Unknown favorite")
    answer = {"current": [], "stale": []}
    for group, rows in store.list(owner, ctx).items():
        for row in rows:
            c = row["context"]
            order = row["ordered_three"]
            cards = {p["id"]:p for p in c.get("selection", {}).get("cards", [])}
            if group == "current" and order in allowed:
                answer[group].append({"id":row["id"],"order":order})
            else:
                answer["stale"].append({"id":row["id"], "changes":_changes(c, ctx.payload()),
                    "species":[cards[i]["species"] for i in order if i in cards]})
    return answer
