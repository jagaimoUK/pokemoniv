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
# The role/practice API retains its 192-cell contract. Construction separately
# caps *unique* cells, reuses screening cells and shares one elapsed deadline.
CONSTRUCTION_LIMIT = 1320
CONSTRUCTION_SECONDS = 30
BATTLE_CLOCK_MS = 270_000  # Construction clock in pvpoke_party_native.js
SCREEN_LIMIT = 144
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


def _run_stage(path, digest, prepared, trials, seconds, *, seed=paired.SEED):
    message = json.dumps(dict(gamemasterPath=str(path), expectedSha256=digest,
        seed=seed, rulesetId=battle.RULESET, cards=prepared, trials=trials,
        budgetMs=min(12000, max(1, int((seconds - 0.6) * 1000)))),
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


def _native(trials, cards, master, *, deadline=None, cache=None, on_progress=None,
            cancelled=lambda: False, on_final=None, construction=False):
    """Evaluate missing cells in bounded stages, preserving deterministic results."""
    ceiling = CONSTRUCTION_LIMIT if construction else MAX_TRIALS
    if not 1 <= len(trials) <= ceiling:
        raise ValueError("3対3の比較予算を超えました")
    staged = battle.quick_gamemaster_bytes(master)
    digest = sha256(staged).hexdigest()
    revision = engine_revision()
    worker_digest = sha256(paired.WORKER.read_bytes() +
        paired.WORKER.with_name("pvpoke_party_cpu.js").read_bytes() +
        paired.WORKER.with_name("pvpoke_party_native.js").read_bytes() +
        paired.WORKER.with_name("pvpoke_switch_catch_observer.js").read_bytes()).hexdigest()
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
    cached = {}
    if cache:
        # Preserve compatibility with SQLite builds limited to 999 parameters.
        fingerprints = list(keys.values())
        for start in range(0,len(fingerprints),512):
            cached.update(cache.quality_results(fingerprints[start:start+512]))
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
    # Amortize startup and master parsing on large construction runs.
    # Preserve the smaller role/practice batch and per-row streaming.
    stage_size = 96 if construction else STAGE_TRIALS
    with battle.stage_fixed_gamemaster(staged, prefix="pokemoniv-construction-") as path:
        for offset in range(0, len(pending), stage_size):
            seconds = deadline - time.monotonic()
            if cancelled() or seconds < 1.0:
                break
            stage = pending[offset:offset + stage_size]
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
            # A killed worker may never have begun the unreported suffix.
            # Count only confirmed attempts, including a clock finish and a
            # partial time-budget result that recorded decisions.
            executed += sum(row.get("reason") not in RETRYABLE or row.get("decisions", 0) > 0
                            for row in rows)
            stage_reasons = {row.get("reason") for row in rows}
            if stage_reasons & {"time_budget", "worker_timeout"}:
                break
            if stage_reasons == {"native_unavailable"}:
                final_reason = "native_unavailable"
                break
            if on_progress and offset + stage_size < len(pending):
                on_progress(results.copy(), executed, reused, digest, revision)
    for key in pending:
        if results[key].get("reason") == "pending":
            results[key] = {"status": "uncomputed", "reason": final_reason, "not_submitted": True}
    return finish()


def _dispatch_counts(rows):
    """Separate untouched batches from submitted jobs without a result."""
    counts = Counter("not_submitted" if row.get("not_submitted") else "execution_unknown"
                     for row in rows if row.get("not_submitted") or
                     (row.get("reason") in ("worker_timeout","native_unavailable")
                      and not row.get("decisions")))
    return dict(not_submitted=counts["not_submitted"], execution_unknown=counts["execution_unknown"])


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
        if "estimated_energy" in transition:
            facts[name]["opponent_estimate"] = transition["estimated_energy"]
            facts[name]["bench"] = sorted((p for i,p in enumerate(side["slots"])
                if i != side["active_slot"] and p["hp"]>0), key=lambda p:p["species"])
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
    # Pointwise bounds for the win difference, with no missing-at-random
    # assumption. A reused cell is one variable, not two independent unknowns.
    def wins(row, upper):
        return int(row["outcome"] == WIN) if row["status"] == "completed" else upper

    def bound(upper):
        return sum(wins(b, upper)-wins(a, 1-upper) for a, b in zip(before, after) if a is not b)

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
                lower=bound(0), upper=bound(1), before_all=tally(before), after_all=tally(after),
                dropped=dropped, uncomputed_to_loss=uncomputed_to_loss, regressed=regressed,
                win_gain=after_count["wins"]-before_count["wins"],
                loss_gain=after_count["losses"]-before_count["losses"],
                rescued=flips[LOSS, WIN], lost=flips[WIN, LOSS])


def _interrupted(plans, cells):
    # A cached plan may have finished before a competing plan was started.
    # A retry must finish the entire mandatory comparison before promotion.
    return any(r["kind"] != "optional" and
               cells[r["cell"]].get("reason") in (*RETRYABLE,"pending")
               for p in plans for r in p["runs"])


def rank(plans, trials, *, cards=None):
    """Compare like for like. An uncomputed challenger cannot hide a prior loss."""
    def fixed(p):
        return [trials[t["cell"]] for t in p["runs"] if t["kind"] == "fixed"]

    def rotation(p):
        return [trials[t["cell"]] for t in p["runs"] if t["kind"]=="rotation"]

    def protected(p):
        return [trials[t["cell"]] for t in p["runs"]
                if t["kind"] in ("fixed","rotation") and (t.get("self")=="stay" or t.get("protected"))]

    def key(i):
        delta, roles = plans[i]["paired"], plans[i]["rotation"]
        # Prefer support across both distributions; don't add overlapping
        # observations as if they were independent games.
        return (-min(delta["lower"], roles["lower"]), -roles["lower"],
                -(plans[i].get("validated") or {}).get("lower",0),
                delta["regressed"] + roles["regressed"],
                -delta["lower"], -delta["win_gain"], delta["loss_gain"],
                -plans[i].get("robust_wins", 0),
                plans[i]["followup"].get("worse",0), -plans[i]["followup"].get("better",0),
                tuple(sorted(search.stable_card((cards or {}).get(x,{}),x)
                             for x in plans[i].get("roster", ()))), i)

    baseline = fixed(plans[0])
    interrupted = _interrupted(plans, trials)
    verified = []
    for i, plan in enumerate(plans):
        common = plan["paired"] = _paired(baseline, fixed(plan))
        roles = plan["rotation"] = _paired(rotation(plans[0]),rotation(plan))
        plan["followup"] = dict(Counter(_followup(a,b) for a,b in zip(baseline,fixed(plan))))
        if i == 0:
            continue
        verified_line = plan.get("validated")
        strict = not (common["regressed"] or roles["regressed"]
                      or (verified_line or {}).get("regressed"))
        # Never smooth a specific observed loss, a variant regression or
        # a lost tactical line in the forced-stay comparison into an average.
        adverse = _paired(protected(plans[0]),protected(plan))["regressed"]
        if plan.get("current_reference_only"):
            plan["decision"] = "current_reference"
        elif plan.get("history_hypothesis_only"):
            plan["decision"] = "history_hypothesis"
        elif common["dropped"] or not common["common"] or common["common"] * 2 < len(baseline):
            plan["decision"] = "incomplete"
        elif plan.get("lost_answers") or plan.get("missing"):
            plan["decision"] = "static_risk"
        elif roles["total"] and (roles["dropped"] or roles["common"]*2 < roles["total"] or
                plan.get("pending_rotation") or plans[0].get("pending_rotation")):
            plan["decision"] = "incomplete"
        elif common["win_gain"] > 0 and common["lower"] <= 0:
            plan["decision"] = "uncertain"
        elif (common["lower"] > 0 and common["loss_gain"] <= 0
              and not common["uncomputed_to_loss"] and not roles["uncomputed_to_loss"]
              and roles["lower"] >= 0 and not adverse
              and (strict or (roles["lower"] > 0 and verified_line))):
            if interrupted or ("validated" in plan and (not verified_line or not verified_line["common"])):
                plan["decision"] = "incomplete"
            elif verified_line and (verified_line["lower"] < 0
                    or verified_line["dropped"] or verified_line["uncomputed_to_loss"]):
                plan["decision"] = "selection_risk"
            else:
                plan["decision"] = "more_matched_wins" if strict else "balanced_tradeoff"
                verified.append(i)
        else:
            plan["decision"] = "no_dominance"
    plans[0]["decision"] = "baseline"
    return [*sorted(verified, key=key), 0, *(i for i in range(1, len(plans)) if i not in verified)]


def _axes(base, cards):
    # Canonicalize the *reference* once. An exchange inherits the original
    # slot's job, even when its species, moves or IV would sort differently.
    order = sorted(range(6), key=lambda i: (cards.get(base[i], {}).get("species", ""), base[i]))
    return [tuple(order[j] for j in pick) for pick in (*FIXED, (1, 3, 5), (4, 2, 0))]


def _opposing(opponents, order):
    a = tuple(opponents[i] for i in order)
    rest = [x for x in opponents if x not in a]
    if len(rest) < 3:
        # Include the fourth/fifth member even if the preview is incomplete.
        ring = [*a, *rest]
        return [tuple((ring + ring)[i:i+3]) for i in range(len(ring))]
    b = tuple(rest[:3])
    return [a, b, (a[1], b[0], b[2]), (b[1], a[0], a[2]),
            (a[2], b[2], a[1]), (b[2], a[0], b[1])]


def screen(plans, frontier, cards, opponents, master, options, *, cache, deadline, cancelled,
           matrix=None):
    """Spend only complete paired blocks. Keep specialists and verify the
    screening winners on the independent mixed orders in the main pass."""
    if len(frontier) <= len(plans):
        return plans, {}
    order, tendency, evidence, _ = settings(options)
    if len(set(opponents)) < 3 or max(order) >= len(opponents):
        return plans, {}
    axes = _axes(plans[0]["roster"], cards)[:2]
    groups = _opposing(opponents, order)
    # A known lost answer vetoes promotion in the full comparison. Only
    # skip it here when *all* six alternatives are measured for that shield
    # pair. A missing rating is not evidence of a hole.
    protected = [(q, sh) for q in opponents for sh in core.ALL_SHIELDS
                 if matrix and any((core.lookup(matrix, x, q, sh) or 0) > 500
                                   for x in plans[0]["roster"])]

    def loses_answer(candidate):
        return any(all((v := core.lookup(matrix, x, q, sh)) is not None and v <= 500
                       for x in candidate["roster"]) for q, sh in protected)

    # The planner puts the reference first and alternates changed slots.
    # Charge the budget only for viable trios. Opposing leads alternate
    # between the first and second three, so add them in whole pairs.
    candidates = [p for p in frontier if not loses_answer(p)]
    trios = len({tuple(p["roster"][j] for j in slots) for p in candidates for slots in axes})
    # For a short preview, later orders belong to validation.
    width = 2 if len(groups) < 6 else 2 * max(1, SCREEN_LIMIT // (2 * trios))
    groups = groups[:width]
    # Only deepen a complete six-lead screen. Spend the released space
    # on whole rounds of the same fixed policy pairs for every contender.
    # Mixed trios, rotations, and lineup validation stay in the main pass.
    full = bool(matrix) and len(groups) == 6
    probes = [(group, "standard", "standard") for group in groups]
    if full and len(candidates) > len(plans):
        rounds = [(groups[2:4], "stay", tendency), (groups[:2], "hold", "standard"),
                  (groups[:2], "farm", tendency)]
        rounds.extend((groups[:2], "standard", foe) for foe in dict.fromkeys((tendency, "catch"))
                      if foe != "standard")
        for cases, policy, foe in rounds:
            if (len(probes) + len(cases)) * trios > SCREEN_LIMIT:
                break
            probes.extend((group, policy, foe) for group in cases)
    keys, indexed = {}, []
    for candidate in candidates:
        roster = candidate["roster"]
        block = [(tuple(roster[j] for j in slots), group, policy, foe)
                 for slots in axes for group, policy, foe in probes]
        if len(set(keys).union(block)) > SCREEN_LIMIT:
            # Do not skip a two-trio exchange to admit a cheaper later one.
            break
        keys.update(dict.fromkeys(block))
        indexed.append((candidate, block))
    if not indexed:
        return plans, {}
    results, executed, cached, _, _ = _native(keys, cards, master, cache=cache,
        deadline=deadline, cancelled=cancelled)
    counts = tally(list(results.values()))
    stats = dict(teams=len(indexed), opposing_orders=len(groups), unique=len(keys), counts=counts, executed=executed,
                 cached=cached, omitted=len(frontier)-len(indexed), limit=SCREEN_LIMIT,
                 known_answer_losses=len(frontier)-len(candidates), fixed_per_team=len(axes)*len(probes))
    stats["retryable"] = sum(row.get("reason") in RETRYABLE for row in results.values())
    stats.update(_dispatch_counts(results.values()))
    if stats["retryable"]:
        # A partial stage must not favour an early candidate.
        return plans, stats
    baseline = [results[k] for k in indexed[0][1]]
    guarded = [i for i, (_, group, policy, _) in enumerate(indexed[0][1])
               if policy == "stay" or (evidence == "observed" and group == groups[0])]
    guarded_base = [baseline[i] for i in guarded]

    def merit(pair):
        candidate, block = pair
        adverse = _paired(guarded_base, [results[block[i]] for i in guarded])["regressed"] if guarded else 0
        diff = _paired(baseline, [results[k] for k in block])
        return (bool(adverse), diff["dropped"],
                -diff["lower"], diff["regressed"], diff["loss_gain"],
                -diff["common"], tuple(sorted(search.stable_card(cards.get(x,{}),x) for x in candidate["roster"])))

    ranked = sorted(((merit(pair), pair[0]) for pair in indexed[1:]), key=lambda x: x[0])
    regressed = {frozenset(p["roster"]) for (adverse, *_), p in ranked if adverse}
    viable_seeds = [p for p in plans[1:] if not loses_answer(p) and frozenset(p["roster"]) not in regressed]
    # A full screen can replace the static seed. Keep reserved inventory
    # and damage boundary seats, even if they only serve as comparisons.
    chosen = [plans[0],*(p for p in plans[1:3] if p["reason"] in ("owned_combo","boundary"))]
    if not full and len(chosen)==1 and len(plans)>2 and viable_seeds:
        chosen.append(viable_seeds[0])

    def take(size=None):
        for (adverse, *_), candidate in ranked:
            if adverse:
                break  # Remaining candidates all lost a protected comparison.
            if size and sum(x != y for x,y in zip(plans[0]["roster"],candidate["roster"])) != size:
                continue
            if any(set(p["roster"]) == set(candidate["roster"]) for p in chosen):
                continue
            if len(chosen) < len(plans):
                chosen.append(dict(candidate, reason="screened"))
            break
    # A history comparison may already occupy one of the six seats.
    # Leave room for both a single and a double swap if available.
    for _ in range(min(2, len(plans) - len(chosen) - 2)):
        take()
    take(1)
    take(2)
    while len(chosen)<len(plans):
        previous = len(chosen)
        take()
        if len(chosen)==previous:
            break
    # Refill from viable original plans first. Known adverse seeds can
    # still be displayed for comparison if there are too few alternatives.
    for p in [*viable_seeds, *plans[1:]]:
        if len(chosen) < len(plans) and not any(set(p["roster"]) == set(x["roster"]) for x in chosen):
            chosen.append(p)
    stats["introduced"] = sum(p["reason"] == "screened" and
        not any(set(p["roster"]) == set(x["roster"]) for x in plans) for p in chosen)
    return chosen, stats


def _best(runs, cells, *, separate=False):
    """Choose one lineup/policy without seeing validation outcomes."""
    grouped = {}
    for r in runs:
        if r["kind"] == "explore":
            grouped.setdefault((tuple(r["slots"]), r["self"]), {})[r["case"]] = cells[r["cell"]]
    best = None
    for (slots, policy), group in grouped.items():
        split = len(group) if separate else 2
        # IV/move counterfactuals can leave a gap between the first six
        # orders and the two additional panels. Only use explore rows.
        training = list(group.values()) if separate else [group[i] for i in range(split)]
        train = tally(training)
        if any(v.get("reason") in (*RETRYABLE,"pending") for v in group.values()):
            return None
        if train["other_uncomputed"] or not train["completed"]:
            continue
        # Compare the conservative end of each interval. Five known wins
        # plus a clock finish cannot be outranked by six verified losses.
        panels = [tally(training[i:i+6])["wins"] for i in range(0,len(training),6)]
        key = (train["wins"], -train["losses"]-train["timeouts"], min(panels), -train["timeouts"])
        if best is None or key > best[0]:
            check = ({r["case"]:cells[r["cell"]] for r in runs if r["kind"]=="validation"
                      and tuple(r["slots"])==slots and r["self"]==policy} if separate else
                     {k:v for k,v in group.items() if k>=split})
            best = key, dict(slots=list(slots), policy=policy, counts=train,
                             validation=tally(list(check.values())),
                             wins=[k for k,v in check.items() if v.get("outcome")==WIN],
                             losses=[k for k,v in check.items() if v.get("outcome")==LOSS])
    return best[1] if best else None


def _reuse_baseline_selection(rows, cells, *, separate):
    """Keep the incumbent line in contention when all three exact cards remain."""
    base = rows[0]
    best = _best(base["runs"], cells, separate=separate)
    if not best:
        return
    trio = [base["roster"][i] for i in best["slots"]]
    source = [r for r in base["runs"] if r["kind"] == "explore"
              and r["slots"] == best["slots"] and r["self"] == best["policy"]]
    for row in rows[1:]:
        roster = row["roster"]
        if not all(key in roster for key in trio):
            continue
        slots = [roster.index(key) for key in trio]
        if any(r["kind"] == "explore" and r["slots"] == slots and r["self"] == best["policy"]
               for r in row["runs"]):
            continue
        # Every line has the same exploration cases and opposing policies.
        # Alias those cells only, preserving native order and existing tie breaks.
        row["runs"].extend(dict(r, slots=slots) for r in source)


def _followup(a, b):
    """Compare resource vectors only at a comparable first handoff.
    HP of a sacrificed lead cannot outweigh a successful continuation."""
    def features(row):
        f = row.get("facts", {})
        e = f.get("first_replacement")
        if not e or e["own"]["hp"] <= 0 or e["opponent"]["fainted"]:
            return None
        our, their = e["own"], e["opponent"]
        if e.get("opponent_estimate") is None:
            return None
        bench = e.get("bench", [])
        return ((their["species"], our["species"], tuple(our["buffs"]),
                 tuple(p["species"] for p in bench)),
                (our["hp"]/our["max_hp"], our["energy"], e["shields"],
                 -e["clock"], -their["shields"], -their["hp_bucket_5pct"], -e["opponent_estimate"],
                 *(n for p in bench for n in (p["hp"]/p["max_hp"],p["energy"]))))
    if a.get("outcome") is None or a.get("outcome")!=b.get("outcome"):
        return "different"
    left, right = features(a), features(b)
    if not left or not right or left[0]!=right[0]:
        return "incomparable"
    changes = { (y>x)-(y<x) for x,y in zip(left[1],right[1]) } - {0}
    return ("better" if changes=={1} else "worse" if changes=={-1}
            else "tradeoff" if changes else "equal")


def _pressure(runs, cells, variants):
    """Same lineup, one changed decision or preview hypothesis. No post-hoc
    choice of a different lead. Only actual wins on both sides count as robust."""
    index = {(tuple(r["slots"]), r["case"], r["self"], r["foe"]):r for r in runs if r["kind"]=="fixed"}
    pairs = []
    for (slots, case, own, foe), run in index.items():
        if (own, foe)==("standard", "standard") and case not in variants:
            continue
        normal = index.get((slots, case, "standard", foe)) if own!="standard" else None
        if normal:
            foe = "standard"  # opponent policy is held constant for this contrast
        else:
            normal = index.get((slots, variants.get(case,case), "standard", "standard"))
        if not normal:
            continue
        a,b = cells[normal["cell"]], cells[run["cell"]]
        if foe!="standard" and b.get("facts",{}).get("foe_policy_changed") is False:
            continue
        if own!="standard" and not b.get("facts",{}).get("decision"):
            continue
        if not (a["status"]==b["status"]=="completed"):
            outcome = "unknown"
        elif a["outcome"]==WIN:
            outcome = "retained" if b["outcome"]==WIN else "lost"
        else:
            outcome = "rescued" if b["outcome"]==WIN else "other"
        pairs.append(dict(normal=normal["cell"], changed=run["cell"], case=case, slots=list(slots),
                          axis="opponent_variant" if case in variants else
                          "joint" if own!="standard" and foe!="standard" else
                          "opponent" if foe!="standard" else "self", outcome=outcome))
    return pairs


def _lines(runs, cells):
    # One matched opposing order and policy. Include an actual decision only
    # when the intended deviation was available and changed the action.
    baseline = {(tuple(r["slots"]),r["case"],r["foe"]):r
                for r in runs if r["self"]=="standard"}
    lines = []
    seen = set()
    for run in runs:
        if run["self"]=="standard" or run["cell"] in seen:
            continue
        original = baseline.get((tuple(run["slots"]),run["case"],run["foe"]))
        after = cells[run["cell"]]
        if not original or not after.get("facts",{}).get("decision"):
            continue
        before = cells[original["cell"]]
        if not before.get("outcome") or not after.get("outcome"):
            continue
        seen.add(run["cell"])
        a, b = before["outcome"], after["outcome"]
        lines.append(dict(before=original["cell"], after=run["cell"], policy=run["self"],
                          result="rescued" if a!=WIN and b==WIN else "lost" if a==WIN and b!=WIN
                          else "same" if a==b else "changed", followup=_followup(before,after)))
    return lines


def evaluate(plans, cards, opponents, matrix, master, options, *, extra_cases=(),
             cache=None, on_progress=None, cancelled=lambda: False, deadline=None):
    """Compare slot substitutions and separately validate preselected lines."""
    order, tendency, evidence, more = settings(options)
    if len(opponents) < 3 or len(set(opponents)) < 3 or max(order) >= len(opponents):
        return {"status": "insufficient_opponents"}
    groups = _opposing(opponents, order)
    original_count = len(groups)
    separate = original_count == 6
    alternatives = list(dict.fromkeys(tuple(k) for k in extra_cases if len(k) == 3 and tuple(k) not in groups))
    variants = {}
    for alt in alternatives[:2]:
        for i, group in enumerate(groups[:original_count]):
            if sum(x!=y for x,y in zip(group,alt))==1:
                variants[len(groups)] = i
                break
        groups.append(alt)
    rows = [dict(p, runs=[]) for p in plans]
    axes = _axes(rows[0]["roster"], cards)
    selections = []
    for plan in rows:
        selected, proof = search.orders(plan["roster"], opponents, matrix, count=4, cards=cards)
        plan["selection"] = proof
        selections.append(selected)
    refs = {}
    # Interleave candidates inside each condition. Count distinct simulations,
    # never spend a fixed or validation cell on opt-in strategy discovery.
    def block(kind, choices, cases, own_policy, foe_policy):
        batch = []
        for case in cases:
            for i,plan in enumerate(rows):
                for slots in choices[i]:
                    own = tuple(plan["roster"][j] for j in slots)
                    key = (own, groups[case], own_policy, foe_policy)
                    batch.append((plan, case, slots, key))
        if len(set(refs).union(x[-1] for x in batch)) > CONSTRUCTION_LIMIT:
            if kind != "optional":
                raise ValueError("Fixed comparison exceeds bounded construction plan")
            return
        for plan,case,slots,key in batch:
            ref = refs.setdefault(key, len(refs))
            plan["runs"].append(dict(kind=kind, case=case, slots=list(slots),
                                     self=own_policy, foe=foe_policy, cell=ref,
                                     protected=case in variants or (case==0 and evidence=="observed")))

    fixed = [axes[:2]] * len(rows)
    primary = (0,1)
    block("fixed", fixed, range(len(groups)), "standard", "standard")
    block("fixed", fixed, primary, "hold", "standard")
    block("fixed", fixed, primary, "farm", tendency)
    if original_count >= 4:
        block("fixed", fixed, (2,3), "stay", tendency)
    block("fixed", [axes[2:]] * len(rows), primary, "standard", "standard")
    for foe_policy in dict.fromkeys((tendency, "catch")):
        if foe_policy != "standard":
            block("fixed", fixed, primary, "standard", foe_policy)
    fixed_unique = len(refs)
    if separate:
        # Every incumbent is lead, first bench and second bench four
        # times each. Both patterns include all six opposing leads equally.
        canonical = axes[0]+axes[1]
        for offset, pattern in enumerate(((0,1,3),(0,2,4))):
            for lead in range(6):
                slots = tuple(canonical[(lead+j)%6] for j in pattern)
                cases = ((lead+offset)%6, (lead+offset+3)%6)
                block("rotation", [[slots]]*len(rows), cases, "standard", "standard")
    training_blocks = [(range(original_count), "standard")]
    if separate:
        # Balance exposure over the three panels together. Each opposing
        # Pokemon appears nine times, leading once per policy. A single
        # lucky alignment must not serve as the whole sample for a lead.
        enemy = groups[0]+groups[1]
        counter = tendency if tendency not in ("standard","catch") else "save_shield"
        for policy, patterns in (
                (counter, ((0,1,5),(1,2,3),(2,0,3),(3,1,4),(4,0,1),(5,3,4))),
                ("catch", ((0,2,5),(1,2,4),(2,3,5),(3,0,1),(4,0,3),(5,2,4)))):
            start = len(groups)
            groups.extend(tuple(enemy[i] for i in slots) for slots in patterns)
            training_blocks.append((range(start,len(groups)),policy))
    # Recover the cross-stage evidence for the two fixed trios. They are
    # independent choices competing against the static top lineups. These
    # aliases consume no extra simulations or votes in the exchange ranking.
    for policy in ("standard","hold"):
        lineups = ([list(dict.fromkeys([*p,*axes[:2]])) for p in selections]
                   if policy == "standard" else [p[:2] for p in selections])
        for cases,foe in training_blocks:
            block("explore", lineups, cases, policy, foe)
    started = time.monotonic()
    if deadline is None:
        deadline = started + CONSTRUCTION_SECONDS
    requested = sum(len(p["runs"]) for p in rows)

    def report(results, executed, cached, digest, engine, *, running=False):
        cells = [{"facts": {}, **results[key]} for key in refs]
        plans = []
        for row in rows:
            fixed = [cells[r["cell"]] for r in row["runs"] if r["kind"] == "fixed"]
            pressure = _pressure(row["runs"], cells, variants)
            plans.append(dict(row, counts=tally(fixed), best=_best(row["runs"], cells, separate=separate),
                lines=_lines(row["runs"],cells), pressure=pressure, robust_wins=sum(p["outcome"]=="retained" and
                    p["axis"] in ("opponent","opponent_variant") for p in pressure)))
        def validation(plan):
            b = plan["best"]
            if not b:
                return []
            return [cells[r["cell"]] for r in plan["runs"]
                    if r["kind"]==("validation" if separate else "explore") and
                    r["slots"]==b["slots"] and r["self"]==b["policy"] and
                    (separate or r["case"]>=b["counts"]["requested"])]
        reference = validation(plans[0])
        for plan in plans:
            check = validation(plan)
            plan["pending_rotation"] = any(cells[r["cell"]].get("reason") in (*RETRYABLE,"pending")
                for r in plan["runs"] if r["kind"]=="rotation")
            plan["pending_selection"] = any(cells[r["cell"]].get("reason") in (*RETRYABLE,"pending")
                for r in plan["runs"] if r["kind"] in ("explore","validation"))
            plan["validated"] = _paired(reference,check) if reference and check else None
        ranking = rank(plans, cells, cards=cards)
        reasons = Counter(c.get("reason", "unknown") for c in cells if c["status"] != "completed")
        return dict(status="evaluated", running=running, ranking=ranking,
            recommended=0 if running else ranking[0], plans=plans,
            mandatory_incomplete=_interrupted(plans,cells),
            cases=[list(x) for x in groups], cells=cells, counts=tally(cells),
            discovery_cases=sum(len(cases) for cases,_ in training_blocks), fixed_cases=original_count+min(len(alternatives),2),
            reasons=dict(reasons), retryable=sum(reasons[r] for r in RETRYABLE),
            **_dispatch_counts(cells),
            opponent_order=order, tendency=tendency, evidence=evidence, seed=paired.SEED,
            hypotheses_used=min(len(alternatives), 2), hypotheses_omitted=max(len(alternatives)-2, 0),
            ruleset=battle.RULESET, game_data=digest, engine=engine, requested=requested,
            reused=requested-len(refs)+cached, cached=cached, executed=executed, limit=CONSTRUCTION_LIMIT,
            fixed_unique=fixed_unique, policy_version="party-public-v2", battle_clock_ms=BATTLE_CLOCK_MS,
            budget_seconds=CONSTRUCTION_SECONDS, variant_controls=variants,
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
                    or run["self"] not in ("standard", "hold") or tuple(run["slots"]) not in axes[:2]):
                continue
            own, foe, _, _ = keys[run["cell"]]
            case = f"order-{axes.index(tuple(run['slots'])) + 1}-case-{run['case'] + 1}"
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

    outcome = _native(dict(refs), cards, master, cache=cache, deadline=deadline, cancelled=cancelled, construction=True,
                      on_progress=progress if on_progress else None, on_final=compare_final)
    # Freeze one selection per roster before assigning fresh opponents. A
    # second pass only runs those lines (and explicitly requested practice
    # branches), so validation cannot leak back into training or screening.
    results, executed, cached, digest, engine = outcome
    training = [results[k] for k in refs]
    _reuse_baseline_selection(rows, training, separate=separate)
    if separate:
        a,b = groups[:2]
        fresh = [(a[0],b[0],b[2]), (a[1],a[0],b[1]), (a[2],b[0],b[1]),
                 (b[0],a[1],a[2]), (b[1],b[2],a[2]), (b[2],a[0],a[1])]
        for row in rows:
            chosen = _best(row["runs"],training,separate=True)
            if not chosen:
                continue
            slots = chosen["slots"]
            own = tuple(row["roster"][i] for i in slots)
            for j,group in enumerate(fresh):
                foe = ("standard",tendency,"catch")[j%3]
                key = (own,group,chosen["policy"],foe)
                ref = refs.setdefault(key,len(refs))
                row["runs"].append(dict(kind="validation",case=len(groups)+j,slots=slots,
                                        self=chosen["policy"],foe=foe,cell=ref))
        groups.extend(fresh)
    mandatory = len(refs)
    if more:
        for intent in ("catch","stay","sacrifice","save_shield"):
            block("optional", [p[:2] for p in selections], primary, intent, "standard")
    # Keep the last mandatory stage byte-for-byte independent of the
    # optional work, even when the wall deadline interrupts a batch.
    for optional in (False,True):
        remaining = {k:v for k,v in refs.items() if k not in results and (v>=mandatory)==optional}
        if not remaining:
            continue
        extra, n, hits, digest2, engine2 = _native(remaining,cards,master,cache=cache,deadline=deadline,
                                                   cancelled=cancelled,construction=True)
        if (digest2,engine2)!=(digest,engine):
            return {"status":"stale"}
        results.update(extra)
        executed += n
        cached += hits
    requested = sum(len(p["runs"]) for p in rows)
    final = report(results,executed,cached,digest,engine)
    if summary is not None:
        final["policy_comparison"] = summary
    return final
