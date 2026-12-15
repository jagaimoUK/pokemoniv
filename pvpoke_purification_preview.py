"""Isolated, read-only Purification preview contract. No product/route wiring.

Never pass these data classes to ownership/import/sync, a keep selector, or any
GO query/cleanup. The supported product-facing entry reports availability
only. Numeric modelling below is explicitly experimental, not a claim
that Niantic verified the assumed +2 / minimum PL25 formula.
"""
from dataclasses import dataclass
import math
from collections.abc import Mapping, Sequence
from pvpoke_mega import can_evolve_to, compute_cp, is_mega_form, is_shadow_form


PREVIEW_SCHEMA = "purification-preview-v1"
LAB_MODEL = "assumption-iv-plus2-clamp-pl25-v1"
BOX_OBSERVED_SHADOW = frozenset(("box_shadow_badge", "purify_ocr"))


@dataclass(frozen=True, slots=True)
class ObservedShadow:
    # Snapshot adapted from already-confirmed BOX observation. Never written
    # back. canonical_form is the actual exact reader form, without suffix.
    canonical_form: str
    actual_state: str
    verification_method: str
    actual_cp: int
    actual_ivs: tuple[int, int, int]
    reliable_box_record: bool


@dataclass(frozen=True, slots=True)
class Preview:
    status: str
    schema: str = PREVIEW_SCHEMA
    model: str | None = None
    hypothetical_cp: int | None = None
    hypothetical_ivs: tuple[int, int, int] | None = None
    hypothetical_level_times_two: int | None = None
    observed_source_cp: int | None = None
    hypothetical_evaluation_form: str | None = None
    hypothetical_evaluation_form_cp: int | None = None
    cap_comparison_under_assumption: str | None = None
    # There is deliberately no eligibility, ownership, action, search or tag
    # field; consumers must not translate this candidate into a GO operation.


def _availability(enabled: bool, source: ObservedShadow) -> str:
    if enabled is not True:
        return "off"
    if source.actual_state in ("PURIFIED", "NORMAL_CONFIRMED"):
        return "not_applicable"
    if source.actual_state != "SHADOW" or source.reliable_box_record is not True:
        return "unconfirmed_observation"
    if source.verification_method not in BOX_OBSERVED_SHADOW:
        return "unconfirmed_observation"
    if (type(source.canonical_form) is not str or not source.canonical_form
            or type(source.actual_cp) is not int or not 10 <= source.actual_cp <= 10000
            or type(source.actual_ivs) is not tuple or len(source.actual_ivs) != 3
            or any(type(x) is not int or not 0 <= x <= 15 for x in source.actual_ivs)):
        return "invalid_observation"
    return "rule_unverified"


def preview_status(enabled: bool, source: ObservedShadow) -> Preview:
    """Read-only consumer boundary; no exact numeric mechanics are confirmed."""
    return Preview(_availability(enabled, source))


def lab_assumption_preview(
    enabled: bool,
    source: ObservedShadow,
    *,
    species: Mapping,
    cpms: Sequence[float],
    trainer_level: int | None,
    buddy_boost_active: bool | None,
    verified_level_times_two: int | None = None,
    league_cap: int | None = 1500,
    target_form: str | None = None,
    # Supplied by a trusted form/gender matcher for this observation only.
    # Never use caller text or an existing persisted recommendation list.
    verified_evolution_targets: frozenset[str] = frozenset(),
) -> Preview:
    """Internal exploration only; one labelled model, never an operation."""
    availability = _availability(enabled, source)
    if availability != "rule_unverified":
        return Preview(availability)
    if buddy_boost_active is not False:
        return Preview("buddy_boost_unverified")
    if trainer_level is not None and (type(trainer_level) is not int or not 1 <= trainer_level <= 100):
        return Preview("trainer_level_unverified")
    if league_cap is not None and (type(league_cap) is not int or league_cap not in (1500, 2500)):
        return Preview("unsupported_cap")
    if (not isinstance(cpms, (tuple, list)) or len(cpms) < 99
            or any(type(c) not in (int, float) or not math.isfinite(c) or c <= 0 for c in cpms[:99])
            or any(before >= after for before, after in zip(cpms[:98], cpms[1:99]))):
        return Preview("cp_data_unverified")
    sid = source.canonical_form
    base, shadow = species.get(sid), species.get(sid + "_shadow")
    # Do not infer a regional/other form or let a conflicting data snapshot
    # implicitly change an actual base species into another one.
    if (not isinstance(base, Mapping) or not isinstance(shadow, Mapping)
            or base.get("speciesId") != sid or shadow.get("speciesId") != sid + "_shadow"
            or "shadow" in base.get("tags", ()) or "shadow" not in shadow.get("tags", ())
            or "mega" in base.get("tags", ())):
        return Preview("unconfirmed_species_mapping")
    stats = base.get("baseStats")
    if (not isinstance(stats, Mapping) or stats != shadow.get("baseStats")
            or any(type(stats.get(k)) is not int or stats[k] <= 0 for k in ("atk", "def", "hp"))):
        return Preview("cp_data_unverified")
    target_form = sid if target_form is None else target_form
    if target_form == sid:
        target_stats = stats
    else:
        if (type(target_form) is not str or is_shadow_form(target_form) or is_mega_form(target_form)
                or target_form not in verified_evolution_targets or not can_evolve_to(sid, target_form, species)):
            return Preview("evolution_target_unverified")
        target = species.get(target_form)
        if (not isinstance(target, Mapping) or target.get("speciesId") != target_form
                or "shadow" in target.get("tags", ()) or "mega" in target.get("tags", ())):
            return Preview("evolution_target_unverified")
        target_stats = target.get("baseStats")
        if (not isinstance(target_stats, Mapping)
                or any(type(target_stats.get(k)) is not int or target_stats[k] <= 0 for k in ("atk", "def", "hp"))):
            return Preview("cp_data_unverified")
    keys = ("attack", "defense", "hp")
    source_ivs = dict(zip(keys, source.actual_ivs, strict=True))
    if verified_level_times_two is not None:
        if (type(verified_level_times_two) is not int or not 2 <= verified_level_times_two <= 100
                or compute_cp(stats, source_ivs, verified_level_times_two / 2, cpms) != source.actual_cp):
            return Preview("inconsistent_source_level")
        levels = [verified_level_times_two]
    else:
        levels = [level2 for level2 in range(2, 101)
                  if compute_cp(stats, source_ivs, level2 / 2, cpms) == source.actual_cp]
        if not levels:
            return Preview("inconsistent_observed_cp")
    # Only this experimental branch assumes +2 cap15 and max(original PL,
    # min(Trainer PL,25)). Unknown trainer means examine all possible minima
    # 1..25, not pick 25 silently or discard lower possibilities. If different
    # matching original levels or minima all collapse to one CP pair, this is
    # an exact consensus within the model, not an exact real-world claim.
    floors = range(2, 51, 2) if trainer_level is None else (2 * min(trainer_level, 25),)
    projected_levels = {max(level2, floor) for level2 in levels for floor in floors}
    purify_ivs = tuple(min(iv + 2, 15) for iv in source.actual_ivs)
    projected_iv = dict(zip(keys, purify_ivs, strict=True))
    projections = {(compute_cp(stats, projected_iv, level2 / 2, cpms),
                    compute_cp(target_stats, projected_iv, level2 / 2, cpms))
                   for level2 in projected_levels}
    if len(projections) != 1:
        return Preview("trainer_level_unverified" if trainer_level is None else "ambiguous_post_cp")
    purify_cp, target_cp = next(iter(projections))
    cap = None if league_cap is None else ("at_or_below" if target_cp <= league_cap else "over")
    return Preview("assumption_only", model=LAB_MODEL, hypothetical_cp=purify_cp,
                   hypothetical_ivs=purify_ivs,
                   hypothetical_level_times_two=next(iter(projected_levels)) if len(projected_levels) == 1 else None,
                   observed_source_cp=source.actual_cp, hypothetical_evaluation_form=target_form,
                   hypothetical_evaluation_form_cp=target_cp, cap_comparison_under_assumption=cap)
