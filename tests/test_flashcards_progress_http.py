"""Real loopback HTTP requests, synthetic data, no production credentials."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from pvpoke_app_access import BrowserLogin
from pvpoke_auth_store import CredentialStore
from pvpoke_flashcards_sync_route import DEVICE_PATH, WEB_PATH
from test_tournament_gateway import remote


class FlashcardsProgressHTTP(TestCase):
    def setUp(self):
        d = Path(self.enterContext(TemporaryDirectory()))
        self.root = "synthetic-only-test-key-" + "a"*32
        self.origin = "https://example.test"
        self.auth = BrowserLogin(self.root, store=CredentialStore(d/"auth.sqlite3"))
        self.enterContext(patch.dict(os.environ, {"PVP_FLASHCARD_SYNC_SINGLE_OWNER":"fixture-owner",
                                                  "PVP_FLASHCARD_SYNC_STORAGE":str(d/"sync.sqlite3")}))
        self.enterContext(patch.multiple(remote, API_KEY=self.root, AUTH0_ENABLED=False,
                                         APP_ORIGIN=self.origin, BROWSER_LOGIN=self.auth))
        self.enterContext(patch.object(remote.Handler,"rate_allowed",return_value=True))
        self.server = ThreadingHTTPServer(("127.0.0.1",0),remote.Handler)
        self.worker = Thread(target=self.server.serve_forever,daemon=True)
        self.worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.worker.join,2)
        self.addCleanup(self.server.shutdown)

    def req(self,path,body,headers=None):
        c=HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        try:
            c.request("POST",path,json.dumps(body),{"Content-Type":"application/json",**(headers or {})})
            r=c.getresponse()
            raw=r.read()
            return r.status,(json.loads(raw) if raw else {}),r.headers
        finally:
            c.close()

    def test_both_directions_cookie_and_device_revoke(self):
        cookie = self.auth.issue().split(";",1)[0]
        w={"Cookie":cookie,"Origin":self.origin}
        self.assertEqual(self.req(WEB_PATH,{"op":"pair"},{"Origin":self.origin})[0],401)
        self.assertEqual(self.req(WEB_PATH,{"op":"pair"},{**w,"Origin":"https://bad.test"})[0],403)
        status,new,headers=self.req(WEB_PATH,{"op":"pair"},w)
        self.assertEqual(status,200)
        self.assertEqual(headers["Cache-Control"],"no-store")
        self.assertEqual(self.req(DEVICE_PATH,{"op":"redeem","code":new["pairing_code"]},w)[0],403)
        status,conn,_=self.req(DEVICE_PATH,{"op":"redeem","code":new["pairing_code"]})
        self.assertEqual(status,200)
        self.assertEqual(self.req(DEVICE_PATH,{"op":"redeem","code":new["pairing_code"]})[0],401)
        bearer={"Authorization":"Bearer "+conn["connection"]}
        scope=conn["scope"]
        self.assertEqual(self.req(WEB_PATH,{"op":"list"},w)[1]["scope"],scope)
        self.assertEqual(self.req(DEVICE_PATH,{"op":"sync","scope":"0"*64,"since":0,"changes":[]},bearer)[0],409)
        ident="venusaur|VINE_WHIP|FRENZY_PLANT"
        review=dict(id=ident,signature="[8,45]",reps=1,ease=2.5,
                    interval=1,due=86400000,lapses=0,seen=1,last=0,lastCorrect=True)
        changed={"op":"sync","scope":scope,"since":0,"changes":[dict(kind="review",id=ident,base_rev=0,
                    op_id="first-grade-fc001",value=review)]}
        self.assertEqual(self.req(DEVICE_PATH,changed,bearer)[0],200)
        self.assertEqual(self.req(WEB_PATH,{"op":"sync","scope":scope,"since":0,"changes":[]},w)[1]["changes"][0]["value"],review)
        deck="custom:0b2c62ec-0f99-4270-9a0d-984bbf802d63"
        value=dict(id=deck,name="見本",source="custom",rows=[])
        self.assertEqual(self.req(WEB_PATH,{"op":"sync","scope":scope,"since":1,"changes":[dict(
             kind="deck",id=deck,base_rev=0,op_id="fixture-deck-fc001",value=value)]},w)[0],200)
        self.assertEqual(self.req(DEVICE_PATH,{"op":"sync","scope":scope,"since":1,"changes":[]},bearer)[1]["changes"][0]["value"],value)
        link=self.req(WEB_PATH,{"op":"list"},w)[1]["connections"][0]["id"]
        self.assertEqual(self.req(WEB_PATH,{"op":"revoke","id":link},w)[1],{"revoked":True})
        self.assertEqual(self.req(DEVICE_PATH,{"op":"sync","scope":scope,"since":0,"changes":[]},bearer)[0],401)
        self.auth.revoke(cookie)
        self.assertEqual(self.req(WEB_PATH,{"op":"list"},w)[0],401)

    def test_unconfigured_and_ambiguous_owner_fail_closed(self):
        with patch.dict(os.environ,{"PVP_FLASHCARD_SYNC_SINGLE_OWNER":""}):
            self.assertEqual(self.req(DEVICE_PATH,{"op":"redeem","code":"unused"})[0],503)
        with patch.object(remote,"AUTH0_ENABLED",True):
            self.assertEqual(self.req(WEB_PATH,{"op":"list"})[0],503)
