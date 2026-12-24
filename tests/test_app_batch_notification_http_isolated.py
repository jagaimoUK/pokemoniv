"""Isolated HTTP dispatch/CSP methods; no application imports, credentials or network."""
import ast
import base64
import hashlib
import io
import re
from pathlib import Path
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ast.parse((ROOT / 'pvpoke_mcp_remote.py').read_text())
APP = ast.parse((ROOT / 'pvpoke_app_ui.py').read_text())
HTML = next(ast.literal_eval(a.value) for a in APP.body
            if isinstance(a, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'HTML' for t in a.targets))
HANDLER = next(n for n in SOURCE.body if isinstance(n, ast.ClassDef) and n.name == 'Handler')
METHODS = [n for n in HANDLER.body if isinstance(n, ast.FunctionDef) and n.name in {'do_GET','app_page','html_policy'}]


class ResponseFixture:
    def __init__(self, path, allow=True):
        self.path, self.allow = path, allow
        self.wfile = io.BytesIO()
        self.response_headers = {}
        self.status = None
        self.budget = None

    def send_response(self, status):
        self.status = status

    def send_header(self, key, value):
        self.response_headers[key] = value

    def end_headers(self):
        pass

    def rate_allowed(self, bucket, count, seconds):
        self.budget = (bucket, count, seconds)
        if not self.allow:
            self.send_response(429)
        return self.allow

    def respond(self, status, _):
        self.send_response(status)


env = dict(ResponseFixture=ResponseFixture, re=re, hashlib=hashlib, base64=base64,
           MISSING_PAGE_PATH='/app/missing', SANDBOX_PAGE_PATH='/app/sandbox',
           team_battle=SimpleNamespace(PAGE_PATH='/app/team-battle'),
           missing_enabled=lambda:False, sandbox_enabled=lambda:False,
           browser_migration=SimpleNamespace(page=lambda:'<html>migration</html>'),
           FAST_COUNT_ASSETS={}, APP_HTML=HTML)
# Execute only the actual dispatch/page/policy methods to avoid startup side effects.
cls = ast.ClassDef(name='ExactHandler', bases=[ast.Name(id='ResponseFixture', ctx=ast.Load())],
                   keywords=[], body=METHODS, decorator_list=[], type_params=[])
exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), '<isolated-methods>', 'exec'), env)
ExactHandler = env['ExactHandler']


class NotificationHttpIsolated(unittest.TestCase):
    def dispatch(self, path, allow=True):
        h = ExactHandler(path, allow)
        h.do_GET()
        return h

    def test_app_entry_aliases_have_permission_only_for_same_origin_worker(self):
        for path in ('/', '/app', '/app?tool=low-score'):
            with self.subTest(path=path):
                h = self.dispatch(path)
                self.assertEqual(h.status, 200)
                self.assertIn(b'id="batchNotifyEnable"', h.wfile.getvalue())
                csp = h.response_headers['Content-Security-Policy']
                self.assertIn("worker-src 'self';", csp)
                self.assertIn("default-src 'none';", csp)
                self.assertIn("object-src 'none';", csp)
                self.assertIn("frame-ancestors 'none';", csp)

    def test_other_page_does_not_gain_worker_permission(self):
        h = self.dispatch('/app/migration')
        self.assertEqual(h.status, 200)
        self.assertNotIn('worker-src', h.response_headers['Content-Security-Policy'])

    def test_exact_script_is_inert_and_narrowly_scoped(self):
        h = self.dispatch('/app/selection-notification/worker.js')
        self.assertEqual(h.status, 200)
        self.assertEqual(h.budget, ('public-reader-get', 120, 60))
        self.assertEqual(h.response_headers['Content-Type'], 'application/javascript; charset=utf-8')
        self.assertEqual(h.response_headers['Cache-Control'], 'no-store')
        self.assertEqual(h.response_headers['X-Content-Type-Options'], 'nosniff')
        self.assertNotIn('Service-Worker-Allowed', h.response_headers)
        self.assertEqual(h.wfile.getvalue(), b'// Selection completion notification registration only.\n')
        self.assertEqual(int(h.response_headers['Content-Length']), len(h.wfile.getvalue()))
        for path in ('/app/selection-notification/worker.js?x=1',
                     '/app/selection-notification/worker.js/extra',
                     '/app/worker.js'):
            self.assertEqual(self.dispatch(path).status, 405)
        self.assertEqual(self.dispatch('/app/selection-notification/worker.js', False).status, 429)


if __name__ == '__main__':
    unittest.main()
