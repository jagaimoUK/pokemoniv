"""Pair only completed, planned simulations across two explicit policies.

Inputs are server-owned simulation metadata, never a client's assertion.
condition is the normalized battle setup including both ordered rosters,
ruleset, seed, data digest and engine version. Policy is separate from it.
"""
from dataclasses import dataclass
import json


@dataclass(frozen=True)
class Sample:
    case: str
    policy: str
    condition: dict
    status: str
    winner: str | None = None


_REQUIRED = {"own", "opponent", "ruleset", "seed", "game_data_sha256", "engine_revision"}
_WINNERS = {"own", "opponent", "draw"}


def _condition_key(condition):
    if (type(condition) is not dict or not _REQUIRED <= condition.keys()
            or type(condition["seed"]) is not int or not 0 <= condition["seed"] < 2**32
            or any(type(condition[k]) is not list or len(condition[k]) != 3
                   or any(type(row) is not dict or not row for row in condition[k])
                   for k in ("own", "opponent"))
            or any(not isinstance(condition[k], str) or not condition[k]
                   for k in ("ruleset", "game_data_sha256", "engine_revision"))):
        raise ValueError("Missing or invalid simulation conditions")
    return json.dumps(condition, sort_keys=True, separators=(",", ":"), allow_nan=False)


def paired_outcomes(plan, samples, left_policy, right_policy):
    """A missing or unfinished row cannot contribute an outcome or denominator."""
    if (not left_policy or not right_policy or left_policy == right_policy
            or not plan or any(not isinstance(case, str) or not case for case in plan)):
        raise ValueError("Expected planned cases and two distinct policies")
    policies = (left_policy, right_policy)
    keys = {case: _condition_key(condition) for case, condition in plan.items()}
    rows = {}
    for row in samples:
        key = (row.case, row.policy)
        if (row.case not in keys or row.policy not in policies or key in rows
                or _condition_key(row.condition) != keys[row.case]):
            raise ValueError("Unexpected, duplicate, or mismatched simulation case")
        if row.status == "completed":
            if row.winner not in _WINNERS:
                raise ValueError("Completed simulation requires an explicit outcome")
        elif row.status != "uncomputed" or row.winner is not None:
            raise ValueError("Uncomputed simulation cannot claim an outcome")
        rows[key] = row
    paired, excluded = {}, {}
    for case in keys:
        matched = [rows.get((case, policy)) for policy in policies]
        if None in matched:
            excluded[case] = "missing_result"
        elif any(row.status != "completed" for row in matched):
            excluded[case] = "uncomputed"
        else:
            paired[case] = [row.winner for row in matched]
    return {"comparison": "fixed_native_scenarios_not_probability",
            "policies": list(policies), "requested_pairs": len(keys),
            "completed_pairs": len(paired), "excluded_pairs": len(excluded),
            "paired_outcomes": paired, "excluded_cases": excluded}
