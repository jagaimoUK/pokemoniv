"""Explicit selected-slot swap, not a new engine or lineup selector."""
from dataclasses import dataclass
import math
import re

from pvpoke_mega import is_mega_form
from pvpoke_team_battle import BattleRequestError, RULESET


MODE = "same-selected-slot-swap-v1"
STANDARD = "native-standard-both-v1"
_FIELDS = {"mode", "quick_three", "ruleset_id", "selected_index", "own", "opponent", "replacement"}
_CARD_KEYS = {"species", "fast", "charged1", "charged2", "atk", "def", "hp", "level_override"}
_SPECIES = re.compile(r"[a-z0-9_]{1,64}")
_MOVE = re.compile(r"[A-Z0-9_]{1,70}")


def is_selected_swap(payload):
    return isinstance(payload, dict) and payload.get("mode") == MODE


@dataclass(frozen=True)
class SelectedSwap:
    matrix: dict
    index: int
    change: str

    def summary(self):
        return {"mode": MODE, "selected_index": self.index, "change": self.change}


def _card(row):
    if type(row) is not dict or set(row) != _CARD_KEYS:
        raise BattleRequestError(422, "この試算には姿・技・個体値・PLの明示が必要です")
    species = row["species"]
    moves = [row[k] for k in ("fast", "charged1", "charged2")]
    level = row["level_override"]
    if (type(species) is not str or not _SPECIES.fullmatch(species) or is_mega_form(species)
            or any(type(m) is not str or not _MOVE.fullmatch(m) for m in moves)
            or moves[1] == moves[2]
            or any(type(row[k]) is not int or not 0 <= row[k] <= 15 for k in ("atk", "def", "hp"))
            or type(level) not in (int, float) or not 1 <= level <= 50
            or not math.isfinite(level) or level * 2 % 1 != 0):
        raise BattleRequestError(422, "指定した姿・技・個体値・PLのまま通常GLでは比較できません")
    return dict(row)


def parse(payload):
    if not is_selected_swap(payload) or set(payload) != _FIELDS or payload["quick_three"] is not True:
        raise BattleRequestError(400, "Invalid selected-slot rehearsal")
    if payload["ruleset_id"] != RULESET:
        raise BattleRequestError(422, "Only standard Great League is supported")
    index = payload["selected_index"]
    if type(index) is not int or not 0 <= index <= 2:
        raise BattleRequestError(400, "An ordered selected slot is required")
    own, opponent = payload["own"], payload["opponent"]
    if not all(type(side) is list and len(side) == 3 for side in (own, opponent)):
        raise BattleRequestError(400, "Both explicit ordered trios are required")
    own, opponent = [_card(r) for r in own], [_card(r) for r in opponent]
    replacement = _card(payload["replacement"])
    if own[index] == replacement:
        raise BattleRequestError(422, "同じ個体条件のままでは交換比較できません")
    change = "same_canonical_form" if own[index]["species"] == replacement["species"] else "different_canonical_form"
    after = [dict(row) for row in own]
    after[index] = replacement
    # Each case uses exactly the same opponent trio and standard CPU. No
    # alternate lead search, default charge, or fallback from other cups.
    return SelectedSwap({
        "quick_three": True, "ruleset_id": RULESET, "policy": STANDARD,
        "candidates": [{"id": "A", "members": own}, {"id": "B", "members": after}],
        "cases": [{"id": "X", "members": opponent}],
    }, index, change)


def verify_prepared(selection, candidates, cases):
    """Fail closed rather than compare cards if the standard path changed any requested value."""
    for actual, expected in zip(candidates + cases, selection.matrix["candidates"] + selection.matrix["cases"], strict=True):
        if actual["id"] != expected["id"]:
            raise BattleRequestError(422, "比較条件を維持できません")
        for normalized, original in zip(actual["roster"], expected["members"], strict=True):
            for field, value in original.items():
                actual_field = "level" if field == "level_override" else field
                if normalized.get(actual_field) != value:
                    raise BattleRequestError(422, "指定された技・個体値・PLを維持できないため未計算です")
