"""Bound the public extractor's private IPC (not wired to any HTTP route).

Linux only; the deployment must separately enforce process/network/filesystem
isolation. A process group handles ordinary descendants, not escaped sessions.
"""
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import time

from candidate_commands import PUBLIC_URL
from snapshot_store import MAX_JSON_BYTES

_SCRIPT = Path(__file__).resolve().with_name("acquire-public.cjs")
_TIMEOUT = 25.0
_CLEANUP_TIMEOUT = 2.0


class WorkerUnavailable(RuntimeError):
    """No raw output, path, stderr, URL or environment is included."""


def _unavailable():
    return WorkerUnavailable("public acquisition unavailable")


def _trusted_file(value):
    path = Path(value)
    if not path.is_absolute() or not path.is_file():
        raise _unavailable()
    return str(path.resolve(strict=True))


class PublicWorker:
    """Fail-closed candidate binding; not a working live adapter.

    node/chromium paths must be administrator-controlled installed binaries.
    No caller-provided script, argv or environment is accepted. The fixed
    command is specified here but cannot launch until OS containment is
    implemented and independently verified, including escaped process groups.
    """
    def __init__(self, *, node, chromium):
        try:
            self._node = _trusted_file(node)
            self._chromium = _trusted_file(chromium)
            self._script = _trusted_file(_SCRIPT)
        except (OSError, TypeError, ValueError, RuntimeError):
            raise _unavailable() from None

    def __call__(self, url):
        if type(url) is not str or PUBLIC_URL.fullmatch(url) is None:
            raise _unavailable()
        # Process-group cleanup is insufficient for Playwright descendants
        # that create new sessions. No flag/config value can enable this path.
        raise _unavailable()

    def _fixed_argv(self, url):
        if type(url) is not str or PUBLIC_URL.fullmatch(url) is None:
            raise _unavailable()
        return [self._node, self._script, url]


def _run_with_private_env(argv, chromium, *, timeout=_TIMEOUT, cap=MAX_JSON_BYTES):
    """Synthetic test primitive only; never called by the live binding."""
    try:
        with tempfile.TemporaryDirectory(prefix="dracoviz-worker-") as private_dir:
            env = {
                "HOME": private_dir,
                "TMPDIR": private_dir,
                "XDG_CONFIG_HOME": private_dir,
                "XDG_CACHE_HOME": private_dir,
                "XDG_RUNTIME_DIR": private_dir,
                "CHROMIUM_PATH": chromium,
                "PATH": "/usr/bin:/bin",
                "LANG": "C.UTF-8",
            }
            return _bounded_run(argv, env, cwd=private_dir, timeout=timeout, cap=cap)
    except Exception:
        raise _unavailable() from None


def _bounded_run(argv, env, *, cwd, timeout, cap):
    """Internal seam for synthetic process tests; never accepts client input."""
    if sys.platform != "linux":
        raise _unavailable()
    deadline = time.monotonic() + timeout
    proc = None
    result = None
    try:
        proc = subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, cwd=cwd, env=env,
            close_fds=True, start_new_session=True, shell=False,
        )
        data = bytearray()
        with selectors.DefaultSelector() as sel:
            fd = proc.stdout.fileno()
            os.set_blocking(fd, False)
            sel.register(fd, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise _unavailable()
                if not sel.select(remaining):
                    raise _unavailable()
                try:
                    chunk = os.read(fd, min(65536, cap + 1 - len(data)))
                except BlockingIOError:
                    continue
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > cap:
                    raise _unavailable()
        # Observe exit without reaping: the reserved child PID prevents process
        # group ID reuse before cleanup, including successful leaders whose
        # descendants have closed stdout but are still alive.
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _unavailable()
            info = os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if info is not None:
                if info.si_code != os.CLD_EXITED or info.si_status != 0 or not data:
                    raise _unavailable()
                result = bytes(data)
                break
            time.sleep(min(remaining, 0.01))
    except Exception:
        raise _unavailable() from None
    finally:
        if proc is not None:
            try:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                finally:
                    proc.stdout.close()
                    proc.wait(timeout=_CLEANUP_TIMEOUT)
            except Exception:
                raise _unavailable() from None
    return result
