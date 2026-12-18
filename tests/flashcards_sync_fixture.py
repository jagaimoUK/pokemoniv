"""Isolated loopback app for browser sync acceptance; no outbound backend."""
import json
import os
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

with TemporaryDirectory() as scratch:
    os.environ["PVP_API_KEY"] = "fixture-study-key-" + "m"*32
    os.environ["PVP_ARCHIVE_DIR"] = scratch
    os.environ["PVP_FLASHCARD_SYNC_SINGLE_OWNER"] = "fixture"
    os.environ["PVP_FLASHCARD_SYNC_STORAGE"] = str(Path(scratch) / "study.sqlite")
    import pvpoke_mcp_remote as remote
    from pvpoke_app_access import BrowserLogin
    from pvpoke_auth_store import CredentialStore

    def backend_route(path, *args, **kwargs):
        if path == "/api/flashcards":
            return {"decks":[],"revision":"fixture"}
        raise remote.backend.BridgeError("fixture has no optional backend path")
    remote.backend._request = backend_route
    remote.AUTH0_ENABLED = False
    remote.BROWSER_LOGIN = BrowserLogin(remote.API_KEY, store=CredentialStore(Path(scratch)/"auth.sqlite"))
    host = ThreadingHTTPServer(("127.0.0.1",0),remote.Handler)
    remote.APP_ORIGIN = f"http://127.0.0.1:{host.server_port}"
    remote.ALLOWED_ORIGINS.add(remote.APP_ORIGIN)
    print(json.dumps({"origin":remote.APP_ORIGIN,
                      "cookie":remote.BROWSER_LOGIN.issue(secure=False).split(";",1)[0]}),flush=True)
    host.serve_forever()
