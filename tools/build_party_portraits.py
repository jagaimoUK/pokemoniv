"""Build-only static illustrations for the authenticated party report.

Fetch the same official-artwork data as the reference, never a user's individual
roster. No upstream executable code, Git objects or original files in runtime.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import tempfile

REVISION = "d7b009d97244ac1454f6ef44ed808ad5b9f8edab"
TREE = "sprites/pokemon/other/official-artwork"
SOURCE = "https://github.com/PokeAPI/sprites.git"


def render(pair):
    name, data = pair
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Unexpected portrait format")
    subprocess.run(["cwebp", "-quiet", "-resize", "96", "96", "-q", "90",
                    "-o", "/portraits/" + name + ".webp", "--", "-"], input=data, check=True, stderr=subprocess.PIPE)


def build():
    Path("/portraits").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        def git(*args, data=None):
            return subprocess.check_output(["git", *args], cwd=folder, input=data, timeout=120)

        git("init", "-q")
        git("remote", "add", "origin", SOURCE)
        git("config", "remote.origin.promisor", "true")
        git("config", "remote.origin.partialclonefilter", "blob:none")
        git("fetch", "--no-tags", "--filter=blob:none", "--depth=1", "origin", REVISION)
        rows = git("ls-tree", REVISION + ":" + TREE).decode().splitlines()
        files = [(parts[2], parts[3][:-4]) for line in rows if len(parts := line.split()) == 4
                 and parts[:2] == ["100644", "blob"] and re.fullmatch(r"[1-9]\d{0,4}\.png", parts[3])]
        if not 1000 <= len(files) <= 2000:
            raise ValueError("Incomplete portrait tree")
        with ThreadPoolExecutor(max_workers=4) as workers:
            for start in range(0, len(files), 192):
                batch = files[start:start+192]
                ids = "".join(sha+"\n" for sha, _ in batch).encode()
                git("fetch", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules",
                    "--filter=blob:none", "origin", "--stdin", data=ids)
                content = git("cat-file", "--batch", data=ids)
                pos, images = 0, []
                for sha, name in batch:
                    end = content.index(b"\n", pos)
                    key, kind, size = content[pos:end].decode().split()
                    if key != sha or kind != "blob" or not 0 < int(size) < 2_000_000:
                        raise ValueError("Bad portrait")
                    pos = end + 2 + int(size)
                    images.append((name, content[end+1:pos-1]))
                list(workers.map(render, images))


if __name__ == "__main__":
    build()
