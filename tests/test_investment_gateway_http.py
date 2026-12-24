from collections import deque
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

os.environ.setdefault('PVP_API_KEY', 'fixture-' + 'x'*28)
from pvpoke_app_access import BrowserLogin
from pvpoke_auth_store import CredentialStore
import pvpoke_mcp_remote as gateway
import pvpoke_web as worker


class InvestmentGatewayHTTP(unittest.TestCase):
    def running(self, handler):
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        t = Thread(target=server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(t.join, 4)
        self.addCleanup(server.shutdown)
        return server

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.login = BrowserLogin(gateway.API_KEY, store=CredentialStore(self.tmp/'auth.db'))
        self.cookie_a, self.cookie_b = [self.login.issue(secure=False).split(';')[0] for _ in range(2)]
        self.g = self.running(gateway.Handler)
        w = self.running(worker.Handler)
        self.builder = worker.investment.InvestmentBuilder(self.tmp)
        self.enterContext(patch.dict(os.environ, {'PVP_META_INVESTMENT_WORKER_ENABLED':'1', 'PVP_ENGINE':'direct'}))
        self.enterContext(patch.multiple(worker, WORK=self.tmp, INVESTMENT=self.builder, PARTY=worker.PartyBuilder(self.tmp),
                         COMPUTE_OWNER=None, BATTLE_RUNNING=False, INVESTMENT_JOB_SCOPES={}, STATUS={'state':'idle','logs':deque()}))
        self.enterContext(patch.object(gateway, 'BROWSER_LOGIN', self.login))
        self.enterContext(patch.multiple(gateway.backend, BASE='http://127.0.0.1:'+str(w.server_port), _token=lambda:worker.TOKEN))

    def req(self, action, body=None, cookie=None, origin=gateway.APP_ORIGIN, **additional_headers):
        h = {'Content-Type':'application/json', **additional_headers}
        if cookie:
            h['Cookie'] = cookie
        if origin:
            h['Origin'] = origin
        c = HTTPConnection(*self.g.server_address, timeout=6)
        try:
            c.request('POST', '/app-api/meta-investment/'+action, json.dumps(body or {}), h)
            r = c.getresponse()
            data = r.read()
            return r.status, json.loads(data) if data else None
        finally:
            c.close()

    def page(self, path):
        c = HTTPConnection(*self.g.server_address, timeout=6)
        try:
            c.request('GET', path)
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def test_default_off_does_not_advertise_screen(self):
        path = '/app/meta-investment'
        with patch.dict(os.environ, {'PVP_META_INVESTMENT_WORKER_ENABLED':'0'}):
            self.assertEqual(self.page(path)[0], 404)
            home_status, home = self.page('/app')
            self.assertEqual(home_status, 200)
            self.assertNotIn(path, home)
        self.assertEqual(self.page(path)[0], 200)
        self.assertIn(path, self.page('/app')[1])

    def test_authentication_expiry_and_origin(self):
        with patch.object(worker.investment_source, 'catalog_response', return_value={'meta':[]}) as catalog:
            self.assertEqual(self.req('catalog')[0], 401)
            self.assertEqual(self.req('catalog', cookie=self.cookie_a, origin=None)[0], 403)
            self.assertEqual(self.req('catalog', cookie=self.cookie_a, origin='https://unrelated.invalid')[0], 403)
            self.assertEqual(self.req('personal', cookie=self.cookie_a)[0], 404)
            with patch.dict(os.environ, {'PVP_META_INVESTMENT_WORKER_ENABLED':'0'}):
                self.assertEqual(self.req('catalog', cookie=self.cookie_a)[0], 404)
            self.assertEqual(self.req('catalog', cookie=self.cookie_a), (200, {'meta':[]}))
            self.login.revoke(self.cookie_a)
            self.assertEqual(self.req('catalog', cookie=self.cookie_a)[0], 401)
            self.assertEqual(catalog.call_count, 1)

    def test_same_login_can_reopen_other_valid_login_cannot_cancel(self):
        entered, finish, released = Event(), Event(), Event()
        def compute(*args):
            entered.set()
            finish.wait(4)
            raise ValueError('cancelled')
        release = worker.release_compute
        def on_release(token):
            value = release(token)
            released.set()
            return value
        with (patch.object(self.builder, '_compute', side_effect=compute),
              patch.object(worker, 'release_compute', side_effect=on_release),
              patch.object(worker.investment_source, 'load_context', return_value=({}, {}, [], object()))):
            try:
                n, body = self.req('start', cookie=self.cookie_a)
                self.assertEqual(n, 200)
                self.assertTrue(entered.wait(4))
                job = {'job_id':body['job_id']}
                self.assertEqual(self.req('status', job, cookie=self.cookie_a)[0], 200)
                self.assertEqual(self.req('status', job, cookie=self.cookie_b)[0], 404)
                self.assertEqual(self.req('cancel', job, cookie=self.cookie_b)[0], 404)
                self.assertFalse(self.builder._cancel)
                self.assertEqual(self.req('cancel', job, cookie=self.cookie_a)[1], {'cancel_requested':True})
            finally:
                finish.set()
            self.assertTrue(released.wait(4))
        self.assertEqual(self.req('status', job, cookie=self.cookie_a)[1]['status'], 'cancelled')
