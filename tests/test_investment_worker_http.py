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

import pvpoke_meta_investment as investment
import pvpoke_web as worker


class InvestmentWorkerHTTP(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), worker.Handler)
        self.server_thread = Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server_thread.join, 4)  # shutdown runs first
        self.addCleanup(self.server.shutdown)
        self.w = Path(self.enterContext(TemporaryDirectory()))
        self.builder = investment.InvestmentBuilder(self.w)
        self.enterContext(patch.dict(os.environ, {'PVP_META_INVESTMENT_WORKER_ENABLED': '1', 'PVP_ENGINE': 'direct'}))
        self.enterContext(patch.multiple(worker, WORK=self.w, INVESTMENT=self.builder,
                         PARTY=worker.PartyBuilder(self.w), COMPUTE_OWNER=None, BATTLE_RUNNING=False, INVESTMENT_JOB_SCOPES={},
                         STATUS={'state': 'idle', 'logs': deque()}))

    def post(self, action, payload=None, token=True, origin=None, scope="a"*64):
        h = {'Content-Type': 'application/json'}
        if token:
            h['X-PvPoke-Token'] = worker.TOKEN
        if scope is not None:
            h['X-PvPoke-Investment-Scope'] = scope
        if origin:
            h['Origin'] = origin
        c = HTTPConnection(*self.server.server_address, timeout=4)
        self.addCleanup(c.close)
        c.request('POST', investment.API_PATH+action, json.dumps(payload or {}), h)
        rs = c.getresponse()
        return rs.status, json.loads(rs.read())

    def test_gate_and_routes(self):
        with patch.dict(os.environ, {'PVP_META_INVESTMENT_WORKER_ENABLED':'0'}):
            self.assertEqual(self.post('catalog')[0], 404)
        self.assertEqual(self.post('catalog', token=False)[0], 403)
        self.assertEqual(self.post('catalog', scope=None)[0], 403)
        self.assertEqual(self.post('catalog', scope='invalid')[0], 403)
        self.assertEqual(self.post('catalog', origin='https://unrelated.invalid')[0], 403)
        self.assertEqual(self.post('personal')[0], 404)
        self.assertEqual(self.post('unknown')[0], 404)
        with patch.object(worker.investment_source, 'catalog_response', return_value={'meta': []}):
            self.assertEqual(self.post('catalog'), (200, {'meta': []}))

    def test_failed_data_preparation_releases_compute_reservation(self):
        with patch.object(worker.investment_source, 'load_context', side_effect=OSError('fixture path')):
            self.assertEqual(self.post('start'), (503, {'error': 'investment_unavailable'}))
        self.assertIsNone(worker.COMPUTE_OWNER)
        self.assertEqual(worker.STATUS['state'], 'idle')

    def test_worker_reserves_once_and_releases_when_cancelled(self):
        entered, finish, released = Event(), Event(), Event()
        release = worker.release_compute
        def compute(*args):
            entered.set()
            finish.wait(4)
            raise ValueError('cancelled')
        def on_release(token):
            rc = release(token)
            released.set()
            return rc
        with (patch.object(self.builder, '_compute', side_effect=compute),
             patch.object(worker, 'release_compute', side_effect=on_release),
             patch.object(worker.investment_source, 'load_context', return_value=({}, {}, [], object()))):
            try:
                status, response = self.post('start')
                self.assertEqual(status, 200)
                jid = response['job_id']
                self.assertTrue(entered.wait(4))
                self.assertEqual(self.post('start')[0], 409)
                self.assertIsNone(worker.try_reserve_compute('battle'))
                self.assertEqual(self.post('status', {'job_id': jid})[1]['status'], 'queued')
                unknown = (404, {'error': 'job_not_found'})
                self.assertEqual(self.post('status', {'job_id': jid}, scope='b'*64), unknown)
                self.assertEqual(self.post('cancel', {'job_id': jid}, scope='b'*64), unknown)
                self.assertEqual(self.post('status', {'job_id': 'f'*32}), unknown)
                self.assertFalse(self.builder._cancel)
                self.assertEqual(self.post('cancel', {'job_id': jid})[1], {'cancel_requested': True})
            finally:
                finish.set()
            self.assertTrue(released.wait(4))
        self.assertEqual(self.post('status', {'job_id': jid})[1]['status'], 'cancelled')
        self.assertIsNone(worker.COMPUTE_OWNER)
        self.assertEqual(worker.STATUS['state'], 'idle')

    def test_absent_owner_mapping_fails_closed(self):
        self.assertEqual(self.post("status", {"job_id": "c"*32}),
                         (404, {"error": "job_not_found"}))
        self.assertEqual(self.post("cancel", {"job_id": []}),
                         (404, {"error": "job_not_found"}))

    def test_expired_result_with_retained_owner_mapping_is_not_retried(self):
        jid = "d"*32
        worker.INVESTMENT_JOB_SCOPES[jid] = "a"*64
        self.assertEqual(self.post("status", {"job_id": jid}),
                         (404, {"error": "job_not_found"}))

    def test_bad_bundled_reference_is_503_without_owning_busy_state(self):
        with (patch.object(worker.investment_source, 'catalog_response', side_effect=OSError('absent')),
              patch.object(worker.investment_source, 'load_context', side_effect=ValueError('hash mismatch'))):
            failure = (503, {'error': 'investment_unavailable'})
            self.assertEqual(self.post('catalog'), failure)
            self.assertEqual(self.post('start'), failure)
        self.assertIsNone(worker.COMPUTE_OWNER)
        self.assertEqual(worker.STATUS['state'], 'idle')
