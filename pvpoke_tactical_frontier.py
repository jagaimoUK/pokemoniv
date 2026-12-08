"""Server-only restoration of a tactical exercise from a legal replay prefix.

The browser does not supply the seed, action prefix, or private roster. This
module uses the regular quick battle worker rather than importing a snapshot
of HP, energy, clocks, or RNG. A changed ruleset can invalidate a fixture.
"""
from dataclasses import dataclass


class FrontierUnavailable(ValueError):
    """The pinned exercise no longer reaches a valid decision."""


@dataclass(frozen=True, slots=True)
class TacticalFrontier:
    seed: int
    prefix: tuple[str, ...]
    phase: str
    choices: tuple[str, ...]
    max_hp_percent: int | None = None
    expected_turn: int | None = None

    def __post_init__(self):
        if type(self.seed) is not int or not 0 <= self.seed <= 0xffffffff:
            raise ValueError("Invalid tactical seed")
        if (type(self.prefix) is not tuple or not 1 <= len(self.prefix) <= 128 or
                any(type(action) is not str or not 1 <= len(action) <= 24 for action in self.prefix)):
            raise ValueError("Invalid tactical prefix")
        if self.phase not in ("turn", "shield", "replace"):
            raise ValueError("Invalid tactical phase")
        if (type(self.choices) is not tuple or not 2 <= len(self.choices) <= 8 or
                any(type(action) is not str or not 1 <= len(action) <= 24 for action in self.choices) or
                len(set(self.choices)) != len(self.choices)):
            raise ValueError("Invalid tactical choices")
        if self.max_hp_percent is not None and (
                type(self.max_hp_percent) is not int or not 1 <= self.max_hp_percent <= 100):
            raise ValueError("Invalid tactical HP bound")
        if self.expected_turn is not None and (
                type(self.expected_turn) is not int or not 1 <= self.expected_turn <= 501):
            raise ValueError("Invalid tactical turn")

    def restore(self, environment):
        """Return only the worker's live observation at the decision frontier."""
        view, _ = environment.reset(seed=self.seed)
        for action in self.prefix:
            if view is None or action not in view["legal_actions"]:
                raise FrontierUnavailable("Tactical replay no longer matches legal choices")
            view, _, terminated, truncated, _ = environment.step(action)
            if terminated or truncated:
                raise FrontierUnavailable("Tactical replay ended before the exercise")
        if (view is None or view["phase"] != self.phase or
                not set(self.choices).issubset(view["legal_actions"])):
            raise FrontierUnavailable("Tactical decision is no longer reachable")
        if self.expected_turn is not None and view["turn"] != self.expected_turn:
            raise FrontierUnavailable("Tactical decision moved to a different turn")
        if self.max_hp_percent is not None:
            own = view["own"]
            active = own["team"][own["active_slot"]]
            if not 0 < active["hp"] * 100 <= self.max_hp_percent * active["max_hp"]:
                raise FrontierUnavailable("Tactical low-HP condition is no longer met")
        return view
