"""Restore an isolated synthetic consultation DB, then exercise the old app."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_consultation import Consultations
from pvpoke_tournament_registry import TournamentRegistry
from test_tournament_registry import CAT, SLOTS

BASELINE = "314e83dbcafe23d874d53faa360fdd270df2f9f9"
OLD_APP = """
import json
from pathlib import Path
import sys
from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_registry import TournamentRegistry

data = json.load(sys.stdin)
owner = server_actor(private_root_key=True)
registry = TournamentRegistry(Path(data["restore"]), lambda: data["catalog"])
def request(operation, **args):
    return registry.request(owner, {"operation": operation, **args})
assert request("list-records")["records"][0]["ref"] == data["ref"]
roster = request("save-roster", name="Synthetic old app", slots=data["slots"])
request("save-game", roster_id=roster["roster_id"], lead=0, bench=[1,2], outcome="win")
assert len(request("list-records")["records"]) == 2
"""


def verify(baseline, workspace):
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=baseline, text=True).strip()
    if sha != BASELINE:
        raise ValueError(f"Expected historical checkout {BASELINE}")
    with TemporaryDirectory(prefix="consultation-restore-", dir=workspace) as temporary:
        root = Path(temporary)
        primary, restored = root / "primary", root / "restored"
        primary.mkdir()
        restored.mkdir()
        owner = server_actor(private_root_key=True)
        app = TournamentRegistry(primary, lambda: CAT)
        roster = app.request(owner, dict(operation="save-roster",name="Synthetic initial",slots=SLOTS))
        app.request(owner, dict(operation="save-game",roster_id=roster["roster_id"],
                                lead=0,bench=[1,2],outcome="loss"))
        ref = app.request(owner,dict(operation="list-records"))["records"][0]["ref"]
        consult = Consultations(app)
        packet = consult.request(owner, dict(operation="issue-consultation", own=[None]*6,
                                           refs=[ref], items=["games"],display="named"))["packet"]
        key = packet["consultation_id"]
        raw = "Synthetic external answer\n  preserved text  "
        consult.request(owner, dict(operation="save-consultation-answer",id=key,version=packet["version"],
                                   raw=raw,request_id="b"*32,previous_version=0))
        with closing(sqlite3.connect(app.history.path)) as original, closing(
                sqlite3.connect(restored/app.history.path.name)) as target:
            original.backup(target)
            assert target.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert list(original.iterdump()) == list(target.iterdump())
            tables = target.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        subprocess.run([sys.executable, "-E", "-B", "-c", OLD_APP], cwd=baseline,
                       input=json.dumps(dict(restore=str(restored),ref=ref,catalog=CAT,slots=SLOTS)),
                       text=True, check=True, timeout=30)
        new = TournamentRegistry(restored, lambda: CAT)
        records = new.request(owner, dict(operation="list-records"))["records"]
        assert len(records) == 2 and any(record["ref"] == ref for record in records)
        found = Consultations(new).request(owner, dict(operation="read-consultation",id=key,display="named"))
        assert found["state"] == "current"
        assert found["packet"] == packet and found["answer"]["raw"] == raw
        with closing(sqlite3.connect(new.history.path)) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        print(f"B11 PASS: {tables} restored tables, old-version read/write, both records and original answer retained")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-checkout", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args()
    verify(args.baseline_checkout.resolve(), args.scratch.resolve())
