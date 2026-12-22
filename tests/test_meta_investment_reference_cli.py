import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = "a" * 40
WRAPPER = r"""
import json, runpy, sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import pvpoke_event_sync
fixture = json.loads(Path("fixture.json").read_text())
def download(url):
    if url.startswith("https://raw.githubusercontent.com/pvpoke/pvpoke/" + "a"*40 + "/src/"):
        key = url.split("/src/", 1)[1]
    elif url.startswith("https://api.github.com/repos/pvpoke/pvpoke/commits?"):
        query = parse_qs(urlsplit(url).query)
        assert query["sha"] == ["a"*40] and query["per_page"] == ["1"]
        key = "history:" + query["path"][0]
    else:
        raise AssertionError("Unexpected I/O: " + url)
    if key not in fixture:
        raise OSError("Synthetic upstream unavailable")
    return fixture[key].encode("utf-8")
pvpoke_event_sync.download = download
sys.argv = ["tools/update_meta_investment_reference.py", *sys.argv[1:]]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class CLI(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "tools").mkdir()
        for name in ("update_meta_investment_reference.py", "pvpoke_event_sync.py"):
            shutil.copy(ROOT / "tools" / name, self.root / "tools" / name)
        self.manifest = self.root / "data/pvpoke_meta_investment_reference.json"
        self.manifest.parent.mkdir()
        self.original = (ROOT / "data/pvpoke_meta_investment_reference.json").read_bytes()
        self.manifest.write_bytes(self.original)
        self.manifest.chmod(0o640)

    def run_cli(self, *args, problem=None, commit=CANDIDATE):
        moves = ["FAST", "A", "B", "PLUS"] + [f"TEST_{i}" for i in range(196)]
        mon = {"speciesId": "example", "fastMoves": ["FAST"], "chargedMoves": ["A", "B"]}
        mega = {**mon, "speciesId": "example_mega", "extraChargedMoves": ["PLUS"]}
        mons = [mon, mega] + [{**mon, "speciesId": f"test{i}"} for i in range(798)]
        if problem == "duplicate species":
            mons[-1]["speciesId"] = "example"
        if problem == "duplicate form":
            mons[-1].update(speciesId="swalotm", tags=["duplicate"])
        if problem == "malformed species":
            mons[-1]["speciesId"] = " bad ID"
        valid = {"speciesId": "example", "fastMove": "FAST", "chargedMoves": ["A", "B"]}
        mega_row = {**valid, "speciesId": "example_mega", "chargedMoves": ["A", "B", "PLUS"]}
        hist = [{"sha": "b"*40, "commit": {"committer": {"date": "2026-12-03T16:12:46Z"}}}]
        def encoded(value):
            return json.dumps(value)
        fixture = {
            "data/gamemaster.json": encoded({"pokemon": mons, "moves": [{"moveId": move} for move in moves]}),
            "js/pokemon/Pokemon.js": "var cpms = [" + ",".join(["0.1"]*100) + "];",
            "data/groups/great.json": encoded([valid, {**valid, "ivs": [0, 1, 2], "level": 22.5}]),
            "data/groups/megagreat.json": encoded([mega_row]),
            "history:src/data/groups/great.json": encoded(hist),
            "history:src/data/groups/megagreat.json": encoded(hist),
        }
        bad_group = "data/groups/megagreat.json"
        bad_history = "history:src/data/groups/megagreat.json"
        if problem == "unavailable league":
            del fixture[bad_group]
        if problem == "empty league":
            fixture[bad_group] = "[]"
        if problem == "invalid moves":
            fixture[bad_group] = encoded([{**mega_row, "chargedMoves": ["A", "B", "MISSING"]}])
        if problem == "duplicate opponent":
            fixture[bad_group] = encoded([mega_row, mega_row])
        if problem == "invalid IV":
            fixture[bad_group] = encoded([{**mega_row, "ivs": [False, 1, 2]}])
        if problem == "regular mega":
            fixture["data/groups/great.json"] = encoded([mega_row])
        if problem == "missing history":
            fixture[bad_history] = "[]"
        if problem == "naive time":
            fixture[bad_history] = encoded([{"sha": "b"*40, "commit": {"committer": {"date": "2026-12-03"}}}])
        if problem == "duplicate media key":
            fixture[bad_group] = '[{"speciesId":"example","speciesId":"example_mega"}]'
        (self.root / "fixture.json").write_text(encoded(fixture))
        result = subprocess.run([sys.executable, "-c", WRAPPER, commit, *args], cwd=self.root,
                                env={**os.environ, "PYTHONPATH": str(self.root/"tools"),
                                     "PYTHONDONTWRITEBYTECODE": "1"},
                                capture_output=True, text=True, timeout=15)
        return result, fixture

    def test_preview_and_atomic_apply(self):
        preview, _ = self.run_cli()
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertIn("Preview only", preview.stdout)
        self.assertEqual(self.manifest.read_bytes(), self.original)
        before_file = self.manifest.stat()
        apply, fixture = self.run_cli("--apply")
        self.assertEqual(apply.returncode, 0, apply.stderr)
        new = json.loads(self.manifest.read_bytes())
        self.assertEqual(new["current"]["commit"], CANDIDATE)
        self.assertEqual(new["previous"], json.loads(self.original)["current"])
        self.assertEqual(new["leagues"]["great"]["opponents"][1]["level_override"], 22.5)
        self.assertEqual(new["leagues"]["great_mega"]["opponents"][0]["charged3"], "PLUS")
        self.assertEqual(new["leagues"]["great_mega"]["source_sha256"],
                         hashlib.sha256(fixture["data/groups/megagreat.json"].encode()).hexdigest())
        self.assertEqual(stat.S_IMODE(self.manifest.stat().st_mode), 0o640)
        self.assertEqual(list(self.manifest.parent.glob(".*")), [])
        self.assertNotEqual(before_file.st_ino, self.manifest.stat().st_ino)
        first_inode = self.manifest.stat().st_ino
        repeat, _ = self.run_cli("--apply")
        self.assertEqual(repeat.returncode, 0, repeat.stderr)
        self.assertEqual(first_inode, self.manifest.stat().st_ino)
        self.assertEqual(new, json.loads(self.manifest.read_bytes()))

    def test_no_write_on_failed_inputs(self):
        for problem in ("duplicate species", "duplicate form", "malformed species", "unavailable league",
                        "empty league", "missing history", "naive time", "invalid moves", "invalid IV",
                        "duplicate opponent", "duplicate media key", "regular mega"):
            with self.subTest(problem=problem):
                rejected, _ = self.run_cli("--apply", problem=problem)
                self.assertEqual(rejected.returncode, 2, rejected.stderr)
                self.assertIn("Reference update rejected:", rejected.stderr)
                self.assertEqual(self.manifest.read_bytes(), self.original)
                self.assertEqual(list(self.manifest.parent.glob(".*")), [])

    def test_rejects_unpinned_or_partial_season(self):
        for commit, fields in (("deadbeef", ()), (CANDIDATE, ("--season", "Partial"))):
            rejected, _ = self.run_cli("--apply", *fields, commit=commit)
            self.assertEqual(rejected.returncode, 2, rejected.stderr)
            self.assertEqual(self.manifest.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()
