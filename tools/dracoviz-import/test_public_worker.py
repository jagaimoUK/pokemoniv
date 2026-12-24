"""Synthetic subprocess tests; no Playwright, provider or network."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from public_worker import PublicWorker, WorkerUnavailable, _bounded_run, _run_with_private_env

URL = "https://www.dracoviz.gg/en/tournament/0123456789ab"
ERROR = "public acquisition unavailable"


@unittest.skipUnless(sys.platform == "linux", "Linux process-group adapter")
class PublicWorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cwd = self.tmp.name
        self.env = {"PATH": "/usr/bin:/bin"}

    def run_code(self, code, *, timeout=1.5, cap=128):
        return _bounded_run([sys.executable, "-c", code], self.env,
                            cwd=self.cwd, timeout=timeout, cap=cap)

    def assert_generic(self, code, **options):
        with self.assertRaises(WorkerUnavailable) as err:
            self.run_code(code, **options)
        self.assertEqual(str(err.exception), ERROR)

    def test_exact_cap_and_success(self):
        self.assertEqual(self.run_code("import sys; sys.stdout.buffer.write(b'x'*128)"),
                         b"x" * 128)

    def test_output_over_cap(self):
        self.assert_generic("import sys; sys.stdout.buffer.write(b'x'*5000000)")

    def test_empty_and_nonzero_are_generic(self):
        self.assert_generic("pass")
        self.assert_generic("import sys; print('SECRET', file=sys.stderr); print('partial'); sys.exit(2)")

    def test_timeout_even_after_stdout_closed(self):
        start = time.monotonic()
        self.assert_generic("import os,time; os.close(1); time.sleep(5)", timeout=.25)
        self.assertLess(time.monotonic() - start, 2)

    def test_timeout_while_waiting_for_stdout(self):
        start = time.monotonic()
        self.assert_generic("import time; time.sleep(5)", timeout=.25)
        self.assertLess(time.monotonic() - start, 2)

    def test_success_kills_lingering_group_child(self):
        marker = Path(self.cwd, "escaped")
        code = ("import os, time; pid=os.fork()\n"
                "if not pid:\n"
                " os.close(1); time.sleep(.6); "
                f"open({str(marker)!r},'w').write('unexpected'); os._exit(0)\n"
                "print('ok', flush=True); os._exit(0)\n")
        self.assertEqual(self.run_code(code), b"ok\n")
        time.sleep(.8)
        self.assertFalse(marker.exists())

    def test_timeout_kills_child_holding_stdout(self):
        marker = Path(self.cwd, "escaped")
        code = ("import os,time; pid=os.fork()\n"
                "if not pid:\n"
                " time.sleep(.6); "
                f"open({str(marker)!r},'w').write('unexpected'); os._exit(0)\n"
                "print('ok',flush=True); os._exit(0)\n")
        self.assert_generic(code, timeout=.25)
        time.sleep(.6)
        self.assertFalse(marker.exists())

    def test_fixed_args_private_temp_and_no_inherited_credentials(self):
        script = Path(self.cwd, "synthetic_worker.py")
        script.write_text(
            "import os,sys,json\n"
            "assert len(sys.argv)==2\n"
            "assert os.environ.get('SECRET_TEST') is None\n"
            "assert os.environ.get('NODE_OPTIONS') is None\n"
            "assert os.getcwd()==os.environ['HOME']==os.environ['TMPDIR']\n"
            "print(json.dumps({'url':sys.argv[1],'temp':os.getcwd()}))\n")
        with patch("public_worker._SCRIPT", script), patch.dict(
                os.environ, {"SECRET_TEST":"never pass", "NODE_OPTIONS":"never pass"}):
            worker = PublicWorker(node=sys.executable, chromium=sys.executable)
            import json
            result = json.loads(_run_with_private_env(worker._fixed_argv(URL),
                sys.executable, timeout=1.5, cap=4096))
            self.assertEqual(result["url"], URL)
            self.assertFalse(Path(result["temp"]).exists())

    def test_reject_untrusted_url_without_launch(self):
        worker = PublicWorker(node=sys.executable, chromium=sys.executable)
        with patch("public_worker._bounded_run") as launch:
            for url in (URL + "\n", URL + "?x=1", URL.replace("https","http"),
                        URL.replace("www.dracoviz.gg","localhost"), None, ["x"]):
                with self.assertRaises(WorkerUnavailable): worker(url)
            launch.assert_not_called()

    def test_bad_configuration_and_launch_failure(self):
        with self.assertRaises(WorkerUnavailable):
            PublicWorker(node="node", chromium=sys.executable)
        worker = PublicWorker(node=sys.executable, chromium=sys.executable)
        with patch("public_worker._bounded_run", side_effect=OSError("private path")):
            with self.assertRaisesRegex(WorkerUnavailable, "^public acquisition unavailable$"):
                _run_with_private_env(worker._fixed_argv(URL), sys.executable, timeout=1, cap=128)

    def test_live_binding_fails_closed_even_with_valid_configuration(self):
        worker = PublicWorker(node=sys.executable, chromium=sys.executable)
        with patch("public_worker._run_with_private_env") as launch:
            with self.assertRaisesRegex(WorkerUnavailable, "^public acquisition unavailable$"):
                worker(URL)
            launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
