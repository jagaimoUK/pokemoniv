"""Drive the production container's nginx/app gateway on its private loopback."""
import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:" + os.environ.get("PORT", "8787")
AUTH = {"Authorization": "Bearer " + os.environ["PVP_API_KEY"],
        "Content-Type": "application/json"}
MEMBER = {"species":"carvanha","fast":"BITE","charged1":"CRUNCH","charged2":"POISON_FANG"}
PID = "box-rehearsal-only"
OLD_NAME, NEW_NAME = "synthetic-before", "synthetic-after"


def api(path, payload, *, headers=AUTH):
    req = Request(BASE + "/app-api/" + path, data=json.dumps(payload).encode(), headers=headers)
    with urlopen(req, timeout=5) as response:
        return json.load(response)


def await_ready():
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        try:
            with urlopen(BASE + "/health", timeout=2) as response:
                assert response.status == 200
            if api("catalog", {}).get("ready"):
                return
        except (HTTPError, URLError, TimeoutError):
            pass
        time.sleep(2)
    raise RuntimeError("container did not reach health and catalog readiness")


def party(name, expected_revision=None):
    payload = {"id":PID, "name":name, "members":[MEMBER]}
    if expected_revision is not None:
        payload["revision"] = expected_revision
    return api("party/save", payload)


def assert_party(name, revision):
    saved = api("party/get", {"id": PID})
    assert saved["name"] == name and saved["revision"] == revision
    assert saved["members"] == [MEMBER]


def imports(text):
    return api("import", {"text":text,"all_species_mode":True})["jobs"]


stage = sys.argv[1]
assert stage in {"seed", "upgrade", "rollback"}
await_ready()
try:
    api("catalog", {}, headers={"Content-Type": "application/json"})
except HTTPError as rejected:
    assert rejected.code == 401
else:
    raise AssertionError("unauthenticated app request accepted")

# With the bundled game catalog, all-species import also plans eligible evolutions.
legacy, = [
    job for job in imports("# キバニア\n1,2,3 CP100 | carvanha")
    if job["candidate"]["species"] == "carvanha"
]
record, = legacy["source_records"]
assert record["cp"] == 100
if stage == "seed":
    assert party(OLD_NAME)["revision"] == 1
elif stage == "upgrade":
    assert_party(OLD_NAME, 1)
    by_species = {j["candidate"]["species"]: j for j in imports(
        "# キバニア\n1,2,3 CP100 | carvanha | normal\n"
        "1,2,3 CP100 | carvanha | purified\n"
        "# シャドウキバニア\n1,2,3 CP100 | carvanha_shadow | shadow"
    )}
    normal, purified = by_species["carvanha"]["source_records"]
    shadow, = by_species["carvanha_shadow"]["source_records"]
    assert [r["pokemon_status"] for r in (normal, purified, shadow)] == ["normal", "purified", "shadow"]
    assert all(r["cp"] == 100 for r in (normal, purified, shadow))
    assert normal["search_string"].endswith("&cp100&!shadow&!purified")
    assert purified["search_string"].endswith("&cp100&purified")
    assert "&shadow&cp100" in shadow["search_string"]
    assert party(NEW_NAME, expected_revision=1)["revision"] == 2
else:
    assert_party(NEW_NAME, 2)
    assert party("synthetic-after-rollback", expected_revision=2)["revision"] == 3
    assert_party("synthetic-after-rollback", 3)

print(f"{stage}: healthy nginx/app, auth enforced, legacy import, synthetic party persistence verified")
