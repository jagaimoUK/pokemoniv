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
STAGE_TRIALS = 48
WALL_SECONDS = 12
RETRYABLE = ("time_budget", "worker_timeout", "native_unavailable")
CACHEABLE = ("timeout", "decision_budget")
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
    from pvpoke_batch_v2 import valid_charged_pair, charged_move_pool
    sid = card["species"]
    if not valid_charged_pair(card.get("charged1"), card.get("charged2"),
                              charged_move_pool(species.get(sid, {}))):
        return False
    if (card.get("mega_level") or card.get("charged3")
            or is_mega_form(sid) or not battle._is_legal_cpu_species(
                sid, species.get(sid), allow_cramorant=True)
            or battle._unsupported_move(card, moves)):
        return False
    try:
        battle.prepared(battle.prepared_card(card))
    except (ValueError, KeyError):
        return False
    return True


def _run_stage(path, digest, prepared, trials, seconds):
    message = json.dumps(dict(gamemasterPath=str(path), expectedSha256=digest,
        seed=paired.SEED, rulesetId=battle.RULESET, cards=prepared, trials=trials,
        budgetMs=max(1, int((seconds - 0.6) * 1000))),
        ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(message) > 131072 or len(prepared) > 64:
        raise ValueError("3対3の入力上限を超えました")
    try:
        result = subprocess.run(["node", str(paired.WORKER), "--construction-stream"], input=message,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=paired.ROOT,
            timeout=seconds, check=True,
            env=child_environment({"PVP_PVPOKE_SOURCE": str(paired.ROOT / "vendor" / "pvpoke")}))
        raw, reason = result.stdout, "native_unavailable"
    except subprocess.TimeoutExpired as error:
        raw, reason = error.output or b"", "worker_timeout"
    except subprocess.CalledProcessError as error:
        raw, reason = error.output or b"", "native_unavailable"
    except OSError:
        raw, reason = b"", "native_unavailable"
    rows = []
    if len(raw) <= MAX_BYTES:
        # A hard timeout can interrupt the final line; keep the validated prefix.
        for index, line in enumerate(raw.split(b"\n")[:-1][:len(trials)]):
            try:
                row = json.loads(line)
            except (ValueError, UnicodeError):
                break
            if (not isinstance(row, dict) or row.get("index") != index or
                    (row.get("status"), row.get("outcome")) not in (
                        ("completed", WIN), ("completed", LOSS), ("completed", DRAW),
                        ("uncomputed", None))):
                break
            rows.append(row)
    return rows + [{"status": "uncomputed", "reason": reason} for _ in range(len(trials) - len(rows))]


def _native(trials, cards, master, *, deadline=None, cache=None, on_progress=None, cancelled=lambda: False, on_final=None):
    """Evaluate missing cells in bounded stages, preserving deterministic results."""
    if not 1 <= len(trials) <= MAX_TRIALS:
        raise ValueError("3対3の比較予算を超えました")
    staged = battle.quick_gamemaster_bytes(master)
    digest = sha256(staged).hexdigest()
    revision = engine_revision()
    worker_digest = sha256(paired.WORKER.read_bytes()).hexdigest()
    scope = (digest, revision, worker_digest, battle.RULESET, paired.SEED)
    species = {p["speciesId"]: p for p in master["pokemon"]}
    moves = {m["moveId"]: m for m in master["moves"]}
    used = list(dict.fromkeys(k for own, foe, _, _ in trials for k in (*own, *foe)))
    prepared = {k: battle.prepared_card(cards[k]) for k in used if _supported(cards[k], species, moves)}
    results = {}
    keys = {}
    for key in trials:
        own, foe, self_policy, foe_policy = key
        if not all(k in prepared for k in (*own, *foe)):
            results[key] = {"status": "uncomputed", "reason": "unsupported"}
            continue
        payload = (*scope, [prepared[k] for k in own], [prepared[k] for k in foe], self_policy, foe_policy)
        keys[key] = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    cached = cache.quality_results(keys.values()) if cache else {}
    pending = []
    for key, fingerprint in keys.items():
        if fingerprint in cached:
            results[key] = cached[fingerprint]
        else:
            pending.append(key)
            results[key] = {"status": "uncomputed", "reason": "pending"}
    reused = len(keys) - len(pending)
    executed = 0

    def finish():
        if on_final is not None:
            on_final(results, prepared, scope)
        return results, executed, reused, digest, revision

    if not pending:
        return finish()
    if on_progress:
        on_progress(results.copy(), executed, reused, digest, revision)
    if deadline is None:
        deadline = time.monotonic() + WALL_SECONDS
    final_reason = "time_budget"
    with battle.stage_fixed_gamemaster(staged, prefix="pokemoniv-construction-") as path:
        for offset in range(0, len(pending), STAGE_TRIALS):
            seconds = deadline - time.monotonic()
            if cancelled() or seconds < 1.0:
                break
            stage = pending[offset:offset + STAGE_TRIALS]
            used_here = list(dict.fromkeys(k for own, foe, _, _ in stage for k in (*own, *foe)))
            index = {k: i for i, k in enumerate(used_here)}
            inputs = [[[index[k] for k in own], [index[k] for k in foe], self_policy, foe_policy]
                      for own, foe, self_policy, foe_policy in stage]
            rows = _run_stage(path, digest, [prepared[k] for k in used_here], inputs, seconds)
            updates = {}
            for key, row in zip(stage, rows):
                value = {k: row[k] for k in ("status", "reason", "outcome", "turns", "decisions",
                                              "elapsed_ms") if k in row}
                value["facts"] = _evidence(row)
                if isinstance(key[2], tuple):
                    value["role_trace"] = row.get("role_trace", {})
                results[key] = value
                if value["status"] == "completed" or value.get("reason") in CACHEABLE:
                    updates[keys[key]] = value
            if cache:
                cache.save_quality_results(updates)
            executed += sum(row.get("reason") != "time_budget" or row.get("decisions", 0) > 0
                            for row in rows)
            stage_reasons = {row.get("reason") for row in rows}
            if stage_reasons & {"time_budget", "worker_timeout"}:
                break
            if stage_reasons == {"native_unavailable"}:
                final_reason = "native_unavailable"
                break
            if on_progress and offset + STAGE_TRIALS < len(pending):
                on_progress(results.copy(), executed, reused, digest, revision)
    for key in pending:
        if results[key].get("reason") == "pending":
            results[key] = {"status": "uncomputed", "reason": final_reason}
    return finish()


def evaluate_policy_pair(cases, cards, master, *, left, right, foe_policy, cache=None,
                         cancelled=lambda: False):
    """Internal comparison only. No extra compute beyond the normal native budget."""
    from pvpoke_dynamic_policy_provenance import compare_native

    if (type(cases) is not dict or not 1 <= len(cases) <= MAX_TRIALS // 2
            or any(p not in INTENTS for p in (left, right, foe_policy)) or left == right):
        raise ValueError("Invalid policy-pair plan or comparison budget")
    plan = cases.copy()
    for case, pair in plan.items():
        if (not isinstance(case, str) or not case or type(pair) is not tuple or len(pair) != 2
                or any(type(team) is not tuple or len(team) != 3
                       or any(not isinstance(k, str) or k not in cards for k in team)
                       or len(set(team)) != 3 for team in pair)):
            raise ValueError("Expected two valid ordered three-card rosters")
    if len(set(plan.values())) != len(plan):
        raise ValueError("Duplicate native scenario")
    if len({k for pair in plan.values() for team in pair for k in team}) > 64:
        raise ValueError("Native prepared-card budget exceeded")
    trials = [(own, foe, policy, foe_policy) for own, foe in plan.values()
              for policy in (left, right)]
    summary = None

    def compare(results, prepared, scope):
        nonlocal summary
        summary = compare_native(plan, results, prepared, scope, left=left, right=right,
                                 foe_policy=foe_policy)

    _native(trials, cards, master, cache=cache, cancelled=cancelled, on_final=compare)
    return summary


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


def evaluate(plans, cards, opponents, matrix, master, options, *, extra_cases=(),
             cache=None, on_progress=None, cancelled=lambda: False):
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
    requested = sum(len(p["runs"]) for p in rows)

    def report(results, executed, cached, digest, engine, *, running=False):
        cells = [{"facts": {}, **results[key]} for key in refs]
        plans = []
        for row in rows:
            fixed = [cells[r["cell"]] for r in row["runs"] if r["kind"] == "fixed"]
            plans.append(dict(row, counts=tally(fixed), best=_best(row["runs"], cells)))
        ranking = rank(plans, cells)
        reasons = Counter(c.get("reason", "unknown") for c in cells if c["status"] != "completed")
        return dict(status="evaluated", running=running, ranking=ranking,
            recommended=0 if running else ranking[0], plans=plans,
            cases=[list(x) for x in groups], cells=cells, counts=tally(cells),
            reasons=dict(reasons), retryable=sum(reasons[r] for r in RETRYABLE),
            opponent_order=order, tendency=tendency, evidence=evidence, seed=paired.SEED,
            hypotheses_used=min(len(alternatives), 2), hypotheses_omitted=max(len(alternatives)-2, 0),
            ruleset=battle.RULESET, game_data=digest, engine=engine, requested=requested,
            reused=requested-len(refs)+cached, cached=cached, executed=executed, limit=MAX_TRIALS,
            seconds=round(time.monotonic()-started, 3))

    def progress(*args):
        on_progress(report(*args, running=True))

    summary = None

    def compare_final(results, prepared, scope):
        from pvpoke_dynamic_policy_provenance import compare_native

        nonlocal summary
        # Compare only already-planned baseline fixed orders, holding the
        # opponent policy fixed. Optimized orders and challenger plans must
        # not silently contribute, even if they share a deduplicated cell.
        keys = tuple(refs)
        by_scenario = {}
        for run in rows[0]["runs"]:
            if (run["kind"] != "fixed" or run["foe"] != "standard"
                    or run["self"] not in ("standard", "hold")):
                continue
            own, foe, _, _ = keys[run["cell"]]
            case = f"order-{FIXED.index(tuple(run['slots'])) + 1}-case-{run['case'] + 1}"
            by_scenario.setdefault((case, own, foe), set()).add(run["self"])
        planned = {case: (own, foe) for (case, own, foe), policies in by_scenario.items()
                   if policies == {"standard", "hold"}}
        if not planned:
            return
        subset = {key: results[key] for own, foe in planned.values()
                  for policy in ("standard", "hold")
                  if (key := (own, foe, policy, "standard")) in results}
        try:
            summary = compare_native(planned, subset, prepared, scope,
                                     left="standard", right="hold", foe_policy="standard")
        except (TypeError, ValueError):
            # A duplicate normalization or invalid provenance cannot make
            # the existing report fail or change its recommendation.
            return

    outcome = _native(refs, cards, master, cache=cache, cancelled=cancelled,
                      on_progress=progress if on_progress else None, on_final=compare_final)
    final = report(*outcome)
    if summary is not None:
        final["policy_comparison"] = summary
    return final
