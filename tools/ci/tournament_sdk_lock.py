"""Write a wheel-only lock and provenance report for one CI interpreter."""
import hashlib
import json
import platform
import re
import subprocess
import sys
import zipfile
from email.parser import BytesParser
from pathlib import Path

PIN = ("3.9.0", "d5366ff26f7849b3c3eaa65b3f2bc9ae8c0c81fee23ed4c1d1dc9e3e5cb9fae9")


def wheel_info(path):
    with zipfile.ZipFile(path) as wheel:
        (metadata,) = [name for name in wheel.namelist() if name.endswith(".dist-info/METADATA")]
        msg = BytesParser().parsebytes(wheel.read(metadata))
    name = re.sub(r"[-_.]+", "-", msg["Name"]).lower()
    version = msg["Version"]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or not re.fullmatch(
        r"[0-9][A-Za-z0-9.!+_-]*", version
    ):
        raise ValueError("invalid wheel metadata")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if name == "google-genai" and (version, digest) != PIN:
        raise ValueError("official google-genai wheel pin mismatch")
    return dict(name=name, version=version, wheel=path.name, sha256=digest)


def main():
    wheelhouse, evidence = map(Path, sys.argv[1:])
    wheels = sorted((wheel_info(p) for p in wheelhouse.glob("*.whl")), key=lambda w: w["name"])
    names = {w["name"] for w in wheels}
    if "google-genai" not in names or len(names) != len(wheels):
        raise ValueError("missing SDK wheel or duplicate package")
    evidence.mkdir(exist_ok=True)
    (evidence / "sdk-ci.lock").write_text(
        "".join(f"{w['name']}=={w['version']} --hash=sha256:{w['sha256']}\n" for w in wheels)
    )
    (evidence / "sdk-ci-provenance.json").write_text(json.dumps({
        "index": "https://pypi.org/simple",
        "os": platform.platform(),
        "python": sys.version,
        "pip": subprocess.check_output([sys.executable, "-m", "pip", "--version"], text=True).strip(),
        "source_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "wheels": wheels,
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
