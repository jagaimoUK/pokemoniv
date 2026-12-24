"""Bridge from the existing Party job to the bounded, optional Native pass."""
from itertools import zip_longest
import json
import sqlite3
import time

import pvpoke_party_core as core
import pvpoke_party_dynamic as dynamic
import pvpoke_party_search as search
import pvpoke_party_evidence as evidence
from pvpoke_battle_store import BattleStore, BattleStoreError
from pvpoke_calculation_version import calculation_version
from pvpoke_party_owned_build import OWNED, IDEAL, load_candidates
from pvpoke_mega import is_mega_form
import pvpoke_selection_history as selection_history
import pvpoke_team_battle as battle


MAX_MANUAL_IVS_PER_SLOT = 24
MAX_QUALITY_POOL = 48
MAX_HISTORY_IVS_PER_SPECIES = 4


def locks_for(options):
    locks = options.get("locks", [{} for _ in range(6)])
    if type(locks) is not list or len(locks) != 6 or any(
            type(lock) is not dict or not set(lock) <= {"species", "individual", "moves"} or
            any(type(v) is not bool for v in lock.values()) for lock in locks):
        raise ValueError("固定条件が不正です")
    return locks


def owned_options_for(options, *, preserve_repeated=False):
    keep_species = options.get("keep_species", False)
    use_selection_history = options.get("use_selection_history", False)
    owned_ivs = options.get("owned_ivs", [[] for _ in range(6)])
    if type(keep_species) is not bool or type(use_selection_history) is not bool:
        raise ValueError("保有個体比較の条件が不正です")
    if type(owned_ivs) is not list or len(owned_ivs) != 6:
        raise ValueError("種族別の保有IV候補は6枠分で指定してください")
    cleaned = []
    for i, slot_rows in enumerate(owned_ivs):
        if type(slot_rows) is not list or len(slot_rows) > MAX_MANUAL_IVS_PER_SLOT:
            raise ValueError(f"{i+1}枠目の保有IV候補は最大{MAX_MANUAL_IVS_PER_SLOT}件です")
        parsed = []
        seen = set()
        for row in slot_rows:
            if (type(row) is not dict or set(row) != {"atk", "def", "hp"}
                    or any(type(row[k]) is not int or not 0 <= row[k] <= 15 for k in ("atk", "def", "hp"))):
                raise ValueError(f"{i+1}枠目の保有IV候補は0〜15の整数で指定してください")
            triple = (row["atk"], row["def"], row["hp"])
            if preserve_repeated or triple not in seen:
                seen.add(triple)
                parsed.append({"atk": triple[0], "def": triple[1], "hp": triple[2]})
        cleaned.append(parsed)
    return keep_species, use_selection_history, cleaned


def compatible(old, new, lock):
    if (lock.get("species") or lock.get("individual")) and old["species"] != new["species"]:
        return False
    if lock.get("individual") and any(old[k] != new[k] for k in ("atk", "def", "hp", "level")):
        return False
    if lock.get("moves") and any(old[k] != new[k] for k in ("fast", "charged1", "charged2")):
        return False
    return True


def _load_selection_history_candidates(base, catalog, normalize):
    summary = {"status": "ok", "loaded": 0, "species_matched": 0, "stale_species": [],
               "freshness": "not_checked", "ownership_confirmed": False}
    species_ids = list(dict.fromkeys(p["species"] for p in base))
    try:
        store = BattleStore.from_volume()
        resp = selection_history.app_operation(
            store, {"action": "selection_pool", "species_ids": species_ids}, species_ids=set(catalog))
    except (BattleStoreError, OSError, sqlite3.Error, ValueError):
        return [], {**summary, "status": "unavailable"}
    snapshots = resp.get("snapshots") or {}
    cards = []
    matched = set()
    for slot_card in base:
        sid = slot_card["species"]
        entry = snapshots.get(sid)
        if not entry:
            continue
        matched.add(sid)
        if entry.get("needs_reevaluation"):
            summary["stale_species"].append(sid)
        for iv_text in (entry.get("ivs") or ())[:MAX_HISTORY_IVS_PER_SPECIES]:
            parts = iv_text.split("/")
            if len(parts) != 3:
                continue
            try:
                atk, defense, hp = (int(x) for x in parts)
                raw = dict(species=sid, fast=slot_card["fast"], charged1=slot_card["charged1"],
                           charged2=slot_card["charged2"], atk=atk, hp=hp, **{"def": defense})
                normalized, = normalize([raw])
            except (ValueError, KeyError, TypeError):
                continue
            cards.append(normalized)
    summary["loaded"] = len(cards)
    summary["species_matched"] = len(matched)
    summary["stale_species"] = list(dict.fromkeys(summary["stale_species"]))
    return cards, summary


def _owned_combo_seeds(base, per_slot, opponents, matrix, weights, fixed, allowed):
    """Build full 6-species owned-only combinations via bounded coordinate descent."""
    options = []
    for i, base_id in enumerate(base):
        if i in fixed:
            options.append([base_id])
            continue
        valid_ids = [cid for cid in per_slot[i] if cid == base_id or allowed(i, cid)]
        options.append(valid_ids if valid_ids else [base_id])
    if all(opts == [base[i]] for i, opts in enumerate(options)):
        return []

    def score_team(team, primary_shield):
        profiles = [core.team_summary(team, opponents, matrix, weights, s) for s in search.DIAGONAL]
        if not all(p["complete"] for p in profiles):
            return None
        idx = search.DIAGONAL.index(primary_shield)
        worst = max((p["d0"], p["severity0"], p["d1"]) for p in profiles)
        ranks = tuple(core._summary_rank(p) for p in profiles)
        total_rating = sum(
            core.lookup(matrix, m, foe, s) or 0
            for m in team for foe in opponents for s in search.DIAGONAL
        )
        return (ranks[idx], worst, ranks[2], -sum(p["backup_coverage"] for p in profiles), -total_rating)

    seeds = []
    seen = set()
    for shield in ((2, 2), (1, 1), (0, 0)):
        team = [opts[0] for opts in options]
        for _ in range(2):
            changed = False
            for i, opts in enumerate(options):
                if len(opts) <= 1:
                    continue
                best_id, best_score = team[i], score_team(team, shield)
                for cand in opts:
                    trial = [*team[:i], cand, *team[i + 1:]]
                    sc = score_team(trial, shield)
                    if sc is not None and (best_score is None or sc < best_score):
                        best_id, best_score = cand, sc
                if best_id != team[i]:
                    team[i] = best_id
                    changed = True
            if not changed:
                break
        key = tuple(team)
        if key != tuple(base) and key not in seen:
            seen.add(key)
            seeds.append(list(team))
    return seeds


def _static_delta(before, after, opponents, matrix):
    improved, worsened = [], []
    for foe in opponents:
        old_22 = [core.lookup(matrix, x, foe, (2, 2)) for x in before]
        new_22 = [core.lookup(matrix, x, foe, (2, 2)) for x in after]
        if None in old_22 or None in new_22:
            continue
        old_ans = sum(v > 500 for v in old_22)
        new_ans = sum(v > 500 for v in new_22)
        old_best, new_best = max(old_22), max(new_22)
        diff_best = new_best - old_best
        diff_ans = new_ans - old_ans
        slot_diffs = [
            {"slot": i + 1, "before": old_22[i], "after": new_22[i], "delta": new_22[i] - old_22[i]}
            for i in range(len(before)) if before[i] != after[i] and old_22[i] != new_22[i]
        ]
        if diff_ans > 0 or (diff_ans == 0 and diff_best >= 15):
            improved.append({"opponent": foe, "answers_before": old_ans, "answers_after": new_ans,
                             "best_before": old_best, "best_after": new_best, "delta": diff_best,
                             "slots": slot_diffs})
        elif diff_ans < 0 or (diff_ans == 0 and diff_best <= -15):
            worsened.append({"opponent": foe, "answers_before": old_ans, "answers_after": new_ans,
                             "best_before": old_best, "best_after": new_best, "delta": diff_best,
                             "slots": slot_diffs})
    improved.sort(key=lambda r: (-(r["answers_after"] - r["answers_before"]), -r["delta"]))
    worsened.sort(key=lambda r: ((r["answers_after"] - r["answers_before"]), r["delta"]))
    return {"improved": improved[:6], "worsened": worsened[:6]}


def _ordered_candidate_pool(base, manual, extra, ledger, history):
    # The search truncates its input. A duplicate in a later source must
    # not move an explicitly entered card behind the cutoff.
    cards = {}
    for group in (base, manual, extra, ledger, history):
        for card in group:
            cards.setdefault(card["id"], card)
    return list(cards.values())


def compare(builder, args, result, *, pool, enemy, meta, matrix, weights, hypotheses,
            catalog, species, cpms, engine, work, on_progress=None):
    options = args["quality"]
    dynamic.settings(options)
    locks = locks_for(options)
    keep_species, use_selection_history, owned_ivs = owned_options_for(options)
    intent = options.get("intent")
    if intent not in (None, "build", "current", "individuals", "replacements"):
        raise ValueError("個体・パーティの比較目的を確認してください")
    if "move_variants" in options and type(options["move_variants"]) is not bool:
        raise ValueError("技構成の比較設定を確認してください")
    if intent is not None:
        keep_species = intent == "individuals"
    if intent == "current":
        owned_ivs = [[] for _ in range(6)]
        use_selection_history = False
    if (args.get("ruleset", "cp1500-lv50") != "cp1500-lv50" or args.get("mega_rules") is not None
            or getattr(engine, "CP_CAP", None) != 1500):
        return {"status": "unsupported_rules"}
    if not battle.enabled():
        return {"status": "disabled"}
    started = time.monotonic()
    initial = result["roster"]
    build = args["mode"] == "build"
    source = args.get("build_source") if build else options.get("source", OWNED)
    if source not in (OWNED, IDEAL):
        return {"status": "unsupported_source"}
    original = {p["id"]: p for p in pool}
    base = [original[k] for k in initial]
    if any(is_mega_form(p["species"]) or p.get("charged3") or p.get("mega_level") for p in base):
        return {"status": "unsupported_rules"}
    fixed = (set(range(6))-set(result["search"]["filled_slots"]) if build
             else set(args.get("locked_slots") or ()))
    if any(type(i) is not int or i not in range(6) for i in fixed):
        raise ValueError("固定枠の指定が正しくありません")
    normalize = lambda rows: builder._normalize(rows, catalog, species, cpms, engine, "比較候補")
    inventory = (result.get("search") or {}).get("inventory")
    provenance = {}
    for p in base:
        provenance[p["id"]] = "current_input"
    owned_ids = ({k for k in original if k not in {initial[i] for i in fixed}}
                 if build and source == OWNED else set())
    if build and source == IDEAL:
        for k in original.keys() - set(initial[i] for i in fixed):
            provenance[k] = "theory_ideal"
    for k in owned_ids:
        provenance[k] = "confirmed_inventory"

    manual_cards_by_slot = [[] for _ in range(6)]
    manual_per_slot = [[] for _ in range(6)]
    if not build:
        for i, iv_list in enumerate(owned_ivs):
            slot_card = base[i]
            for iv in iv_list:
                raw = dict(species=slot_card["species"], fast=slot_card["fast"],
                           charged1=slot_card["charged1"], charged2=slot_card["charged2"],
                           atk=iv["atk"], hp=iv["hp"], **{"def": iv["def"]})
                try:
                    norm_card, = normalize([raw])
                except (ValueError, KeyError, TypeError):
                    continue
                manual_cards_by_slot[i].append(norm_card)
                manual_per_slot[i].append(norm_card["id"])
                provenance[norm_card["id"]] = "manual_owned"

    # Preserve the current roster and share the remaining budget across slots.
    # The entered/saved IV rows remain intact even when their cards are omitted.
    manual_cards = [card for round_cards in zip_longest(*manual_cards_by_slot)
                    for card in round_cards if card is not None]
    manual_invalid = [len(owned_ivs[i]) - len(manual_per_slot[i]) for i in range(6)]
    history_cards = []
    selection_history_info = None
    if not build and use_selection_history:
        history_cards, selection_history_info = _load_selection_history_candidates(base, catalog, normalize)
        for card in history_cards:
            provenance.setdefault(card["id"], "selection_history")

    ledger_cards = []
    if (source == OWNED or keep_species or manual_cards or intent == "current") and not build:
        ledger_cards, inventory = load_candidates(catalog=catalog, species=species, cpms=cpms,
            engine=engine, fixed=[], capacity=42, normalize=normalize, pages=4,
            only_species={p["species"] for p in base} if keep_species or intent=="current" else None)
        owned_ids = {p["id"] for p in ledger_cards}
        for p in ledger_cards:
            provenance[p["id"]] = "confirmed_inventory"
        # Preserve authoritative current ledger entries before unconfirmed history hypotheses.
        if intent == "current":
            pool = base
            owned_ids &= {p["id"] for p in base}
        elif keep_species:
            base_clauses = {p["roster_clause_id"] for p in base}
            filtered_ledger = [p for p in ledger_cards if p["roster_clause_id"] in base_clauses]
            pool = _ordered_candidate_pool(base, manual_cards, [], filtered_ledger, history_cards)
        else:
            pool = _ordered_candidate_pool(base, manual_cards, [], ledger_cards, history_cards)
    # Manual IVs supplement the ideal comparison. They must not switch
    # off the selected theoretical species pool.
    if (not build and source == IDEAL and not keep_species and intent != "current"
            and (len(pool) == 6 or manual_cards)):
        extra = options.get("pool", [])
        if type(extra) is not list or len(extra) > 42:
            raise ValueError("候補は現在の6体と合わせて最大48体です")
        extra_cards = normalize(extra) if extra else meta[:24]
        for p in extra_cards:
            provenance.setdefault(p["id"], "theory_ideal")
        pool = _ordered_candidate_pool(base, manual_cards, extra_cards, ledger_cards, history_cards)
    pool = [p for p in pool if not (is_mega_form(p["species"]) or p["species"].startswith("minior")
                                     or p.get("charged3") or p.get("mega_level"))]
    omitted_before_variants = max(0, len(pool) - MAX_QUALITY_POOL)
    if omitted_before_variants:
        base_set = set(initial)
        kept = [p for p in pool if p["id"] in base_set]
        rest = [p for p in pool if p["id"] not in base_set]
        pool = kept + rest[:MAX_QUALITY_POOL - len(kept)]
    if not set(initial) <= {p["id"] for p in pool}:
        return {"status": "unsupported_rules"}
    from pvpoke_party_variants import expand
    master = json.loads((engine.DATA / "gamemaster.json").read_bytes())
    development = options.get("development") is True if intent is None else True
    pool, variants, omitted = expand(pool, base, meta, species, cpms, normalize,
        # Keep species constrains the form, not the IVs of that form.
        theory=source == IDEAL and intent != "current",
        development=development, owned_ids=owned_ids,
        variant_limit=8 if intent is not None else None,
        allow_evolution=not keep_species if intent is not None else True,
        move_variants=options.get("move_variants", False) if intent is not None else True,
        frozen_species={p["species"] for i,p in enumerate(base) if i in fixed or locks[i].get("individual")},
        move_locked_species={p["species"] for i,p in enumerate(base) if locks[i].get("moves")},
        preserve_ids={k for entries in manual_per_slot for k in entries},
        catalog=catalog if intent is not None else None,
        move_data={m["moveId"]:m for m in master["moves"]})
    for vid, vinfo in variants.items():
        provenance.setdefault(vid, "development_hypothesis" if vinfo["requires_training"] else "theory_ideal")
    # Respect the player's ordered six. For a preset, combine the baseline's
    # weakest matchups with important groups rather than using the file prefix.
    targets = enemy or evidence.targets_for(meta, initial, matrix, weights)
    if len(targets) < 3:
        return {"status": "insufficient_opponents"}
    opponents = [p["id"] for p in targets]
    versions = result["calculation_version"]
    matrix, cache = builder._matrix(None, pool, targets, versions, engine, work,
        enemy_ids=set(opponents), full_conditions=True, known=matrix)
    clauses = {p["id"]: p["roster_clause_id"] for p in pool}
    cards = {p["id"]: p for p in pool+targets+hypotheses}
    effective_locks = [
        {**locks[i], "species": True} if keep_species else dict(locks[i])
        for i in range(6)
    ]

    def allowed(i, key):
        # An individual lock is never resolved by IV equality. Without an
        # explicit link, the only provably identical card is the original.
        if effective_locks[i].get("individual"):
            return False
        if intent == "current" and variants.get(key, {}).get("current") != base[i]["id"]:
            return False
        return compatible(base[i], cards[key], effective_locks[i])

    owned_tags = {"manual_owned", "confirmed_inventory"}
    owned_per_slot = [[] for _ in range(6)]
    if not build:
        pool_ids = set(clauses)
        for i in range(6):
            clause = base[i]["roster_clause_id"]
            slot_owned = [cid for cid in manual_per_slot[i] if cid in pool_ids]
            for p in pool:
                cid = p["id"]
                if p["roster_clause_id"] == clause and provenance.get(cid) in owned_tags and cid not in slot_owned:
                    slot_owned.append(cid)
            owned_per_slot[i] = slot_owned

    seeds = (result.get("search") or result.get("optimization") or {}).get("finalists", [])
    aligned = [p["roster"] for p in seeds if set(p["roster"]) <= set(clauses)]
    combo_seeds = []
    if not build and (keep_species or any(manual_per_slot) or history_cards):
        combo_seeds = _owned_combo_seeds(initial, owned_per_slot, opponents, matrix,
                                         core.weight_rows(targets, args.get("group_weights") if not enemy else None),
                                         fixed, allowed)
        aligned = [*combo_seeds, *aligned]
    target_weights = core.weight_rows(targets, args.get("group_weights") if not enemy else None)
    boundaries, boundary_status = evidence.boundaries(pool, base, targets, species,
        (engine.DATA / "gamemaster.json").resolve())
    history_ids = {k for k in clauses if source == OWNED and provenance.get(k) == "selection_history"}
    frontier = []
    plans, stats = search.shortlist(initial, list(clauses), opponents, matrix, target_weights,
        clauses, locked=fixed, allowed=allowed, seeds=aligned,
        origins={key: v["current"] for key, v in variants.items() if v["requires_training"]},
        prioritize_seeds=bool(combo_seeds), frontier=frontier, cards=cards,
        boundary_ids={key for key,v in boundaries.items() if v["changes"]}, history_ids=history_ids)
    if calculation_version(engine.DATA) != versions:
        return {"status": "stale"}
    deadline = time.monotonic() + dynamic.CONSTRUCTION_SECONDS
    references = [p for p in plans if p["reason"] == "history_hypothesis"]
    competitors = [p for p in plans if p["reason"] != "history_hypothesis"]
    plans, stats["screen"] = dynamic.screen(competitors,frontier,cards,opponents,master,options,
        cache=builder,deadline=deadline,cancelled=lambda:builder._cancel,matrix=matrix)
    plans.extend(references)
    # Protect original answers outside the sampled six too. A highlighted
    # matchup is never silently converted into a confirmed party member.
    stats["guarded_targets"] = evidence.answer_guard(builder,initial,plans,cards,targets,
        meta if not enemy else [],matrix,versions,engine,work)
    for p in plans:
        team = p["roster"]
        p["conflicts"] = evidence.role_conflicts(team, opponents, matrix)
        p["boundaries"] = [dict(v, candidate=k) for k in team if (v:=boundaries.get(k))]
        p["by_shield"] = {f"{a}-{b}": core.party_matchup_heatmap(team, opponents, matrix, (a, b))
                          for a, b in core.ALL_SHIELDS}
        p["profiles"] = {f"{a}-{b}": core.team_summary(team, opponents, matrix, target_weights, (a,b))
                         for a, b in search.DIAGONAL}
        p["matching"] = core.assignment_report(team, opponents[:3], matrix)
        p["static_delta"] = _static_delta(initial, team, opponents, matrix)
        p["unowned_slots"] = [i for i, k in enumerate(team) if provenance.get(k) not in owned_tags]
        p["history_hypothesis_only"] = not history_ids.isdisjoint(team)
        if p is not plans[0]:
            p["current_reference_only"] = intent == "current"
    extra_cases = []
    order = dynamic.settings(options)[0]
    groups = dynamic._opposing(opponents, order) if max(order)<len(opponents) else []
    for variant in hypotheses:
        prior = next((p for p in targets if p["species"] == variant["species"]), None)
        if prior and prior["id"] != variant["id"]:
            group = next((g for g in groups if prior["id"] in g), None)
            if group:
                extra_cases.append(tuple(variant["id"] if x==prior["id"] else x for x in group))
    if builder._cancel:
        raise ValueError("cancelled")
    result["labels"].update(builder._labels_for(cards.values()))
    manual_used = [len(set(entries) & set(clauses)) for entries in manual_per_slot]
    manual_omitted = [len(set(entries)) - used for entries, used in zip(manual_per_slot, manual_used)]
    metadata = dict(boundary_status=boundary_status, variants=variants, variants_omitted=omitted,
                   pool_omitted=omitted_before_variants, pool_limit=MAX_QUALITY_POOL,
                   manual_omitted=manual_omitted, manual_invalid=manual_invalid,
                   provenance={k: provenance.get(k, "current_input") for k in clauses},
                   keep_species=keep_species, intent=intent,
                   manual_owned_counts=manual_used,
                   types={key: [t for t in species[card["species"]].get("types", ()) if t != "none"]
                          for key, card in cards.items()},
                   selection_history=selection_history_info,
                   missing_owned_slots=[i for i in range(6) if not build and not owned_per_slot[i]],
                   source=source, inventory=inventory, search=stats, cache=cache,
                   targets=opponents, target_source="specified" if enemy else "preset",
                   opponent_groups=len(list(core.legal_triples(opponents))),
                   opponent_orders=len(list(core.legal_triples(opponents))) * 6,
                   )

    def progress(quality):
        if on_progress and not builder._cancel and calculation_version(engine.DATA) == versions:
            on_progress({**quality, **metadata})

    quality = dynamic.evaluate(plans, cards, opponents, matrix, master, options, extra_cases=extra_cases,
        cache=builder, on_progress=progress if on_progress else None, cancelled=lambda: builder._cancel,
        deadline=deadline)
    if builder._cancel:
        raise ValueError("cancelled")
    if calculation_version(engine.DATA) != versions:
        return {"status": "stale"}
    if quality["status"] != "evaluated":
        return quality
    if stats["screen"].get("retryable"):
        quality["retryable"] += stats["screen"]["retryable"]
        quality["recommended"] = 0
        quality["screen_incomplete"] = True
    winner = quality["plans"][quality["recommended"]]
    result["recommended_roster"] = list(winner["roster"])
    return {**quality, **metadata, "total_seconds": round(time.monotonic()-started, 3)}
