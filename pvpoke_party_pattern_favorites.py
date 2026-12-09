"""Owner-scoped saved opponent orders. No HTTP handler or existing-party writes."""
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
    """Independent store. A future route must supply its authenticated owner/job."""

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
