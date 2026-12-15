"""Local opt-in browser fixture using previously approved public asset bytes."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ["PVP_API_KEY"]="purification-fixture-"+"x"*32
from test_purification_transfer import gateway, web, transfer, packet, encode
from pvpoke_app_access import BrowserLogin
from pvpoke_auth_store import CredentialStore

with tempfile.TemporaryDirectory(prefix="test-purification-browser-") as folder:
    workspace=Path(folder)
    web.WORK=workspace
    web.engine.DATA=Path(os.environ["TASK148_APPROVED_DATA_DIR"])
    species=json.loads((web.engine.DATA/"gamemaster.json").read_text())["pokemon"]
    sample={"quagsire","wooper","wooper_shadow","seel","dewgong","seel_shadow"}
    public={r["speciesId"]:dict(name=r["speciesName"],fastMoves=r["fastMoves"],chargedMoves=r["chargedMoves"])
            for r in species if r["speciesId"] in sample}
    web.CATALOG={"ready":True,"species":public,"presets":[]}
    gateway.BROWSER_LOGIN=BrowserLogin(gateway.API_KEY,store=CredentialStore(workspace/"auth.sqlite3"))
    # Scope the fixture to the new preview. Genuine existing read-only
    # endpoints may render, but this fixture has no ordinary write queue.
    gateway.durable_batch_runner=lambda:SimpleNamespace(latest=lambda:{"batch":None})
    inner=ThreadingHTTPServer(("127.0.0.1",0),web.Handler)
    outer=ThreadingHTTPServer(("127.0.0.1",0),gateway.Handler)
    gateway.backend.BASE=f"http://127.0.0.1:{inner.server_port}"
    gateway.APP_ORIGIN=f"http://127.0.0.1:{outer.server_port}"
    threading.Thread(target=inner.serve_forever,daemon=True).start()
    data=packet()
    for i,iv in enumerate(([13,14,12],[13,14,15],[15,13,14]),2):
        # Derive witnessed original CP from separately pinned stats, not from
        # any user phone or post-purification candidate.
        from pvpoke_mega import compute_cp,load_cpms
        table=load_cpms(str(web.engine.DATA/"Pokemon.js"))
        wooper=next(x for x in species if x["speciesId"]=="wooper")
        actual=compute_cp(wooper["baseStats"],dict(zip(("attack","defense","hp"),iv,strict=True)),20,table)
        data["rows"].append({**data["rows"][0],"row_id":i,"actual_ivs":iv,"actual_cp":actual})
    p=encode(data)
    print(json.dumps({"url":gateway.APP_ORIGIN,"key":gateway.API_KEY,"packet":p,"observed":data["rows"]}),flush=True)
    try:
        outer.serve_forever()
    finally:
        inner.shutdown()
        inner.server_close()
        outer.server_close()
