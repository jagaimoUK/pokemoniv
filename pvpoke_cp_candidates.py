"""Exact CP inversion for validated species and increasing (level, CPM) pairs."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import product
import math


@dataclass(frozen=True, slots=True)
class CPCandidate:
    level: float
    attack: int
    defense: int
    stamina: int


def matches(base, levels, observed_cp, exact=None):
    """All matching half-levels, including multiple levels with the same floored CP."""
    stats = base["atk"], base["def"], base["hp"]
    squared = tuple(cpm ** 2 for _, cpm in levels)
    roots_def = tuple(math.sqrt(stats[1] + x) for x in range(16))
    roots_hp = tuple(math.sqrt(stats[2] + x) for x in range(16))
    triples = (exact,) if exact is not None else product(range(16), repeat=3)
    for atk, defn, hp in triples:
        factor = (stats[0] + atk) * roots_def[defn] * roots_hp[hp]
        def cp_at(cpm_sq):
            return max(10, math.floor(factor * cpm_sq / 10.0))
        first = bisect_left(squared, observed_cp, key=cp_at)
        if first == len(squared) or cp_at(squared[first]) != observed_cp:
            continue
        end = bisect_right(squared, observed_cp, lo=first, key=cp_at)
        for i in range(first, end):
            yield CPCandidate(levels[i][0], atk, defn, hp)


def representative(candidates, base, cpms):
    """Spectator tie-break. A high stat product is not evidence of ownership."""
    def rank(c):
        cpm = cpms[int(c.level * 2) - 2]
        score = ((base["atk"] + c.attack) * cpm * (base["def"] + c.defense) * cpm *
                 max(10, math.floor((base["hp"] + c.stamina) * cpm)))
        return score, c.attack, c.defense, c.stamina, c.level
    return max(candidates, key=rank, default=None)
