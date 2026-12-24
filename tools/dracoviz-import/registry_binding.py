"""Owner-private adapter; no HTTP route, provider request, or analysis dispatch."""
from contextlib import closing
import hashlib
from pvpoke_tournament_ai import _owner, server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import RosterCatalog, _name, _require_event
from snapshot_store import SnapshotStore, Invalid, selected_roster_preview, _json

class _RegistryStore(SnapshotStore):
    def __init__(self, registry):
        self.registry = registry
        super().__init__(registry.history.path)
    def _db(self):
        db = self.registry._db()
        try:
            db.execute("PRAGMA foreign_keys=ON")
            return db
        except Exception:
            db.close()
            raise

class PrivateDracovizRegistry:
    """Only construct from the server's existing verified Actor, never client data."""
    def __init__(self, registry, actor):
        owner = _owner(actor)
        if owner == _owner(server_actor(private_root_key=True)):
            raise Denied("admin_required", 403)
        self._owner = owner
        self._registry = registry
        self._store = _RegistryStore(registry)
    def import_snapshot(self, value):
        return self._store.import_snapshot(self._owner, value)
    def read_snapshot(self, snapshot_id):
        return self._store.read_snapshot(self._owner, snapshot_id)
    def assign_roster(self, snapshot_id, source_index, target_index, *, source_token, target_token):
        return self._store.assign_roster(self._owner, snapshot_id, source_index, target_index,
                                         source_token=source_token, target_token=target_token)
    def save_reviewed_roster(self, snapshot_id, participant_index, *, participant_token,
                             reviewed_roster_token, alias, event_id=None):
        owner, registry = self._owner, self._registry
        name = _name(alias)
        catalog = RosterCatalog(registry.load_catalog())
        with closing(self._store._db()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS dracoviz_registry_bindings_v1(
                owner TEXT NOT NULL, provider TEXT NOT NULL CHECK(provider='dracoviz'),
                native_event TEXT NOT NULL, snapshot_id INTEGER NOT NULL,
                participant_index INTEGER NOT NULL, participant_token TEXT NOT NULL,
                reviewed_token TEXT NOT NULL, source_index INTEGER NOT NULL,
                event_id TEXT, alias TEXT NOT NULL, opponent TEXT NOT NULL,
                roster TEXT NOT NULL, raw_slots TEXT NOT NULL, mapped_slots TEXT NOT NULL,
                snapshot_digest TEXT NOT NULL,
                PRIMARY KEY(owner,provider,native_event,snapshot_id,participant_index,reviewed_token),
                FOREIGN KEY(owner,snapshot_id) REFERENCES dracoviz_snapshots_v1(owner,id))""")
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            view = self._store._read_snapshot_in_transaction(db, owner, snapshot_id)
            verified = selected_roster_preview(view, participant_index, catalog,
                participant_token=participant_token, roster_token=reviewed_roster_token)
            if verified["status"] != "catalog_validated_not_calculated":
                raise Invalid(verified["status"])
            if event_id is not None:
                _require_event(db, owner, event_id)
            player = view["participants"][participant_index]
            native_event = view["raw"]["nativeTournamentId"]
            digest = hashlib.sha256(_json(view["raw"]).encode("utf-8")).hexdigest()
            row = db.execute("SELECT digest FROM dracoviz_snapshots_v1 WHERE owner=? AND id=?",
                             (owner, snapshot_id)).fetchone()
            if row is None or row[0] != digest:
                raise Invalid("snapshot digest mismatch")
            key = (owner, "dracoviz", native_event, snapshot_id, participant_index, reviewed_roster_token)
            source_index = player.get("rosterSourceIndex", participant_index)
            raw_slots, mapped = _json(player["slots"]), _json(verified["slots"])
            prior = db.execute("""SELECT participant_token,source_index,event_id,alias,opponent,roster,
                       raw_slots,mapped_slots,snapshot_digest FROM dracoviz_registry_bindings_v1
                       WHERE owner=? AND provider=? AND native_event=? AND snapshot_id=?
                        AND participant_index=? AND reviewed_token=?""", key).fetchone()
            if prior is not None:
                pt, si, event, old_alias, opp, rid, raw, old_mapped, old_digest = prior
                if (pt,si,event,old_alias,raw,old_mapped,old_digest) != (
                        participant_token,source_index,event_id,name,raw_slots,mapped,digest):
                    raise Invalid("saved binding differs; explicit review required")
                saved = db.execute("""SELECT r.slots,o.name FROM tournament_rosters_v1 r
                    JOIN tournament_opponents_v1 o ON o.owner=r.owner AND o.id=r.opponent
                    WHERE r.owner=? AND r.id=? AND r.opponent=?""", (owner,rid,opp)).fetchone()
                if saved is None or saved[1] != name or _json(registry._roster(db,owner,rid)) != mapped:
                    raise Invalid("saved binding target unavailable")
                if event_id is not None and not db.execute(
                        "SELECT 1 FROM tournament_workflow_event_rosters_v1 WHERE owner=? AND event_id=? AND roster=?",
                        (owner,event_id,rid)).fetchone():
                    raise Invalid("saved binding event link unavailable")
                return {"opponent_id":opp,"roster_id":rid,"duplicate":True}
            result = registry._save_roster(db, owner, name, verified["slots"])
            registry._link_event_roster(db, owner, event_id, result["roster_id"])
            db.execute("""INSERT INTO dracoviz_registry_bindings_v1(
                    owner,provider,native_event,snapshot_id,participant_index,reviewed_token,
                    participant_token,source_index,event_id,alias,opponent,roster,
                    raw_slots,mapped_slots,snapshot_digest) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (*key,participant_token,source_index,event_id,name,result["opponent_id"],
                     result["roster_id"],raw_slots,mapped,digest))
            return dict(result,duplicate=False)
