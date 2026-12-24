"""Private read-only preview. No live route, fetch, or analysis dispatch."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3
from pvpoke_tournament_ai import _owner, server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_gateway import decode
from pvpoke_tournament_registry import RosterCatalog, Invalid as RegistryInvalid
from snapshot_store import SnapshotStore, Invalid, selected_roster_preview, MAX_PLAYERS

TOKEN = re.compile(r"[0-9a-f]{64}\Z")
OP = "preview-dracoviz-reviewed-roster"
FIELDS = {"operation","snapshot_id","participant_index","participant_token","reviewed_roster_token"}


def validate_preview_args(args):
    if (set(args) != FIELDS or args["operation"] != OP
            or type(args["snapshot_id"]) is not int or not 1 <= args["snapshot_id"] <= 2**53-1
            or type(args["participant_index"]) is not int or not 0 <= args["participant_index"] < MAX_PLAYERS
            or any(type(args[k]) is not str or not TOKEN.fullmatch(args[k]) for k in ("participant_token","reviewed_roster_token"))):
        raise Denied("invalid_input",400)

def preview_request(registry, actor, raw, *, catalog):
    """Receive a server-authenticated Actor and server-controlled catalog only."""
    owner = _owner(actor)
    if owner == _owner(server_actor(private_root_key=True)):
        raise Denied("admin_required",403)
    args = decode(raw)
    validate_preview_args(args)
    path = registry.history.path
    if not isinstance(path,Path) or not path.is_absolute() or path.is_symlink():
        raise Denied("snapshot_unavailable",503)
    if not path.is_file():
        raise Denied("snapshot_not_found",404)
    sid,i = args["snapshot_id"],args["participant_index"]
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=2)) as db,db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            view = SnapshotStore._read_snapshot_in_transaction(db,owner,sid)
            result = selected_roster_preview(view,i,RosterCatalog(catalog),
                participant_token=args["participant_token"],roster_token=args["reviewed_roster_token"])
            if result["status"] == "stale_reviewed_roster":
                raise Denied("stale_reviewed_roster",409)
            if result["status"] != "catalog_validated_not_calculated":
                return {"status":result["status"],"slots":None}
            participant = view["participants"][i]
            return {"status":result["status"],"provider":"dracoviz","nativeTournamentId":view["raw"]["nativeTournamentId"],
                    "snapshot_id":sid,"participant_index":i,"source_index":participant.get("rosterSourceIndex",i),
                    "name":result["name"],"slots":result["slots"],"observed_slots":participant["slots"]}
    except Invalid as exc:
        if str(exc) == "snapshot not found":
            raise Denied("snapshot_not_found",404) from None
        if str(exc) in ("snapshot digest mismatch","snapshot not canonical","snapshot invalid"):
            raise Denied("snapshot_unavailable",503) from None
        raise Denied("invalid_input",400) from None
    except RegistryInvalid:
        raise Denied("catalog_validation_failed",422) from None
    except (OSError,sqlite3.Error,TypeError,KeyError,IndexError,AttributeError):
        raise Denied("snapshot_unavailable",503) from None
