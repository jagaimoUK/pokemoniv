"""Local, authenticated gateway+worker smoke only (no connected MCP, external API or production credentials)."""
import copy
import http.client
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from contextlib import ExitStack

from pvpoke_mega import load_cpms
from pvpoke_party_backend import PartyBuilder
from pvpoke_http_security import RateBudget


@unittest.skipUnless(os.getenv("TASK210_APPROVED_DATA_DIR"), "Use pinned local GM")
class SpectatorHTTPTests(unittest.TestCase):
    def test_local_gateway_actual_worker_owner_boundary(self):
        with TemporaryDirectory() as parent, ExitStack() as stack:
            # Imports initialize a DB. Force all initialization to isolated HOME.
            stack.enter_context(patch.dict(os.environ, {"HOME":parent,"USERPROFILE":parent,
                    "PVP_API_KEY":"fixture-"+"x"*32,"PVP_ENGINE":"direct"}))
            import pvpoke_web as web
            import pvpoke_mcp_remote as gateway
            from pvpoke_tactical_history import OWNER_HEADER
            from pvpoke_app_access import AppAccess, BrowserLogin
            from pvpoke_auth_store import CredentialStore
            pin = Path(os.environ["TASK210_APPROVED_DATA_DIR"])
            master = json.loads((pin/"gamemaster.json").read_bytes())
            cpms = load_cpms(str(pin/"Pokemon.js"))
            species = {p["speciesId"]:p for p in master["pokemon"]}
            catalog = {sid:{"fastMoves":p["fastMoves"],"chargedMoves":web.engine.charged_move_pool(p)}
                        for sid,p in species.items()}
            work = Path(parent)/"sandbox"
            party = PartyBuilder(work)
            local = ThreadingHTTPServer(("127.0.0.1", 0),web.Handler)
            public = ThreadingHTTPServer(("127.0.0.1", 0),gateway.Handler)
            for server in (local,public):
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                stack.callback(thread.join)
                stack.callback(server.server_close)
                stack.callback(server.shutdown)
            stack.enter_context(patch.object(web,"WORK",work))
            stack.enter_context(patch.object(web,"PARTY",party))
            stack.enter_context(patch.object(web,"CATALOG",{"ready":True,"species":catalog,"presets":[]}))
            stack.enter_context(patch.object(web.engine,"DATA",pin))
            stack.enter_context(patch.object(web.engine,"game_data",return_value=(master,cpms,species)))
            stack.enter_context(patch.object(gateway.backend,"BASE",f"http://127.0.0.1:{local.server_port}"))
            stack.enter_context(patch.object(gateway.backend,"_token",return_value=web.TOKEN))
            stack.enter_context(patch.object(gateway,"RATE_BUDGET",RateBudget()))
            stack.enter_context(patch.object(gateway,"APP_ACCESS",AppAccess()))
            stack.enter_context(patch.object(gateway,"BROWSER_LOGIN",BrowserLogin(gateway.API_KEY,
                                      store=CredentialStore(work/"auth.sqlite3"))))
            def call(server, path, body, headers):
                conn = http.client.HTTPConnection(*server.server_address,timeout=30)
                try:
                    conn.request("POST",path,json.dumps(body).encode(),{"Content-Type":"application/json",**headers})
                    res = conn.getresponse()
                    raw = res.read()
                    self.assertEqual(res.getheader("Cache-Control"),"no-store")
                    return res.status, json.loads(raw) if raw else {}, len(raw)
                finally:
                    conn.close()
            root = {"Authorization":"Bearer "+gateway.API_KEY}
            start = "/app-api/party/start"
            status = "/app-api/party/status"
            payload = {"mode":"select","spectator":True,"ruleset":"cp1500-lv50"}
            for label, sids in (("members", ["azumarill","lanturn","umbreon","skarmory","machamp","altaria"]),
                ("opponents", ["quagsire","clodsire","fearow","wigglytuff","lapras","noctowl"])):
                payload[label] = [dict(species=sid,fast=catalog[sid]["fastMoves"][0],
                    charged1=catalog[sid]["chargedMoves"][0],charged2=catalog[sid]["chargedMoves"][1],
                    atk=0, hp=15, **{"def":15}) for sid in sids]
            registered = PartyBuilder._normalize(payload["opponents"],catalog,species,cpms,web.engine,"相手")
            for raw, card in zip(payload["opponents"],registered):
                raw["cp"]=card["cp"]
                for key in ("atk","def","hp"):
                    raw.pop(key)
            self.assertEqual(call(public,start,payload,{})[0],401)
            self.assertEqual(call(public,start,dict(payload,practice_slots=[0,1,2]),root)[0],400)
            # Event is signalled by actual existing worker release; no polling.
            release = Event()
            original = web.release_compute
            def release_compute(token):
                result = original(token)
                release.set()
                return result
            stack.enter_context(patch.object(web,"release_compute",release_compute))
            code, job, _ = call(public,start,payload,root)
            self.assertEqual(code,200,job)
            job_id = job["job_id"]
            self.assertEqual(call(public,status,{"job_id":job_id},{})[0],401)
            forbidden = {"X-PvPoke-Token":web.TOKEN,OWNER_HEADER:"oauth:"+"b"*64}
            self.assertEqual(call(local,"/api/party/status",{"job_id":job_id},forbidden)[0],400)
            self.assertFalse(call(local,"/api/party/cancel",{"job_id":job_id},forbidden)[1]["cancel_requested"])
            self.assertTrue(release.wait(60))
            code, done, size = call(public,status,{"job_id":job_id},root)
            self.assertEqual(code,200,done.get("message"))
            self.assertEqual(done["status"],"done",done.get("message"))
            self.assertGreater(size,10000)
            self.assertLess(size,6*1024*1024)
            result = done["result"]
            self.assertEqual(result["kind"],"ai_spectator")
            self.assertGreater(len(result["frames"]),10)
            self.assertTrue(all(p["iv_assumption"]=="cp_compatible_representative"
                                for p in result["selection"]["opponent"]))
            # Ordinary request keeps its existing analysis schema and exposes
            # none of the watcher replay fields. Only the isolated meta input
            # is fixture-injected; the ordinary matrix and selection are real.
            regular = copy.deepcopy(payload)
            regular.pop("spectator")
            csv_path = work/"meta.csv"
            csv_path.write_text("\n".join(",".join(p[k] for k in ("species","fast","charged1","charged2"))
                               for p in regular["opponents"]))
            stack.enter_context(patch("pvpoke_party_backend.presets.snapshot",return_value=(csv_path,{"sha256":"fixture"})))
            release.clear()
            code, job, _ = call(public,start,regular,root)
            self.assertEqual(code,200,job)
            self.assertTrue(release.wait(60))
            code, done, _ = call(public,status,{"job_id":job["job_id"]},root)
            self.assertEqual(code,200,done.get("message"))
            self.assertEqual(done["status"],"done",done.get("message"))
            self.assertTrue("selection" in done["result"] and "frames" not in done["result"])
            self.assertNotEqual(done["result"].get("kind"),"ai_spectator")


if __name__=="__main__":
    unittest.main()
