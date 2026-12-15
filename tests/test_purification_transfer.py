"""Pinned, private-in-memory BOX preview contract and authenticated boundary."""
from base64 import urlsafe_b64encode
from copy import deepcopy
import hashlib
import http.client
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("PVP_API_KEY", "test-" + "x" * 32)
import pvpoke_mcp_remote as gateway
import pvpoke_web as web
from pvpoke_http_security import RateBudget
import pvpoke_purification_transfer as transfer


def packet(nonce="a"*32, now=None):
    now = int(time.time()*1000) if now is None else now
    def row(i, ivs, cp):
        return dict(row_id=i, source_species="wooper", actual_status="shadow", source_kind="box_shadow_badge",
                    actual_cp=cp, actual_ivs=ivs, verified_evolution_targets=["quagsire"])
    return dict(schema=transfer.SCHEMA, issued_ms=now, nonce=nonce, profile=transfer.PROFILE,
                rows=[row(0,[9,13,13],453),row(1,[10,12,12],454)])


def encode(data, *, target="quagsire", raw=None):
    raw = json.dumps(data, separators=(",",":")).encode() if raw is None else raw
    return dict(payload=urlsafe_b64encode(raw).rstrip(b"=").decode(), sha256=hashlib.sha256(raw).hexdigest(),
                moves=["MUD_SHOT","AQUA_TAIL","STONE_EDGE"], target=target)


class TransferValidation(unittest.TestCase):
    def test_strict_source_legacy_and_nested_duplicates(self):
        data = packet()
        args = encode(data)
        self.assertEqual(transfer.decode(args).rows[0].observation.actual_ivs, (9,13,13))
        for changed in (
            {**args, "rule": "do-not-opt-in"},
            {**args,"sha256":"b"*64},
            {**args,"target":"clefable"},
            {**args,"payload":args["payload"]+"="},
            encode(data,raw=json.dumps(data).encode().replace(b'"row_id": 0',b'"row_id": 1,"row_id": 0')),
            encode(data,raw=json.dumps(data).encode().replace(b'"actual_cp": 453',b'"actual_cp": NaN')),
        ):
            with self.assertRaises(ValueError):
                transfer.decode(changed)
        for key,val in (("actual_status","purified"),("source_species","wooper_shadow"),
                        ("row_id",True),("actual_ivs",[1,2,-1]),("actual_cp",True),
                        ("source_kind","manual"),("verified_evolution_targets",["quagsire","quagsire"])):
            changed=deepcopy(data)
            changed["rows"][0][key]=val
            with self.subTest(key),self.assertRaises(ValueError):
                transfer.decode(encode(changed))

    def test_bounded_rows_and_one_shot(self):
        now=1222_000_000
        payload=packet(now=now)
        req=transfer.decode(encode(payload),now_ms=now)
        seen=transfer.ConsumeOnce(limit=1)
        self.assertTrue(seen.take(req,now_ms=now))
        self.assertFalse(seen.take(req,now_ms=now+1))
        new=transfer.decode(encode(packet(nonce="b"*32,now=now+transfer.TTL_MS+1)), now_ms=now+transfer.TTL_MS+1)
        self.assertFalse(seen.take(new,now_ms=now+1))
        self.assertTrue(seen.take(new,now_ms=now+transfer.TTL_MS+1))
        for time_change in (-transfer.TTL_MS-1, transfer.FUTURE_MS+1):
            with self.assertRaises(ValueError):
                transfer.decode(encode(packet(now=now+time_change)),now_ms=now)
        payload["rows"]*=13
        for i,row in enumerate(payload["rows"]):
            payload["rows"][i]={**row,"row_id":i}
        with self.assertRaises(ValueError):
            transfer.decode(encode(payload))
        raw=b' '*8200+json.dumps(packet()).encode()
        with self.assertRaises(ValueError):
            transfer.decode(encode(packet(),raw=raw))


class PreviewHTTP(unittest.TestCase):
    def setUp(self):
        class QuietGateway(gateway.Handler):
            def log_message(self,*args): pass
        class QuietWorker(web.Handler):
            def log_message(self,*args): pass
        for cls in (QuietGateway,QuietWorker):
            server=ThreadingHTTPServer(("127.0.0.1",0),cls)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(thread.join,6)
            self.addCleanup(server.shutdown)
            if cls is QuietGateway: self.outer=server
            else: self.inner=server
        self.origin=f"http://127.0.0.1:{self.outer.server_port}"
        self.enterContext(patch.object(gateway,"APP_ORIGIN",self.origin))
        self.enterContext(patch.object(gateway,"RATE_BUDGET",RateBudget()))
        self.enterContext(patch.object(gateway.backend,"BASE",f"http://127.0.0.1:{self.inner.server_port}"))
        self.enterContext(patch.object(gateway.BROWSER_LOGIN,"valid",return_value=False))
        self.enterContext(patch.object(web,"CATALOG",{"ready":True,"species":{}}))
        self.enterContext(patch.object(web,"PURIFICATION_PREVIEW_REQUESTS",transfer.ConsumeOnce()))
        self.enterContext(patch.object(web,"COMPUTE_OWNER",None))

    def request(self, args, *, server=None, auth=True, origin="same", raw=None):
        server=server or self.outer
        headers={"Content-Type":"application/json"}
        if origin: headers["Origin"]=self.origin if origin=="same" else origin
        if auth: headers["Authorization"]="Bearer "+gateway.API_KEY
        conn=http.client.HTTPConnection(*server.server_address,timeout=35)
        try:
            conn.request("POST",transfer.APP_PATH if server is self.outer else transfer.API_PATH,
                         raw if raw is not None else json.dumps(args),headers=headers)
            resp=conn.getresponse()
            self.assertIn("no-store",resp.getheader("Cache-Control"))
            body=resp.read()
            return resp.status,json.loads(body) if body else None
        finally:
            conn.close()

    def test_outer_and_inner_reject_unauth_cross_origin_large_and_legacy(self):
        input=encode(packet())
        with patch.object(transfer,"run") as run:
            self.assertEqual(self.request(input,auth=False)[0],401)
            self.assertEqual(self.request(input,origin="https://example.invalid")[0],403)
            self.assertEqual(self.request(input,origin=None)[0],403)
            self.assertEqual(self.request(input,server=self.inner,origin=None)[0],403)
            self.assertEqual(self.request(input,raw=" "*transfer.MAX_REQUEST_BYTES+"{}")[0],413)
            self.assertEqual(self.request({"text":"# seel_shadow\n13,14,12 CP537"})[0],400)
            run.assert_not_called()

    def test_same_route_consumes_once_and_releases_shared_compute(self):
        raw=encode(packet())
        with patch.object(transfer,"run",return_value={"preview_only":True}) as run:
            token=web.try_reserve_compute("another_test")
            try: self.assertEqual(self.request(raw)[0],409)
            finally: web.release_compute(token)
            self.assertEqual(self.request(raw),(200,{"preview_only":True}))
            self.assertEqual(self.request(raw)[0],409)
            self.assertIsNone(web.COMPUTE_OWNER)
            run.assert_called_once()

    @unittest.skipUnless(os.environ.get("TASK148_APPROVED_DATA_DIR"),"opt-in exact approved PvPoke snapshot")
    def test_actual_http_gamemaster_no_storage_write_and_gl_evolution_boundary(self):
        with TemporaryDirectory() as temp:
            work=Path(temp)
            with patch.object(web,"WORK",work), patch.object(web.engine,"DATA",Path(os.environ["TASK148_APPROVED_DATA_DIR"])):
                status, out=self.request(encode(packet()))
            self.assertEqual(status,200,out)
            self.assertEqual(list(work.iterdir()),[])
        self.assertEqual(out["condition_count"],6)
        self.assertEqual((out["reference_opponent_count"],out["configured_opponent_count"]),(24,87))
        a,b=out["rows"]
        self.assertEqual(a["status"],"ranked_reference_only")
        self.assertEqual(a["evaluation"]["post_purification_evolved_cp"],1500)
        self.assertEqual(b["status"],"excluded_post_cp_over_cap")
        self.assertEqual(b["evaluation"]["post_purification_evolved_cp"],1501)
        self.assertEqual((a["observed"]["cp"],a["observed"]["ivs"]),(453,[9,13,13]))
        self.assertTrue(a["original_search_handoff"]["query"].endswith("&shadow&cp453"))
        self.assertIsNone(b["original_search_handoff"])
        self.assertEqual((out["automatic_actions"],out["automatic_cleanup_queries"]),([],[]))
