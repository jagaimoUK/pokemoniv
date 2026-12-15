"""Scratch adapter: hypothetical ranking and actual lookup are different types.

The adapter is deliberately not a route. Input observation, evolution evidence,
opponents, paths and digests must come from the trusted server, not a browser.
It never returns an app-recommendations-v1 payload to the Android bridge.
"""
from collections.abc import Sequence
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

from pvpoke_purification_preview import LAB_MODEL, ObservedShadow, lab_assumption_preview
from pvpoke_app_selection import recommend
from pvpoke_direct_backend import DirectMatrixClient, DirectMatrixError
from pvpoke_go_search import search_string
from pvpoke_mega import compute_cp, is_mega_form, is_shadow_form, max_level_and_cp
from pvpoke_selection_matrix import SelectionMatrix, SHIELDS


MODE = "purification-evaluation-v1"
PROFILE = "assume-tl25-or-higher-no-buddy-v1"
SHIELD_PAIRS = ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2))
CPM_1_TO_50_SHA256 = "64da70025645379e9ae802edaebfc221a5172b12edb54832214dcbcc180df285"
MAX_ROWS, MAX_OPPONENTS = 24, 24
ACTUAL_STATES = {"SHADOW": "shadow", "PURIFIED": "purified", "NORMAL_CONFIRMED": "normal_confirmed"}
SAFE_MANUAL_FORM = re.compile(r"[a-z0-9]+(?:_(?:alolan|galarian|hisuian|paldean))?")
SAFE_NAME = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9 .’'()-]{1,70}")


@dataclass(frozen=True, slots=True)
class ObservedRow:
    row_id: int
    observation: ObservedShadow
    protected: bool = False
    verified_evolutions: frozenset[str] = frozenset()


def _as_iv(values):
    return dict(zip(("attack", "defense", "hp"), values, strict=True))


def _iv_key(values):
    return "/".join(map(str, values))


def _catalog(path, digest):
    if not isinstance(digest, str) or re.fullmatch("[a-f0-9]{64}", digest) is None:
        raise ValueError("verified gamemaster pin required")
    with path.open("rb") as handle:
        data = handle.read(16 * 1024 * 1024 + 1)
    if len(data) > 16 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("gamemaster pin mismatch")
    rows = json.loads(data)["pokemon"]
    species = {row["speciesId"]: row for row in rows}
    if not species or len(species) != len(rows):
        raise ValueError("invalid pinned species identities")
    return species


def _target_moves(target, moves, *, purification):
    if (type(moves) is not tuple or len(moves) != 3
            or any(type(move) is not str for move in moves)):
        return False
    fast, one, two = moves
    # A Return profile is admitted only if this exact pinned form explicitly
    # supports Return. Missing support is not a fallback to another move.
    charged_pool = target.get("chargedMoves", ())
    if purification and any(m == "FRUSTRATION" or (m == "RETURN" and m not in charged_pool)
                           for m in (one, two)):
        return False
    return (fast in target.get("fastMoves", ()) and one != two
            and all(m in charged_pool or m in target.get("eliteMoves", ()) for m in (one, two)))


def _manual_source(row, species):
    obs = row.observation
    sid = obs.canonical_form
    name = species[sid].get("speciesName")
    # The old query builder can intentionally broaden unsupported form names.
    # This adapter does not emit a lookup for such forms.
    if not (SAFE_MANUAL_FORM.fullmatch(sid) and isinstance(name, str) and SAFE_NAME.fullmatch(name)):
        return None
    query = search_string(name, _iv_key(obs.actual_ivs), True, sid)
    tokens = query.split("&")
    if tokens.count("shadow") != 1 or len(tokens) not in (5, 6):
        return None
    return {"kind": "manual-original-search-only", "row_id": row.row_id, "source_species": sid,
            "status": "shadow", "cp": obs.actual_cp, "ivs": list(obs.actual_ivs),
            "query": f"{query}&cp{obs.actual_cp}", "requires_individual_confirmation": True}


def _native_recommend(matrix_client, candidates, opponents, cap, target, moves):
    axis = None
    candidates_by_key = dict.fromkeys(candidates)
    ratings = {}
    for condition, pair in zip(SHIELDS, SHIELD_PAIRS, strict=True):
        table = matrix_client.simulate(list(candidates.values()), opponents, pair, cp_cap=cap)
        if len(table) != len(candidates) + 1 or table[0][-4:] != ["Wins", "Losses", "Draws", "Average"]:
            raise DirectMatrixError("matrix dimensions")
        header = table[0][1:-4]
        if len(header) != len(opponents) or (axis is not None and header != axis):
            raise DirectMatrixError("matrix axis")
        axis = header
        per = {}
        for key, row in zip(candidates_by_key, table[1:], strict=True):
            values = row[1:-4]
            if (len(row) != len(table[0]) or str(row[0]).split()[-1] != key
                    or any(type(x) is not int or not 0 <= x <= 1000 for x in values)):
                raise DirectMatrixError("matrix rating or candidate identity")
            per[key] = values
        ratings[condition] = per
    result = recommend({"default": SelectionMatrix(axis, list(candidates), ratings, {})},
                       dict(species=target["speciesId"], fast=moves[0], charged1=moves[1], charged2=moves[2]),
                       target["speciesName"])
    # No raw recommendation, action, source candidate, tactical private
    # evidence, or generated query may cross the hypothetical boundary.
    summary = {iv: {"mean_matrix_rating": round(mean, 2), "grade": None, "rank": None}
               for iv, mean in result["moveset_summary"]["iv_mean_ratings"].items()}
    for rec in result["recommendations"]:
        for iv in [rec["ivs"], *(equiv["ivs"] for equiv in rec["equivalent_candidates"])]:
            summary[iv].update(grade=rec["grade"], rank=rec["rank"])
    return summary


def compare_observed_shadow(
    rows: Sequence[ObservedRow],
    *,
    mode: str | None,
    profile: str | None = None,
    league_cap: int | None = None,
    target_id: str | None = None,
    moves: tuple[str, str, str] | None = None,
    opponents: Sequence[dict] = (),
    gamemaster: Path | None = None,
    gamemaster_sha256: str | None = None,
    cpms: Sequence[float] = (),
    engine_source: Path | None = None,
    tmp: Path | None = None,
):
    """A different return shape; disabled callers retain their ordinary flow.

    'preview_only' denotes scope, not authentication. Caller must never trust
    such a flag when supplied from untrusted JSON.
    """
    if mode is None:
        return None
    if mode != MODE or profile != PROFILE:
        raise ValueError("explicit scoped model required")
    if (type(league_cap) is not int or league_cap not in (1500, 2500)
            or not 1 <= len(rows) <= MAX_ROWS or not 1 <= len(opponents) <= MAX_OPPONENTS):
        raise ValueError("unsupported comparison scope")
    if any(type(row) is not ObservedRow or type(row.row_id) is not int or row.row_id < 0
           or type(row.observation) is not ObservedShadow or type(row.protected) is not bool
           or type(row.verified_evolutions) is not frozenset for row in rows):
        raise ValueError("invalid trusted observation shape")
    if len({row.row_id for row in rows}) != len(rows):
        raise ValueError("duplicate source identity")
    if (len(cpms) < 99 or hashlib.sha256(json.dumps(list(cpms[:99]), separators=(",", ":"))
                                         .encode("ascii")).hexdigest() != CPM_1_TO_50_SHA256):
        raise ValueError("combat power table pin mismatch")
    species = _catalog(gamemaster, gamemaster_sha256)
    target = species.get(target_id)
    if (target is None or is_shadow_form(target_id) or is_mega_form(target_id) or "mega" in target.get("tags", ())
            or not _target_moves(target, moves, purification=True)):
        raise ValueError("unverified ordinary evaluation form or moves")
    for opp in opponents:
        form = species.get(opp.get("species"))
        iv = tuple(opp.get(stat) for stat in ("atk", "def", "hp"))
        lvl, cp = opp.get("level"), opp.get("cp")
        if (form is None or is_mega_form(form["speciesId"])
                or not _target_moves(form, tuple(opp.get(m) for m in ("fast", "charged1", "charged2")), purification=False)
                or any(type(v) is not int or not 0 <= v <= 15 for v in iv)
                or type(lvl) not in (int, float) or not 1 <= lvl <= 50 or lvl * 2 != int(lvl * 2)
                or type(cp) is not int or cp > league_cap or compute_cp(form["baseStats"], _as_iv(iv), lvl, cpms) != cp):
            raise ValueError("unverified opponent")

    results, prepared = [], {}
    for row in rows:
        obs = row.observation
        item = {"row_id": row.row_id, "observed": {"ivs": list(obs.actual_ivs), "cp": obs.actual_cp,
                "status": ACTUAL_STATES.get(obs.actual_state, "unknown"), "source_species": obs.canonical_form,
                "protected": row.protected},
                "evaluation": None, "reference_summary": None, "original_search_handoff": None}
        results.append(item)
        model = lab_assumption_preview(True, obs, species=species, cpms=cpms, trainer_level=25,
                                      buddy_boost_active=False, league_cap=league_cap, target_form=target_id,
                                      verified_evolution_targets=row.verified_evolutions)
        item["status"] = model.status
        if model.status != "assumption_only":
            continue
        iv, lvl2 = model.hypothetical_ivs, model.hypothetical_level_times_two
        item["evaluation"] = {"ivs": list(iv), "species": target_id,
                              "post_purification_source_cp": model.hypothetical_cp,
                              "post_purification_evolved_cp": model.hypothetical_evaluation_form_cp,
                              "post_purification_level": None if lvl2 is None else lvl2 / 2,
                              "goal_cp": None, "goal_level": None}
        if model.cap_comparison_under_assumption != "at_or_below":
            item["status"] = "excluded_post_cp_over_cap"
            continue
        goal = max_level_and_cp(target["baseStats"], _as_iv(iv), cp_cap=league_cap, cpms=cpms)
        if lvl2 is None or goal is None or goal[0] < lvl2 / 2:
            item["status"] = "post_purification_level_unverified"
            continue
        key = _iv_key(iv)
        sim = dict(species=target_id, fast=moves[0], charged1=moves[1], charged2=moves[2],
                   atk=iv[0], hp=iv[2], level=goal[0], cp=goal[1], **{"def": iv[1]})
        if key in prepared and prepared[key] != sim:
            raise ValueError("inconsistent simulation identity")
        prepared[key] = sim
        item["status"] = "prepared"
        item["evaluation"].update(goal_level=goal[0], goal_cp=goal[1])

    summaries = {}
    if prepared:
        try:
            client = DirectMatrixClient(gamemaster=gamemaster, gamemaster_sha256=gamemaster_sha256, log_dir=tmp,
                                        source=engine_source, timeout_seconds=4)
            try:
                # All six bounded runs must succeed or no row receives a
                # partial summary/query. No alternate dataset or engine.
                summaries = _native_recommend(client, prepared, list(opponents), league_cap, target, moves)
            finally:
                client.close()
        except (DirectMatrixError, OSError):
            pass
    for row, item in zip(rows, results, strict=True):
        if item["status"] != "prepared":
            continue
        key = _iv_key(item["evaluation"]["ivs"])
        if key not in summaries:
            item["status"] = "ranking_unavailable"
            continue
        item["status"] = "ranked_reference_only"
        item["reference_summary"] = dict(summaries[key])
        item["original_search_handoff"] = _manual_source(row, species)
    return {"schema": MODE, "preview_only": True, "profile": PROFILE, "formula": LAB_MODEL,
            "league_cap": league_cap, "condition_count": len(SHIELDS) if summaries else 0,
            "evaluated_projection_count": len(summaries), "rows": results,
            "automatic_actions": [], "automatic_cleanup_queries": [],
            "preserved_protected_row_ids": [row.row_id for row in rows if row.protected]}
