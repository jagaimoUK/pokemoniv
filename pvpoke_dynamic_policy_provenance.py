"""Pair rows from ONE authoritative _native invocation, never HTTP rows.

Caller must use the exact prepared cards and scope that built worker/cache
inputs. These inputs do not leave the server.
"""
import re
from pvpoke_dynamic_policy_pairing import Sample, _condition_key, paired_outcomes

_OUTCOMES = {"self_ko_win": "own", "opponent_ko_win": "opponent",
             "simultaneous_ko": "draw"}


def compare_native(planned, results, prepared, scope, *, left, right, foe_policy):
    digest, engine, worker, ruleset, seed = scope
    if any(not isinstance(s, str) or not re.fullmatch(r"[0-9a-f]{64}", s)
           for s in (digest, worker)):
        raise ValueError("Expected staged-data and worker digests")
    plan, expected, fingerprints, unsupported = {}, {}, set(), {}
    for case, (own, foe) in planned.items():
        if type(own) is not tuple or type(foe) is not tuple:
            raise ValueError("Expected ordered native card keys")
        if any(k not in prepared for k in (*own, *foe)):
            for policy in (left, right):
                key = (own, foe, policy, foe_policy)
                row = results.get(key, {})
                if (row.get("status"), row.get("reason"), row.get("outcome")) != (
                        "uncomputed", "unsupported", None):
                    raise ValueError("Unsupported scenario has no valid native result")
                expected[key] = None
            unsupported[case] = "unsupported"
            continue
        condition = dict(own=[prepared[k] for k in own],
                         opponent=[prepared[k] for k in foe],
                         ruleset=ruleset, seed=seed, game_data_sha256=digest,
                         engine_revision=engine, worker_sha256=worker,
                         opponent_policy=foe_policy)
        fingerprint = _condition_key(condition)
        if fingerprint in fingerprints:
            raise ValueError("Duplicate normalized scenario")
        fingerprints.add(fingerprint)
        plan[case] = condition
        for policy in (left, right):
            expected[(own, foe, policy, foe_policy)] = (case, policy, condition)
    rows = []
    for key, row in results.items():
        if key not in expected:
            raise ValueError("Result outside declared policy-pair plan")
        if expected[key] is None:
            continue
        status, outcome = row.get("status"), row.get("outcome")
        if status == "completed" and outcome in _OUTCOMES:
            winner = _OUTCOMES[outcome]
        elif status == "uncomputed" and outcome is None:
            winner = None
        else:
            raise ValueError("Invalid worker outcome or censored result")
        rows.append(Sample(*expected[key], status, winner))
    if plan:
        report = paired_outcomes(plan, rows, left, right)
    else:
        report = {"comparison": "fixed_native_scenarios_not_probability",
                  "policies": [left, right], "requested_pairs": 0,
                  "completed_pairs": 0, "excluded_pairs": 0,
                  "paired_outcomes": {}, "excluded_cases": {}}
    report["excluded_cases"].update(unsupported)
    report["requested_pairs"] += len(unsupported)
    report["excluded_pairs"] += len(unsupported)
    return report
