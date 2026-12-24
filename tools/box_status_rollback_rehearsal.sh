#!/usr/bin/env bash
# Rehearsal only: separate source trees; synthetic storage under RUNNER_TEMP.
set -euo pipefail
old=$(realpath "${1:?old checkout required}")
new=$(realpath "${2:?candidate checkout required}")
old_sha="${3:?old SHA required}"
new_sha="${4:?candidate SHA required}"
test "$(git -C "$old" rev-parse HEAD)" = "$old_sha"
test "$(git -C "$new" rev-parse HEAD)" = "$new_sha"
scratch=$(mktemp -d "${RUNNER_TEMP:-/tmp}/box228-rehearsal.XXXXXX")
mkdir "$scratch/home" "$scratch/data"
export PYTHONDONTWRITEBYTECODE=1
stage() (
  cd "$1"
  env -i PATH="$PATH" HOME="$scratch/home" PVP_ARCHIVE_DIR="$3" python -B - "$2" "$3" <<'PY'
import json
import sys
from pathlib import Path
from pvpoke_party_backend import PartyBuilder
from pvpoke_app_input import parse_import
sys.path.insert(0, str(Path("tests").resolve()))
from test_app_shadow_input import catalog

action, work = sys.argv[1], Path(sys.argv[2])
party = PartyBuilder(work)
member = {"species":"carvanha","fast":"BITE","charged1":"CRUNCH","charged2":"POISON_FANG"}
pid = "box-rehearsal-only"
before, after = "synthetic-before", "synthetic-after"
if action == "seed":
    saved = party.save_party({"id":pid,"name":before,"members":[member]})
    assert saved["revision"] == 1
else:
    saved = party.get_party(pid)
    assert saved["members"] == [member]
    if action == "update":
        assert saved["name"] == before and saved["revision"] == 1
        outcome = party.save_party({"id":pid,"revision":1,"name":after,"members":[member]})
        assert outcome["revision"] == 2
    elif action == "rollback":
        assert saved["name"] == after and saved["revision"] == 2
    elif action == "restore":
        assert saved["name"] == before and saved["revision"] == 1
legacy = parse_import("# キバニア\n1,2,3 CP100 | carvanha", catalog(), all_species_mode=True)
records = legacy["jobs"][0]["source_records"]
assert len(records) == 1 and records[0]["cp"] == 100, records
print(action, "legacy input and synthetic saved data: PASS")
PY
)
stage "$old" seed "$scratch/data"
(
  cd "$new"
  export HOME="$scratch/home"
  python -B tools/cloud_migration_backup.py backup --root "archive=$scratch/data" --destination "$scratch/pre-upgrade.zip"
  python -B tools/cloud_migration_backup.py verify "$scratch/pre-upgrade.zip"
  python -B -m unittest discover -s tests -p test_app_shadow_input.py
  node tests/test_app_ui_bulk_status.js
  python -B tools/cloud_migration_backup.py restore "$scratch/pre-upgrade.zip" --destination "$scratch/restored"
)
stage "$new" update "$scratch/data"
stage "$old" rollback "$scratch/data"
stage "$old" restore "$scratch/restored/archive"
echo "SOURCE REHEARSAL PASS (not Docker, production, or Android)"
