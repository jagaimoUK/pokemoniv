"""Select PvPoke opponent IV presets for Great League using GameMaster data."""

import math

AUTO_IV_MODES = ("default", "rank1", "attack", "defense")
MANUAL_IV_MODES = ("source", "custom")
IV_MODES = MANUAL_IV_MODES + AUTO_IV_MODES


def _levels(pokemon, cpms, level_cap):
    highest = min(float(level_cap), float(pokemon.get("levelCap") or level_cap))
    lowest = max(1.0, float(pokemon.get("levelFloor") or 1))
    choices = [
        (half / 2, float(cpms[half - 2]))
        for half in range(math.ceil(lowest * 2), math.floor(highest * 2) + 1)
        if 0 <= half - 2 < len(cpms)
    ]
    if not choices:
        raise ValueError("選択可能なレベルがありません")
    return choices


def _cp(base, cpm, atk, defense, hp):
    return max(10, math.floor(
        (base["atk"] + atk) * math.sqrt(base["def"] + defense) *
        math.sqrt(base["hp"] + hp) * cpm ** 2 / 10
    ))


def species_iv_floor(pokemon, moves=()):
    """Return the existing PvPoke catalogue/moveset floor, preserving precedence.

    Pokemon.generateIVCombinations applies RETURN after untradeable/shadow
    rules. Keep that ordering; explicit search filters are combined separately.
    """
    tags = set(pokemon.get("tags") or ())
    floor = 0
    if ("legendary" in tags or "ultrabeast" in tags) and "wildlegendary" not in tags:
        floor = 1
    if ("legendary" in tags or "ultrabeast" in tags) and (
        "shadow" in tags or pokemon["speciesId"].endswith("_shadow")
    ):
        floor = 6
    if "untradeable" in tags:
        floor = 10
    if "RETURN" in moves:
        floor = 2
    return floor


def select_opponent_ivs(pokemon, cpms, mode, moves=(), cp_cap=1500, level_cap=50):
    """Return (attack_iv, defense_iv, hp_iv, level_override).

    default: GameMaster's exact cp1500 preset including its stored level.
    rank1: max stat product; attack and defense maximize each actual stat.
    Follows PvPoke's IV floors, level cap and stable IV tie order.
    """
    if mode not in AUTO_IV_MODES:
        raise ValueError("自動個体値モードは default / rank1 / attack / defense です")

    levels = _levels(pokemon, cpms, level_cap)
    base = pokemon["baseStats"]

    if mode == "default":
        preset = (pokemon.get("defaultIVs") or {}).get("cp1500")
        if not isinstance(preset, (list, tuple)) or len(preset) != 4:
            raise ValueError(f'{pokemon["speciesId"]}: PvPokeデフォルト(cp1500)が未登録です')
        level = float(preset[0])
        ivs = tuple(int(x) for x in preset[1:])
        valid_level = next((cpm for lv, cpm in levels if abs(lv - level) < 0.001), None)
        if valid_level is None or any(not 0 <= x <= 15 for x in ivs):
            raise ValueError(f'{pokemon["speciesId"]}: デフォルト個体値・レベルが無効です')
        if _cp(base, valid_level, *ivs) > cp_cap:
            raise ValueError(f'{pokemon["speciesId"]}: デフォルトCPが{cp_cap}を超えています')
        return (*ivs, level)

    return _best_opponent_ivs(pokemon, levels, species_iv_floor(pokemon, moves),
                              (mode,), cp_cap)[mode]


def resolved_ivs(selected, *, level_policy, explicit_level=None):
    """Preserve the input intent. Missing IVs in old parties implied cap growth."""
    if level_policy not in ("preset", "optimize"):
        raise ValueError("Unknown level policy")
    atk, defense, hp, preset_level = selected
    level = explicit_level if explicit_level is not None else (
        preset_level if level_policy == "preset" else None)
    # Clear a prior automatic choice even when no preset level is available.
    return {"atk": atk, "def": defense, "hp": hp, "level_override": level}


def select_ranked_opponent_ivs(pokemon, cpms, modes, *, floor, cp_cap=1500, level_cap=50):
    """Reuse the same exact CP/level search across the requested ranking modes."""
    modes = tuple(dict.fromkeys(modes))
    if not modes or any(mode not in ("rank1", "attack", "defense") for mode in modes):
        raise ValueError("ランキング個体値モードは rank1 / attack / defense です")
    return _best_opponent_ivs(pokemon, _levels(pokemon, cpms, level_cap), floor, modes, cp_cap)


def _best_opponent_ivs(pokemon, levels, floor, modes, cp_cap):
    base = pokemon["baseStats"]
    values = range(15, floor - 1, -1)
    hp_roots = {iv: math.sqrt(base["hp"] + iv) for iv in values}
    defense_roots = {iv: math.sqrt(base["def"] + iv) for iv in values}
    attack_stats = {iv: base["atk"] + iv for iv in values}
    cpm_squared = [cpm ** 2 for _, cpm in levels]
    shedinja = pokemon.get("dex") == 292
    best = {}
    best_scores = dict.fromkeys(modes, -1.0)
    # Preserve descending HP, DEF, ATK tie order, plus the original
    # multiplication order before flooring CP at a league boundary.
    for hp in values:
        for defense in values:
            for attack in values:
                cp_base = attack_stats[attack] * defense_roots[defense] * hp_roots[hp]
                lo, hi, selected = 0, len(levels) - 1, -1
                while lo <= hi:
                    mid = (lo + hi) // 2
                    if max(10, math.floor(cp_base * cpm_squared[mid] / 10)) <= cp_cap:
                        selected = mid
                        lo = mid + 1
                    else:
                        hi = mid - 1
                if selected == -1:
                    continue
                level, cpm = levels[selected]
                actual_atk = attack_stats[attack] * cpm
                actual_def = (base["def"] + defense) * cpm
                if "rank1" in best_scores:
                    actual_hp = 10 if shedinja else max(10, math.floor((base["hp"] + hp) * cpm))
                    score = actual_atk * actual_def * actual_hp
                    if score > best_scores["rank1"]:
                        best_scores["rank1"] = score
                        best["rank1"] = (attack, defense, hp, level)
                if "attack" in best_scores and actual_atk > best_scores["attack"]:
                    best_scores["attack"] = actual_atk
                    best["attack"] = (attack, defense, hp, level)
                if "defense" in best_scores and actual_def > best_scores["defense"]:
                    best_scores["defense"] = actual_def
                    best["defense"] = (attack, defense, hp, level)
    if not best:
        raise ValueError(f'{pokemon["speciesId"]}: CP{cp_cap}以下に適合する個体値がありません')
    return best
