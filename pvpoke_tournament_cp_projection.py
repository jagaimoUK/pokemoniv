"""Internal tournament computation and zero-secret provider projection.

The browser can select a snapshot but cannot submit calculation results.
An expiring receipt binds computed facts to server-visible event data and the
exact own builds. Raw CP, IVs, levels and registry identifiers stay local.
"""
from collections import Counter, OrderedDict
from copy import deepcopy
import secrets
from threading import Lock
from time import monotonic

from pvpoke_tournament_ai import digest
from pvpoke_tournament_budget import Denied

API_PATH = "/api/tournament/cp-matchups"
OPERATION = "prepare-cp-matchup-evidence"
METHOD = "cp_consistent_static_rating_sample_v1"
FACT_ID = "C004"
MAX_PAIRS = 12
MAX_SAMPLE = 5
MAX_CANDIDATES = 4096 * 99
REASONS = frozenset((
    "missing_own_build", "missing_cp", "cp_outside_league", "unsupported_form",
    "missing_moves", "no_cp_match", "compute_unavailable", "unsupported_stats", "own_level_outside_rules",
))
MOVE_FIELDS = ("species", "fast", "charged1", "charged2")

def integer(value, low, high):
    return type(value) is int and low <= value <= high


def own_builds(value, projected):
    """Only complete, explicit builds enter the worker; no default IV/PL."""
    if type(value) is not list or len(value) != 6 or len(projected) != 6:
        raise Denied("invalid_own_builds", 400)
    out = []
    for row, reference in zip(value, projected):
        if row is None:
            out.append(None)
            continue
        if (type(reference) is not dict or type(row) is not dict
                or set(row) != set(MOVE_FIELDS) | {"atk", "def", "hp", "level"}
                or any(row[k] != reference[k] for k in MOVE_FIELDS)
                or not row["fast"] or not row["charged1"]
                or not all(integer(row[k], 0, 15) for k in ("atk", "def", "hp"))
                or type(row["level"]) not in (int, float)
                or not 1 <= row["level"] <= 50 or row["level"] * 2 % 1):
            raise Denied("invalid_own_builds", 400)
        out.append({**row, "level": float(row["level"])})
    return out


def plan_pairs(packet, own):
    """Prioritize observed selections, then cover distinct slots before repeats."""
    opponents, refs, priority = [], [], []
    for group in packet["groups"]:
        observed = Counter(s for m in group["matches"] for s in m["selected"])
        for i, member in enumerate(group["slots"]):
            viable = (integer(member.get("cp"), 10, 1500) and bool(member["fast"]) and bool(member["charged1"]))
            priority.append((not viable, -observed[member["species"]], group["id"], i, len(opponents)))
            opponents.append({k: member.get(k) for k in (*MOVE_FIELDS, "cp")})
            refs.append((group["id"], i))
    real = [i for i, row in enumerate(own) if row is not None]
    order = [entry[-1] for entry in sorted(priority)]
    # Round-robin own slots so the initial budget does not only cover slot 1.
    pairs = [(real[(i + offset) % len(real)], side)
             for offset in range(len(real)) for i, side in enumerate(order)][:MAX_PAIRS] if real else []
    keep = list(dict.fromkeys(opp for _, opp in pairs))
    remap = {old: new for new, old in enumerate(keep)}
    return ([opponents[i] for i in keep], [refs[i] for i in keep],
            [(slot, remap[opp]) for slot, opp in pairs], len(real) * len(refs))


def _condition(value, sampled):
    if type(value) is not dict or set(value) != {
        "own_shields", "opponent_shields", "above_500", "equal_500", "below_500"
    }:
        return False
    if not integer(value["own_shields"], 0, 2) or not integer(value["opponent_shields"], 0, 2):
        return False
    scores = [value[k] for k in ("above_500", "equal_500", "below_500")]
    return (value["own_shields"] == value["opponent_shields"]
            and all(integer(n, 0, sampled) for n in scores) and sum(scores) == sampled)


def _data(row):
    if type(row) is not dict:
        return False
    n, s = row["candidate_count"], row["sampled_count"]
    if not integer(n, 0, MAX_CANDIDATES) or not integer(s, 0, min(n, MAX_SAMPLE)):
        return False
    conditions = row["conditions"]
    if type(conditions) is not list or len(conditions) > 3 or not all(_condition(c, s) for c in conditions):
        return False
    shields = [c["own_shields"] for c in conditions]
    if shields != sorted(set(shields)):
        return False
    if row["status"] == "computed":
        return s > 0 and shields == [0, 1, 2] and row["reason"] is None
    if row["status"] == "partial":
        return s > 0 and 0 < len(shields) < 3 and row["reason"] == "compute_unavailable"
    return (row["status"] == "uncomputed" and not conditions
            and type(row["reason"]) is str and row["reason"] in REASONS)


def project_local_candidates(local, opponents, refs, fact):
    """Local UI only. Never attach a build to C004, the receipt or the copy."""
    if type(local) is not list or len(local) > len(refs):
        raise Denied("cp_evidence_unavailable", 503)
    counts = {(r["roster"], r["opponent_slot"]): r["candidate_count"] for r in fact["rows"]}
    seen, output = set(), []
    for item in local:
        if type(item) is not dict or set(item) != {"opponent_index", "builds"}:
            raise Denied("cp_evidence_unavailable", 503)
        i, builds = item["opponent_index"], item["builds"]
        if (not integer(i, 0, len(refs)-1) or i in seen or opponents[i]["species"] != "cramorant"
                or type(builds) is not list or not 1 <= len(builds) <= 4096
                or len(builds) != counts.get(refs[i])):
            raise Denied("cp_evidence_unavailable", 503)
        for build in builds:
            if (type(build) is not list or len(build) != 4
                    or not all(integer(v, 0, 15) for v in build[:3])
                    or type(build[3]) not in (int, float) or not 1 <= build[3] <= 50 or build[3]*2 % 1):
                raise Denied("cp_evidence_unavailable", 503)
        seen.add(i)
        roster, slot = refs[i]
        output.append(dict(roster=roster, opponent_slot=slot, cp=opponents[i]["cp"], builds=builds))
    return output


def project_worker(worker, refs, pairs, total_pairs):
    if (type(worker) is not dict or set(worker) != {"method", "rows"} or worker["method"] != METHOD
            or type(worker["rows"]) is not list or len(worker["rows"]) != len(pairs)):
        raise Denied("cp_evidence_unavailable", 503)
    rows = []
    for value, (own, opp) in zip(worker["rows"], pairs):
        if (type(value) is not dict or set(value) != {
            "own_slot", "opponent_index", "status", "reason", "candidate_count", "sampled_count", "conditions"
        } or not integer(value["own_slot"], 0, 5) or not integer(value["opponent_index"], 0, len(refs)-1)
                or (value["own_slot"], value["opponent_index"]) != (own, opp) or not _data(value)):
            raise Denied("cp_evidence_unavailable", 503)
        roster, slot = refs[opp]
        rows.append({k: deepcopy(v) for k,v in value.items() if k != "opponent_index"}
                    | {"roster":roster, "opponent_slot":slot})
    return {"id":FACT_ID,"method":METHOD,"rules":"great_league_cp1500_level50_no_buddy",
            "total_pairs":total_pairs, "rows":rows}


def valid_fact(fact, own, rosters):
    if (type(fact) is not dict or set(fact) != {"id", "method", "rules", "total_pairs", "rows"}
            or fact["id"] != FACT_ID or fact["method"] != METHOD
            or fact["rules"] != "great_league_cp1500_level50_no_buddy"
            or not integer(fact["total_pairs"], 1, 6*6*len(rosters))
            or type(fact["rows"]) is not list or not 1 <= len(fact["rows"]) <= min(MAX_PAIRS, fact["total_pairs"])):
        return False
    seen = set()
    for row in fact["rows"]:
        if (type(row) is not dict or set(row) != {
            "own_slot", "roster", "opponent_slot", "status", "reason", "candidate_count", "sampled_count", "conditions"
        } or not integer(row["own_slot"], 0, 5) or own[row["own_slot"]] is None
                or type(row["roster"]) is not str or row["roster"] not in rosters
                or not integer(row["opponent_slot"], 0, 5) or not _data(row)):
            return False
        key = (row["own_slot"], row["roster"], row["opponent_slot"])
        if key in seen:
            return False
        seen.add(key)
    return True


def has_calculation(fact):
    return any(row["conditions"] for row in fact["rows"])


class EvidenceCache:
    """Bounded in-memory receipts; process restart or stale subjects fail closed."""
    def __init__(self, *, now=monotonic):
        self._rows = OrderedDict()
        self._lock = Lock()
        self._now = now

    @staticmethod
    def binding(packet, own, data_version):
        return digest([packet["digest"], own, data_version, METHOD])

    def put(self, owner, binding, fact, *, calculation_version=None):
        token = secrets.token_hex(16)
        with self._lock:
            self._rows[token] = (owner, binding, self._now()+600, deepcopy(fact), deepcopy(calculation_version))
            while len(self._rows) > 32:
                self._rows.popitem(last=False)
        return token

    def get(self, owner, token, binding, *, calculation_version=None):
        if type(token) is not str or len(token) != 32:
            raise Denied("stale_cp_evidence", 409)
        with self._lock:
            entry = self._rows.get(token)
            if (entry is None or entry[2] <= self._now() or entry[:2] != (owner, binding)
                    or (calculation_version is not None and (
                        not isinstance(entry[4], dict)
                        or any(entry[4].get(k) != v for k, v in calculation_version.items())))):
                raise Denied("stale_cp_evidence", 409)
            return deepcopy(entry[3])


CACHE = EvidenceCache()
