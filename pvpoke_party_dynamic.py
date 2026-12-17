"""Fixed-budget construction evaluation on the existing, non-learning Native engine."""
from collections import Counter
from hashlib import sha256
import json
import subprocess
import time

from pvpoke_child_env import child_environment
import pvpoke_party_continuity as paired
import pvpoke_party_core as core
import pvpoke_party_search as search
import pvpoke_team_battle as battle
from pvpoke_mega import is_mega_form
from pvpoke_tactical_history import engine_revision

MAX_TRIALS = 192
MAX_BYTES = 4 * 1024 * 1024
INTENTS = ("standard", "hold", "save_shield", "stay", "catch", "sacrifice", "farm")
WIN, LOSS, DRAW = "self_ko_win", "opponent_ko_win", "simultaneous_ko"
FIXED = ((0, 1, 2), (3, 4, 5))


def settings(options):
    if type(options) is not dict:
        raise ValueError("構築比較の条件が不正です")
    order = options.get("opponent_order", [0, 1, 2])
    tendency = options.get("tendency", "save_shield")
    evidence = options.get("evidence", "hypothesis")
    more = options.get("more", False)
    if (type(order) is not list or len(order) != 3 or
            not all(type(i) is int and 0 <= i < 6 for i in order) or len(set(order)) != 3
            or tendency not in INTENTS or evidence not in ("hypothesis", "observed")
            or type(more) is not bool):
        raise ValueError("選出順・方針の指定が不正です")
    return order, tendency, evidence, more


def _supported(card, species, moves):
    sid = card["species"]
    if (not card.get("charged2") or card.get("mega_level") or card.get("charged3")
            or is_mega_form(sid) or not battle._is_legal_cpu_species(
                sid, species.get(sid), allow_cramorant=True)
            or battle._unsupported_move(card, moves)):
        return False
    try:
        battle.prepared(battle.prepared_card(card))
    except (ValueError, KeyError):
        return False
    return True


def _native(trials, cards, master):
    """Share identical cells within this request only. Never read or update a replay."""
    if not 1 <= len(trials) <= MAX_TRIALS:
        raise ValueError("3対3の比較予算を超えました")
    staged = battle.quick_gamemaster_bytes(master)
    digest = sha256(staged).hexdigest()
    species = {p["speciesId"]: p for p in master["pokemon"]}
    moves = {m["moveId"]: m for m in master["moves"]}
    used = list(dict.fromkeys(k for own, foe, _, _ in trials for k in (*own, *foe)))
    index = {k: i for i, k in enumerate(k for k in used if _supported(cards[k], species, moves))}
    prepared = [battle.prepared_card(cards[k]) for k in index]
    # Exclude only unsupported selections. An unsupported member in another
    # selection must neither suppress a valid trial nor generate a substitute.
    pending = {key: [[index[k] for k in key[0]], [index[k] for k in key[1]], *key[2:]]
               for key in trials if all(k in index for k in (*key[0], *key[1]))}
    results = {key: {"status": "uncomputed", "reason": "unsupported"} for key in trials}
    if not pending:
        return results, 0, digest
    reason = "native_unavailable"
    with battle.stage_fixed_gamemaster(staged, prefix="pokemoniv-construction-") as path:
        message = json.dumps(dict(gamemasterPath=str(path), expectedSha256=digest,
            seed=paired.SEED, rulesetId=battle.RULESET, cards=prepared, trials=list(pending.values())),
            ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
        if len(message) > 131072 or len(prepared) > 64:
            raise ValueError("3対3の入力上限を超えました")
        try:
            result = subprocess.run(["node", str(paired.WORKER), "--construction"], input=message,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=paired.ROOT,
                timeout=paired.MAX_RUN_SECONDS, check=True,
                env=child_environment({"PVP_PVPOKE_SOURCE": str(paired.ROOT / "vendor" / "pvpoke")}))
            if len(result.stdout) > MAX_BYTES:
                raise ValueError("Native response too large")
            rows = json.loads(result.stdout)
            if (not isinstance(rows, list) or len(rows) != len(pending) or
                    any(not isinstance(r, dict) or r.get("index") != i or
                        (r.get("status"), r.get("outcome")) not in (
                            ("completed", WIN), ("completed", LOSS), ("completed", DRAW),
                            ("uncomputed", None)) for i, r in enumerate(rows))):
                raise ValueError("Unexpected Native result")
            results.update(zip(pending, rows))
            return results, len(pending), digest
        except subprocess.TimeoutExpired:
            reason = "time_budget"
        except (OSError, subprocess.CalledProcessError, ValueError):
            pass
    results.update({key: {"status": "uncomputed", "reason": reason} for key in pending})
    return results, len(pending), digest


def tally(rows):
    codes = Counter(r.get("outcome") if r["status"] == "completed" else r.get("reason") for r in rows)
    completed = codes[WIN]+codes[LOSS]+codes[DRAW]
    return dict(requested=len(rows), completed=completed, wins=codes[WIN], losses=codes[LOSS],
                draws=codes[DRAW], timeouts=codes["timeout"], uncomputed=len(rows)-completed,
                other_uncomputed=len(rows)-completed-codes["timeout"])


def _evidence(row):
    """Only public facts plus the player's own resources; never expose a CPU prompt."""
    facts = dict(row.get("evidence") or {})
    for name in ("first_ko", "first_replacement", "first_voluntary_switch"):
        transition = row.get(name)
        if not transition:
            continue
        after = transition["after"]
        side = after["own"]
        member = side["slots"][side["active_slot"]]
        facts[name] = {"turn": after["turn"], "elapsed_ms": after["elapsed_ms"],
                       "own": member, "shields": side["shields"], "clock": side["switch_clock_ms"],
                       "opponent": after["opponent"],
                       "events": transition.get("events") or [transition["event"]]}
    if row.get("alternate_action"):
        facts["decision"] = row["alternate_action"]
    if row.get("own"):
        facts["end"] = {"shields": row["own"]["shields"],
                        "hp": sum(p["hp"] for p in row["own"]["slots"])}
    return facts


def _paired(before, after):
    if len(before) != len(after):
        empty = tally([])
        return dict(total=len(before), common=0, before=empty, after=empty, dropped=len(before),
                    uncomputed_to_loss=0, regressed=0, win_gain=0, loss_gain=0, rescued=0, lost=0)
    common = [(a, b) for a, b in zip(before, after) if a["status"] == b["status"] == "completed"]
    before_count = tally([a for a, _ in common])
    after_count = tally([b for _, b in common])
    flips = Counter((a["outcome"], b["outcome"]) for a, b in common)
    dropped = sum(a["status"] == "completed" and b["status"] != "completed"
                  for a, b in zip(before, after))
    uncomputed_to_loss = sum(
        a["status"] != "completed" and b["status"] == "completed" and b["outcome"] == LOSS
        for a, b in zip(before, after))
    regressed = flips[WIN, LOSS] + flips[WIN, DRAW] + flips[DRAW, LOSS]
    return dict(total=len(before), common=len(common), before=before_count, after=after_count,
                dropped=dropped, uncomputed_to_loss=uncomputed_to_loss, regressed=regressed,
                win_gain=after_count["wins"]-before_count["wins"],
                loss_gain=after_count["losses"]-before_count["losses"],
                rescued=flips[LOSS, WIN], lost=flips[WIN, LOSS])


def rank(plans, trials):
    """Compare like for like. An uncomputed challenger cannot hide a prior loss."""
    def fixed(p):
        return [trials[t["cell"]] for t in p["runs"] if t["kind"] == "fixed"]

    def key(i):
        delta = plans[i]["paired"]
        return (-delta["win_gain"], delta["loss_gain"], delta["regressed"], delta["lost"], i)

    baseline = fixed(plans[0])
    verified = []
    for i, plan in enumerate(plans):
        common = plan["paired"] = _paired(baseline, fixed(plan))
        if i == 0:
            continue
        if plan.get("current_reference_only"):
            plan["decision"] = "current_reference"
        elif plan.get("history_hypothesis_only"):
            plan["decision"] = "history_hypothesis"
        elif common["dropped"] or not common["common"] or common["common"] * 2 < len(baseline):
            plan["decision"] = "incomplete"
        elif plan.get("lost_answers") or plan.get("missing"):
            plan["decision"] = "static_risk"
        elif (common["win_gain"] > 0 and common["loss_gain"] <= 0
              and not common["regressed"] and not common["uncomputed_to_loss"]):
            plan["decision"] = "more_matched_wins"
            verified.append(i)
        else:
            plan["decision"] = "no_dominance"
    plans[0]["decision"] = "baseline"
    return [*sorted(verified, key=key), 0, *(i for i in range(1, len(plans)) if i not in verified)]


def _best(runs, cells):
    # A single order and policy is kept across all hypothetical opposing
    # selections. Do not choose a different lineup after observing a hidden lead.
    grouped = {}
    for r in runs:
        if r["kind"] == "explore":
            grouped.setdefault((tuple(r["slots"]), r["self"]), []).append(cells[r["cell"]])
    best = None
    for (slots, policy), rows in grouped.items():
        counts = tally(rows)
        if counts["uncomputed"]:
            continue
        key = (counts["wins"], -counts["losses"])
        if best is None or key > best[0]:
            best = key, dict(slots=list(slots), policy=policy, counts=counts)
    return best[1] if best else None


def evaluate(plans, cards, opponents, matrix, master, options, *, extra_cases=()):
    """Fixed slot substitution is the only ranking signal. Optimized lines are separate."""
    order, tendency, evidence, more = settings(options)
    if len(opponents) < 3 or len(set(opponents)) < 3 or max(order) >= len(opponents):
        return {"status": "insufficient_opponents"}
    groups = [tuple(opponents[i] for i in order)]
    rest = [x for x in opponents if x not in groups[0]]
    if len(rest) >= 3:
        groups.append(tuple(rest[:3]))
    elif len(opponents) >= 3:
        groups.append((*groups[0][1:], groups[0][0]))
    # Two disjoint trios alone confound the opponent's lead and backline.
    # Cross the two groups in both directions. Give all six possible leads a
    # turn; the additional comparisons are vetoes as well as win evidence.
    if len(rest) >= 3:
        a, b = groups
        groups.extend([(a[1], b[0], b[2]), (b[1], a[0], a[2]),
                       (a[2], b[2], a[1]), (b[2], a[0], b[1])])
    alternatives = list(dict.fromkeys(tuple(k) for k in extra_cases if len(k) == 3 and tuple(k) not in groups))
    groups.extend(alternatives[:2])
    # Every block has two own orders for each candidate. Reserve a uniform
    # budget so incomplete comparisons do not favour the earlier candidates.
    common = list(range(len(groups)))
    primary = [0, 1]
    fixed_pairs = [("standard", "standard", common), ("hold", "standard", primary),
                   ("farm", tendency, primary)]
    explore_pairs = [("standard", "standard", primary), ("hold", "standard", primary)]
    remaining = MAX_TRIALS // (2*len(plans)) - len(common) - 8
    if more:
        for intent in ("catch", "stay", "sacrifice"):
            if remaining >= 2:
                explore_pairs.append((intent, "standard", primary))
                remaining -= 2
    if remaining >= 2 and len(groups) >= 4:
        fixed_pairs.append(("stay", tendency, [2, 3]))
    rows = [dict(p, runs=[]) for p in plans]
    selections = []
    for plan in rows:
        selected, proof = search.orders(plan["roster"], opponents, matrix, exclude=FIXED)
        plan["selection"] = proof
        selections.append(selected)
    refs = {}
    for kind, policy_pairs in (("fixed", fixed_pairs), ("explore", explore_pairs)):
        for self_policy, foe_policy, cases in policy_pairs:
            for slot_index in range(2):
                for case in cases:
                    group = groups[case]
                    for i, plan in enumerate(rows):
                        choices = FIXED if kind == "fixed" else selections[i]
                        if slot_index >= len(choices):
                            continue
                        slots = choices[slot_index]
                        own = tuple(plan["roster"][j] for j in slots)
                        key = (own, group, self_policy, foe_policy)
                        ref = refs.setdefault(key, len(refs))
                        plan["runs"].append({"kind": kind, "case": case, "slots": list(slots),
                            "self": self_policy, "foe": foe_policy, "cell": ref})
    started = time.monotonic()
    results, executed, digest = _native(refs, cards, master)
    cells = []
    for key in refs:
        value = results[key]
        cells.append({k: value[k] for k in ("status", "reason", "outcome", "turns", "decisions",
                                             "elapsed_ms") if k in value} | {"facts": _evidence(value)})
    requested = sum(len(p["runs"]) for p in rows)
    for plan in rows:
        plan["counts"] = tally([cells[r["cell"]] for r in plan["runs"] if r["kind"] == "fixed"])
        plan["best"] = _best(plan["runs"], cells)
    ranking = rank(rows, cells)
    return dict(status="evaluated", ranking=ranking, recommended=ranking[0], plans=rows,
        cases=[list(x) for x in groups], cells=cells, counts=tally(cells),
        opponent_order=order, tendency=tendency, evidence=evidence, seed=paired.SEED,
        hypotheses_used=min(len(alternatives), 2), hypotheses_omitted=max(len(alternatives)-2, 0),
        ruleset=battle.RULESET, game_data=digest, engine=engine_revision(),
        requested=requested, reused=requested-len(refs), executed=executed, limit=MAX_TRIALS,
        seconds=round(time.monotonic()-started, 3))
