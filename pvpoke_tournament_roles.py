"""Private, post-game selection hypotheses. No mutation of evidence or AI report."""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from itertools import permutations
import json
import re
import secrets
import threading
import time

import pvpoke_party_core as core
import pvpoke_party_dynamic as dynamic
import pvpoke_team_battle as battle
from pvpoke_batch_v2 import canonical_export_species
from pvpoke_direct_backend import DirectMatrixClient, DirectMatrixError
from pvpoke_tournament_cp_evidence import _opponent_builds
from pvpoke_tournament_versions import catalog_version, revisions

VERSION = "roles-gl-v2"
MOVE_KEYS = ("species", *battle.MOVE_FIELDS)
_LOCK = threading.Lock()
_OPENINGS = {}
_OPENING_TTL = 600
_MAX_COMPARISONS = 128
_MAX_PER_SCOPE = 32
_REVIEWS = {}
_SHIELDS = (2, 2)


def _review_key(scope, ref, payload):
    if not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9_-]{64}", ref):
        raise battle.BattleRequestError(400, "Invalid review reference")
    # Gateway checked the current owner-scoped ref and the recorded picks.
    inputs = [payload[k] for k in ("ruleset", "own", "enemy", "side", "base", "observed", "lead")]
    return scope, ref, sha256(json.dumps(inputs, sort_keys=True).encode()).digest()


def _review_version(master, game_data):
    seed, engine = dynamic.paired.SEED, dynamic.engine_revision()
    return (VERSION, battle.RULESET, _SHIELDS, seed,
            tuple(game_data["cpms"]), catalog_version(game_data["catalog"]),
            revisions(engine, seed, battle.RULESET)["roles_revision"], engine,
            sha256(battle.quick_gamemaster_bytes(master)).hexdigest())


def _remember_review(key, result, side, version):
    # Only an opaque receipt and the requested role indices may leave this
    # process for reconnect. Never cache practice capabilities or replay data.
    info = result["info"]
    if (not info.get("completed") or info.get("seed") != version[3] or
            info.get("engine") != version[-2][:12] or info.get("data") != version[-1][:12]):
        return
    rows = [dict(plan=r["plan"], mode=r["mode"], kind=r["kind"],
                 paired=dict(common=r["paired"]["common"]),
                 cells=[{k:c[k] for k in ("status","outcome","reason","turns") if k in c}
                        for c in r["cells"]]) for r in result["rows"]]
    value = dict(info=info, cases=result["cases"], rows=rows, side=side)
    with _LOCK:
        now = time.monotonic()
        for old in [k for k,v in _REVIEWS.items() if v[0] <= now]:
            del _REVIEWS[old]
        if key not in _REVIEWS and (len(_REVIEWS) >= _MAX_COMPARISONS or
                sum(k[0] == key[0] for k in _REVIEWS) >= _MAX_PER_SCOPE):
            return
        ticket = secrets.token_urlsafe(24)
        _REVIEWS[key] = now + _OPENING_TTL, version, value, ticket
        result["review_ticket"] = ticket


def _read_reviews(scope, payload, master, game_data):
    refs = payload["review_refs"]
    plans = payload.get("plans")
    if (set(payload) != {"review_refs", "own", "enemy", "ruleset", "shields", "plans"}
            or not isinstance(refs, list) or not 1 <= len(refs) <= 3
            or not isinstance(plans, list) or len(plans) != len(refs)
            or any(type(p) is not dict or set(p) != {"side","base","observed","lead","ticket"} for p in plans)
            or payload["ruleset"] != battle.RULESET or payload["shields"] != list(_SHIELDS)):
        raise battle.BattleRequestError(409, "Changed review conditions")
    keys = [_review_key(scope, ref, {**payload, **p}) for ref,p in zip(refs,plans)]
    version = _review_version(master, game_data)
    with _LOCK:
        now = time.monotonic()
        return {"reviews":[item[2] if (item := _REVIEWS.get(key)) and
                           item[0] > now and item[1] == version and item[3] == plan["ticket"]
                           else None for key,plan in zip(keys,plans)]}


@dataclass
class _Comparison:
    expires: float
    digest: str
    revision: str
    cards: dict
    openings: dict


def _packet(ref, own, enemy, cards):
    # A browser transfer never carries IVs, level, or seed.
    def public(ids):
        return [{k: cards[i][k] for k in MOVE_KEYS} for i in ids]
    return dict(quick_three=True, own_members=public(own), opponent_members=public(enemy),
                role_ref=ref)


def _pin(scope, completed, cards, digest, revision):
    """Reserve one slot per comparison. Never evict another live comparison."""
    if not completed:
        return False
    batch = secrets.token_urlsafe(24)
    openings = {}
    prepared = {k: battle.prepared_card(c) for k, c in cards.items()}
    for cell, own, enemy, plan in completed:
        # Keep otherwise identical visible teams (CP variants, swaps) distinct.
        token = secrets.token_urlsafe(16)
        openings[token] = own, enemy, plan
        cell["practice"] = _packet(batch+"."+token, own, enemy, prepared)
    with _LOCK:
        now = time.monotonic()
        for key in [key for key, item in _OPENINGS.items() if now >= item.expires]:
            del _OPENINGS[key]
        if (len(_OPENINGS) >= _MAX_COMPARISONS or
                sum(owner == scope for owner, _ in _OPENINGS) >= _MAX_PER_SCOPE):
            for cell, *_ in completed:
                del cell["practice"]
            return False
        _OPENINGS[scope, batch] = _Comparison(now+_OPENING_TTL, digest, revision, prepared, openings)
    return True


def resolve(scope, payload, master):
    ref = payload.get("role_ref")
    batch, _, token = ref.partition(".") if type(ref) is str else ("", "", "")
    with _LOCK:
        item = _OPENINGS.get((scope, batch))
        entry = item.openings.get(token) if item else None
    if (not entry or payload.get("quick_three") is not True or
            payload != _packet(ref, *entry[:2], item.cards) or
            item.digest != sha256(battle.quick_gamemaster_bytes(master)).hexdigest() or
            item.revision != dynamic.engine_revision() or time.monotonic() >= item.expires):
        raise battle.BattleRequestError(409, "Expired or changed selection")
    own, enemy, plan = entry
    def team(ids):
        return [deepcopy(item.cards[i]) for i in ids]
    return team(own), team(enemy), [item.cards[i]["species"] for i in plan]


def switch_payload(scope, payload, master):
    """Resolve the exact comparison builds privately for B05/B06 validation."""
    # The operation has already checked the stage, selector and field set.
    visible = {k: payload[k] for k in ("role_ref", "own_members", "opponent_members")}
    own, enemy, _ = resolve(scope, dict(visible, quick_three=True), master)

    def exact(team):
        return [dict({k: row[k] for k in (*MOVE_KEYS, "atk", "def", "hp")},
                     level_override=row["level"]) for row in team]

    return {**{k: v for k, v in payload.items() if k not in visible},
            "own_members": exact(own), "opponent_members": exact(enemy)}


def physical(plan):
    return plan[0], *sorted(plan[1:])


def candidates(ids, clause):
    return [p for trio in core.legal_triples(ids, clause=clause) for p in permutations(trio)]


def shortlist(plans, base, scores, zero, cover):
    """Keep all direct counterfactuals before spending slots on exploration."""
    selected = {base: "base"}
    for p in permutations(base):
        if p in plans:
            selected.setdefault(p, "swap" if p[0] == base[0] else "lead")
    for role in range(3):
        for p in plans:
            if all(p[i] == base[i] for i in range(3) if i != role):
                selected.setdefault(p, "replace")
    # Reserve all direct comparisons. Spend the remaining budget on new
    # unordered trios only, including two low-ranked counterexamples.
    # 24 plans + 3 controls fit 6 primary cases and one full CP block (189).
    used = {frozenset(p) for p in selected}
    metrics = ((scores, True, "static"), (zero, True, "closing"), (cover, True, "cover"))
    for metric, reverse, label in (*metrics, (scores, False, "probe"),
                                   (scores, False, "probe"), *metrics, metrics[0]):
        # Resolve static ties by role fit instead of the input slot order.
        def rank(p):
            return (metric[p] if reverse else -metric[p], scores[p], zero[p], cover[p])
        order = sorted(plans, key=rank, reverse=True)
        extra = next((p for p in order if frozenset(p) not in used), None)
        if extra:
            selected[extra] = label
            used.add(frozenset(extra))
    return selected


def _cards(rows, game_data, *, registered):
    if type(rows) is not list or len(rows) != 6 or not all(type(r) is dict for r in rows):
        raise battle.BattleRequestError(400, "Six slots required")
    cards, conditions, variants = {}, [], {}
    clauses = set()
    for i, raw in enumerate(rows):
        row = raw.copy()
        cp = row.pop("cp", None)
        if cp is not None and (type(cp) is not int or not 10 <= cp <= 1500):
            raise battle.BattleRequestError(422, "Invalid CP")
        if not all(type(row.get(k)) is str for k in MOVE_KEYS):
            raise battle.BattleRequestError(400, "Invalid member")
        if registered and set(row) != set(MOVE_KEYS):
            raise battle.BattleRequestError(400, "Invalid registered member")
        sid = row["species"] = canonical_export_species(row["species"])
        if not sid:
            raise battle.BattleRequestError(400, "Six populated slots required")
        clause = str(game_data["species"].get(sid, {}).get("dex") or sid.replace("_shadow", ""))
        if clause in clauses:
            raise battle.BattleRequestError(422, "Duplicate roster slot")
        clauses.add(clause)
        count, sample = 0, ()
        if registered and cp is not None:
            count, sample, _ = _opponent_builds(dict(row, cp=cp), game_data["species"], game_data["cpms"], {})
        conditions.append(dict(matches=count, sampled=min(2,len(sample)), cp_known=cp is not None,
                               default=not sample and row.get("atk") is None))
        def prepare(value):
            card, = battle.prepare_free_roster([value], size=1, **game_data)
            return dict(card, id=card["combatant_id"])
        def sampled(value):
            return prepare({**row, **{k:value[k] for k in ("atk","def","hp")},
                            "level_override":value["level"]})
        try:
            cards[i] = sampled(sample[0]) if sample else prepare(row)
        except battle.BattleRequestError as exc:
            if exc.status != 422:
                raise
            conditions[i].update(excluded=True, sampled=0)
            continue
        if len(sample) > 1:
            try:
                variants[i] = sampled(sample[1])
            except battle.BattleRequestError as exc:
                if exc.status != 422:
                    raise
                conditions[i].update(variant_excluded=True, sampled=1)
    # The simulator's actual species clause is authoritative even for forms
    # that the client catalog cannot group.
    if len({c["roster_clause_id"] for c in cards.values()}) != len(cards):
        raise battle.BattleRequestError(422, "Duplicate roster slot")
    return cards, conditions, variants


def _plans(cards):
    return candidates(list(cards), {i:c["roster_clause_id"] for i,c in cards.items()})


def _trial(order, against, mode, cards):
    policy = (mode, *(cards[i]["id"] for i in order[1:]))
    return physical(order), against, policy, "standard"


def _matrix(left, right, master, deadline):
    from tempfile import TemporaryDirectory
    with battle.stage_fixed_gamemaster(battle.quick_gamemaster_bytes(master)) as path, TemporaryDirectory() as logs:
        client = DirectMatrixClient(gamemaster=path, log_dir=logs, timeout_seconds=5)
        try:
            def rate(own, enemy, shields):
                if time.monotonic() >= deadline:
                    raise DirectMatrixError("Selection budget exhausted")
                client.timeout_seconds = max(0.01, min(5, deadline-time.monotonic()))
                return [r[1:] for r in client.simulate(own, enemy, shields)[1:]]
            return battle._matrix_from_callbacks(left, right, rate_matchups=rate, shields_list=core.ALL_SHIELDS)
        finally:
            client.close()


def screen(plans, opposing, left, right, matrix):
    def rating(i, j, shields):
        return core.lookup(matrix,left[i]["id"],right[j]["id"],shields)
    def floor(p, q):
        value = core.static_bounds([left[i]["id"] for i in p], [right[i]["id"] for i in q],matrix)
        return value[0] if value else None
    bounds = {p:{q:floor(p,q) for q in opposing} for p in sorted(set(map(physical,plans)))}
    if any(None in row.values() for row in bounds.values()):
        return None
    scores = {p:min(bounds[physical(p)].values()) for p in plans}
    zero = {p:sum(rating(p[2],j,(0,0)) for j in right) for p in plans}
    cover = {p:min(rating(p[1],j,(1,1))-rating(p[0],j,(2,2)) for j in right) for p in plans}
    return scores, zero, cover, bounds


def _role_profile(base, left, right, matrix):
    """Describe a proposed lineup against six, without using the result or actual opposing picks."""
    from pvpoke_party_counters import templates
    if len(left) != 6 or len(right) != 6:
        return None
    team = [c["id"] for c in left.values()]
    opposing = [c["id"] for c in right.values()]
    plan = tuple(left[i]["id"] for i in base)
    try:
        patterns = templates(team, opposing, matrix)
    except ValueError:
        return None
    # Match a representative, never interpret a different representative
    # (including a tied option) as proof against the hypothesis.
    matches = [name for name in ("ABB", "XAB") if any(
        physical(p) == physical(plan) for p in patterns.get(name, ()))]
    counts = []
    for member in plan:
        scores = []
        for n in range(3):
            values = [core.lookup(matrix, member, q, (n, n)) for q in opposing]
            scores.append([sum(v > 500 for v in values), sum(v < 500 for v in values)])
        counts.append(scores)
    return dict(matches=matches, counts=counts)


def _cases(opposing, threat, seen, lead):
    """Prioritize compatible completions, then diversify the opposing leads."""
    def matches(q):
        return set(seen) <= set(q) and (lead is None or q[0] == lead)
    ordered = sorted(opposing, key=lambda q: (threat[q], q))
    def diverse(pool):
        first = {}
        for q in pool:
            first.setdefault(q[0], q)
        return [*first.values(), *pool]
    compatible = [q for q in ordered if matches(q)]
    return list(dict.fromkeys(diverse(compatible) + diverse(ordered)))[:6]


def compare(scope, payload, master, game_data):
    if set(payload) == {"discard_review"}:
        with _LOCK:
            for k in [k for k,v in _REVIEWS.items() if k[0] == scope and v[3] == payload["discard_review"]]:
                del _REVIEWS[k]
        return {}
    if "review_refs" in payload:
        return _read_reviews(scope, payload, master, game_data)
    if "review_ref" not in payload:
        return _compare(scope, payload, master, game_data)
    args = dict(payload)
    ref = args.pop("review_ref")
    if set(args) != {"own","enemy","ruleset","side","base","observed","lead"}:
        raise battle.BattleRequestError(400, "Missing review inputs")
    key = _review_key(scope, ref, args)
    with _LOCK:
        for old in [k for k in _REVIEWS if k[:2] == key[:2]]:
            del _REVIEWS[old]
    version = _review_version(master, game_data)
    result = _compare(scope, args, master, game_data, review=True)
    if result.get("rows") and version == _review_version(master, game_data):
        _remember_review(key, result, args["side"], version)
    return result


def _compare(scope, payload, master, game_data, *, review=False):
    start = time.monotonic()
    if (set(payload) != {"own","enemy","base","observed","lead","side","ruleset"} or
            payload["ruleset"] != battle.RULESET or payload["side"] not in ("own","enemy")):
        raise battle.BattleRequestError(422, "Only standard GL is supported")
    deadline = start + dynamic.WALL_SECONDS
    base, seen, lead = payload["base"], payload["observed"], payload["lead"]
    for indices in (base, seen):
        if (type(indices) is not list or len(indices)>3 or
                any(type(i) is not int or i not in range(6) for i in indices) or
                len(set(indices)) != len(indices)):
            raise battle.BattleRequestError(400, "Invalid selection")
    if lead is not None:
        if type(lead) is not int or lead not in range(6) or (seen and lead not in seen):
            raise battle.BattleRequestError(400, "Invalid lead")
        seen = seen or [lead]
    left, own_info, _ = _cards(payload["own"], game_data, registered=False)
    right, enemy_info, variant = _cards(payload["enemy"], game_data, registered=True)
    reverse = payload["side"] == "enemy"
    if reverse:
        left, right = right, left
        seen, lead = [], None
    plans, opposing = _plans(left), sorted(set(map(physical, _plans(right))))
    base = tuple(base)
    info = dict(version=VERSION, seed=dynamic.paired.SEED, theoretical=120, legal=len(plans), opposing=len(opposing),
                own=own_info, enemy=enemy_info, limit=dynamic.MAX_TRIALS)
    if base not in plans or not opposing:
        return dict(info=info, missing=True)
    try:
        matrix = _matrix(list(left.values()), list(right.values()), master, deadline)
    except DirectMatrixError:
        reason = "time_budget" if time.monotonic() >= deadline else "matrix"
        return dict(info=info, missing=True, reason=reason)
    screening = screen(plans, opposing, left, right, matrix)
    if not screening:
        return dict(info=info, missing=True, reason="matrix")
    scores, zero, cover, bounds = screening
    chosen = shortlist(plans,base,scores,zero,cover)
    targets = _cases(opposing, bounds[physical(base)], seen, lead)
    cards = {**left, **{i+6:c for i,c in right.items()}}
    options = [(p,kind,"both") for p,kind in chosen.items()]
    options += [(base,"control",mode) for mode in ("standard","pivot","reserve")]
    jobs, unique, cases = {}, {}, []

    def add_case(q, against):
        # The grid may reuse a trial. Budget only the distinct worker inputs,
        # accepting whole columns so all candidates see the same conditions.
        column = [_trial(p, against, mode, cards) for p, _, mode in options]
        if len(unique) + len(set(column).difference(unique)) > dynamic.MAX_TRIALS:
            return False
        jobs.update({(i, len(cases)): key for i, key in enumerate(column)})
        unique.update(dict.fromkeys(column))
        cases.append(q)
        return True

    for q in targets:
        add_case(q, tuple(k+6 for k in q))
    primary = len(cases)
    if not primary:
        return dict(info=info, missing=True, reason="trial_limit")
    info["consistent"] = sum(set(seen) <= set(q) and (lead is None or q[0] == lead)
                             for q in cases) if seen else 0
    info["primary_skipped"] = len(targets) - primary
    primary_trials = list(unique)
    second_samples = set()
    info["sensitivity_skipped"] = 0
    if variant and not reverse:
        cards.update({i+12:c for i,c in variant.items()})
        for q in cases[:primary]:
            changed = set(q).intersection(variant)
            if not changed:
                continue
            if add_case(q, tuple(k+(12 if k in changed else 6) for k in q)):
                second_samples.update(changed)
            else:
                info["sensitivity_skipped"] += 1
    for index, entry in enumerate(enemy_info):
        if entry["sampled"]:
            entry["sampled"] = 1 + int(index in second_samples)
    # A failing CP worker must not discard the last partial primary stage.
    # Share both the trial cap and the original deadline across the two runs.
    results, executed, reused, digest, revision = dynamic._native(
        primary_trials, cards, master, deadline=deadline)
    # A normal CP column contains at least one index >=12 (primary: 6..11).
    # Even if keys later overlap, insertion order keeps every primary key
    # in the prefix, outside the second run and its failure fallback.
    extra = list(unique)[len(primary_trials):]
    if extra:
        try:
            other, count, hits, other_digest, other_revision = dynamic._native(
                extra, cards, master, deadline=deadline)
            if ((other_digest, other_revision) != (digest, revision) or
                    not isinstance(other, dict) or other.keys() != set(extra) or
                    any(type(n) is not int or n < 0 for n in (count, hits)) or count + hits > len(extra) or
                    any(not isinstance(r, dict) or r.get("status") not in ("completed", "uncomputed") or
                        (r["status"] == "completed" and r.get("outcome") not in (dynamic.WIN, dynamic.LOSS, dynamic.DRAW))
                        for r in other.values())):
                raise ValueError("Inconsistent sensitivity results")
            executed += count
            reused += hits
        except (ValueError, RuntimeError, OSError):
            other = {key: dict(status="uncomputed", reason="native_unavailable") for key in extra}
        results.update(other)
    rows, completed = [], []
    for i,(p,kind,mode) in enumerate(options):
        cells = []
        for j in range(len(cases)):
            key = jobs[i,j]
            r = results[key]
            cell = {k:r[k] for k in ("status","reason","outcome","turns","role_trace") if k in r}
            if r["status"] == "completed":
                completed.append((cell, key[0], key[1], p))
            cells.append(cell)
        before = rows[0]["cells"] if rows else cells
        paired = dynamic._paired(before[:primary], cells[:primary])
        sensitivity = dynamic._paired(before[primary:], cells[primary:])
        rows.append(dict(plan=p, kind=kind, mode=mode, static=scores[p], cells=cells,
                         paired=paired, sensitivity=sensitivity))
    pinned = _pin(scope, completed, cards, digest, revision)
    tested = {row["plan"] for row in rows if row["kind"] != "control"
              and any(c["status"] == "completed" for c in row["cells"][:primary])}
    def counts(cells):
        cut = sum(c.get("reason") in ("time_budget", "worker_timeout") for c in cells)
        return dict(dynamic.tally(cells), cut=cut)
    info.update(practice_ttl=_OPENING_TTL if pinned else 0,
                cells=len(jobs), duplicate_cells=len(jobs)-len(unique),
                control_counts=counts([c for row in rows if row["kind"] == "control" for c in row["cells"][:primary]]),
                legal_trios=len({frozenset(p) for p in plans}),
                sampled_trios=len({frozenset(p) for p in chosen}),
                primary_counts=counts([c for row in rows for c in row["cells"][:primary]]),
                sensitivity_counts=counts([c for row in rows for c in row["cells"][primary:]]))
    info.update(trios=len({frozenset(p) for p in tested}),
                static=len(scores),sample=len(chosen),tested=len(tested),executed=executed,reused=reused,
                data=digest[:12],engine=revision[:12],primary=primary,
                elapsed_ms=round(1000*(time.monotonic()-start)),**counts(list(results.values())))
    result = dict(info=info,cases=cases,rows=rows)
    if review:
        # Ephemeral only. Do not add to info or cached consultation receipts.
        result["profile"] = _role_profile(base, left, right, matrix)
    return result
