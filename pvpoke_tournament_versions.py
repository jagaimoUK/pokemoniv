"""Private calculation identity shared by tournament workers and receipts."""
from hashlib import sha256
import os
from pathlib import Path

from pvpoke_calculation_version import CALCULATION_FILES, content_hash
from pvpoke_tournament_ai import digest

ROOT = Path(__file__).resolve().parent

API_PATH = "/api/tournament/calculation-version"
CP_FILES = (*CALCULATION_FILES, "pvpoke_tournament_cp_evidence.py", "pvpoke_child_env.py",
            "pvpoke_web.py", "pvpoke_data_snapshot.py", "pvpoke_tournament_cp_projection.py")
ROLES_FILES = (*CP_FILES, "pvpoke_tournament_roles.py", "pvpoke_party_dynamic.py",
               "pvpoke_dynamic_policy_pairing.py", "pvpoke_party_continuity.py",
               "pvpoke_party_core.py", "pvpoke_party_search.py", "pvpoke_party_backend.py",
               "pvpoke_rl_team_preview.py", "pvpoke_team_battle.py", "pvpoke_app_catalog.py")
WORKER_FILES = ("pvpoke_party_continuity.js", "pvpoke_party_cpu.js",
                "pvpoke_party_native.js", "pvpoke_switch_catch_observer.js")


class UnavailableData(ValueError):
    """The installed data do not match the approved snapshot."""


def worker_digest(worker=ROOT / WORKER_FILES[0]):
    # Keep the existing construction-cache key, including its byte order.
    return sha256(worker.read_bytes() + b"".join(worker.with_name(name).read_bytes()
                  for name in WORKER_FILES[1:])).hexdigest()


def revisions(native_revision, seed, ruleset):
    native_source = (ROOT / "vendor/pvpoke").resolve() / "src/js"
    matrix_source = Path(os.environ.get("PVP_PVPOKE_SOURCE") or native_source.parents[1]).resolve() / "src/js"

    def source_version(source):
        if not (source / "battle/Battle.js").is_file():
            raise OSError("Battle source unavailable")
        return digest([(str(p.relative_to(source)), content_hash(p))
                       for p in sorted(source.rglob("*.js")) if p.is_file()])

    matrix = source_version(matrix_source)
    native = matrix if native_source == matrix_source else source_version(native_source)
    shared = [native_revision, matrix, native]
    return {
        "cp_revision": digest([shared, [(name, content_hash(ROOT / name)) for name in CP_FILES]]),
        "roles_revision": digest([shared, worker_digest(), seed, ruleset,
                                  [(name, content_hash(ROOT / name)) for name in ROLES_FILES]]),
    }


def dataset(master, cpms):
    # The same parsed payloads used by both workers, independent of JSON formatting.
    return digest([master, list(cpms)])


def catalog_version(catalog):
    return digest(catalog)
