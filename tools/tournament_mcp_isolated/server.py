"""Isolated stdio MCP proof. No HTTP, production DB, engine calls, or credentials."""
from __future__ import annotations
import json, os, sqlite3, uuid
from pathlib import Path
from typing import Literal
from mcp.server.fastmcp import FastMCP

ROOT = Path(os.environ["TOURNAMENT_MCP_TEST_DIR"]).resolve()
if not ROOT.is_dir() or not (ROOT / ".isolated-fixture").is_file():
    raise RuntimeError("Only an explicitly marked isolated test directory is supported")
DATA = json.loads((ROOT / "fixture.json").read_text(encoding="utf-8"))
DB = ROOT / "practice-test.sqlite3"
mcp = FastMCP("tournament-practice-isolated")

def db():
    c = sqlite3.connect(DB, timeout=5)
    c.execute("CREATE TABLE IF NOT EXISTS attempts (attempt_id TEXT PRIMARY KEY, scenario TEXT NOT NULL, strategy TEXT NOT NULL, response TEXT, feedback TEXT)")
    return c

@mcp.tool()
def selection_evidence(scenario: str) -> dict:
    """Summarize stored calculation outcomes by opponent arrangement; never simulate."""
    item = DATA["scenarios"][scenario]
    results = []
    for candidate, outcomes in item["outcomes"].items():
        if len(outcomes) != len(item["opponent_orders"]) or set(outcomes) - set("WLD?"):
            raise ValueError("Invalid calculation fixture")
        results.append({"candidate": candidate, "outcomes": list(outcomes),
                        "wins": outcomes.count("W"), "trials": len(outcomes),
                        "unknown": outcomes.count("?")})
    return {"scenario": scenario, "mode": "cached_engine_output", "source": item["source"], 
            "conditions": item["conditions"], "opponent_orders": item["opponent_orders"],
            "results": results, "not_a_real_win_probability": True,
            "new_calculation": False}

@mcp.tool()
def opponent_tendency(scenario: str) -> dict:
    """Observed sample counts and explicit missing-data boundaries."""
    item = DATA["scenarios"][scenario]
    counts = item["observed"]
    details = {}
    for label, row in counts.items():
        n, k = row["opportunities"], row["count"]
        if not 0 <= k <= n:
            raise ValueError("Invalid observation")
        details[label] = {"count": k, "opportunities": n,
                          "observed_fraction": k/n if n else None}
    # No prediction from a toy fixture or an uncalibrated sample.
    return {"observations": details, "cohort": None, "future_probabilities": None,
            "reason": "No calibrated comparable-player model or verified lead sample."}

@mcp.tool()
def practice_start(scenario: str, strategy: Literal["prediction", "reverse_lure", "robust"]) -> dict:
    """Create a local test attempt; return exercise without scoring key."""
    exercise = DATA["scenarios"][scenario]["exercise"]
    attempt = uuid.uuid4().hex
    with db() as c:
        c.execute("INSERT INTO attempts(attempt_id,scenario,strategy) VALUES (?,?,?)", (attempt, scenario, strategy))
    return {"attempt_id": attempt, "strategy": strategy, "question": exercise["question"],
            "options": exercise["options"], "source": exercise["source"],
            "storage_scope": "isolated_local_test_only"}

@mcp.tool()
def practice_submit(attempt_id: str, answer: str) -> dict:
    """Record one answer. Identical retry is safe; conflicting retry rejected."""
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT scenario,strategy,response,feedback FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown practice attempt")
        scenario, strategy, response, saved = row
        if response is not None:
            if answer != response:
                raise ValueError("Attempt already completed; start another attempt")
            return json.loads(saved)
        exercise = DATA["scenarios"][scenario]["exercise"]
        if answer not in exercise["options"]:
            raise ValueError("Invalid option")
        result = {"attempt_id": attempt_id, "strategy": strategy, "answer": answer,
                  "correct": answer == exercise["key"], "explanation": exercise["feedback"][answer],
                  "skill_tag": exercise["skill_tag"], "source": exercise["source"],
                  "storage_scope": "isolated_local_test_only"}
        c.execute("UPDATE attempts SET response=?,feedback=? WHERE attempt_id=?", (answer,json.dumps(result,ensure_ascii=False),attempt_id))
        return result

@mcp.tool()
def practice_history() -> dict:
    """Read only completed local test attempts."""
    with db() as c:
        rows = c.execute("SELECT feedback FROM attempts WHERE feedback IS NOT NULL ORDER BY rowid").fetchall()
    return {"completed": [json.loads(row[0]) for row in rows], "storage_scope": "isolated_local_test_only"}

if __name__ == "__main__":
    mcp.run(transport="stdio")
