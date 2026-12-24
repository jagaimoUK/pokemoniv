"""Private source-snapshot prototype. Not wired to an HTTP route or app DB.

The caller must supply a server-verified owner, not an owner from client input.
Every snapshot and correction is scoped to that owner. Raw observations are
preserved; a correction changes only a derived view, not the captured source.
"""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

NATIVE_ID = re.compile(r"[0-9a-f]{12}\Z")
MAX_PLAYERS = 2048
MAX_JSON_BYTES = 6_000_000
MAX_SCORE_ROWS = 16384
TYPES = frozenset("normal fire water electric grass ice fighting poison ground flying psychic bug rock ghost dragon dark steel fairy".split())
WB = {x: "WEATHER_BALL_" + x.upper() for x in ("fire", "ice", "water", "rock", "normal")}


class Invalid(ValueError):
    pass


def _object(value, required, optional=()):
    if type(value) is not dict or not set(required) <= value.keys() <= set(required) | set(optional):
        raise Invalid("unexpected observation fields")


def _text(value, limit, empty=False):
    if type(value) is not str or len(value) > limit or (not empty and not value.strip()) or "\x00" in value:
        raise Invalid("invalid observation text")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise Invalid("invalid observation text") from exc
    return value


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise Invalid("invalid observation number")
    return value


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def canonical_snapshot(value):
    """Validate only the shape; this cannot authenticate third-party facts."""
    _object(value, ("provider", "nativeTournamentId", "title", "declaredPlayers", "players", "rounds"),
            ("bracketCoverage",))
    if value["provider"] != "dracoviz" or type(value["nativeTournamentId"]) is not str or not NATIVE_ID.fullmatch(value["nativeTournamentId"]):
        raise Invalid("unexpected provider or native tournament ID")
    title = _text(value["title"], 300)
    count = _integer(value["declaredPlayers"], 0, MAX_PLAYERS)
    players = value["players"]
    if type(players) is not list or len(players) != count:
        raise Invalid("participant count incomplete")
    clean = []
    for index, player in enumerate(players):
        _object(player, ("snapshotParticipantIndex", "name", "slots"))
        if _integer(player["snapshotParticipantIndex"], 0, MAX_PLAYERS-1) != index:
            raise Invalid("participant index does not match snapshot")
        name = _text(player["name"], 100)
        slots = player["slots"]
        if type(slots) is not list or len(slots) not in (0, 6):
            raise Invalid("partial roster")
        roster = []
        for slot in slots:
            _object(slot, ("species", "cp", "moves", "marks"))
            species = _text(slot["species"], 100)
            cp = slot["cp"]
            if cp is not None:
                _integer(cp, 0, 99999)
            moves = slot["moves"]
            if type(moves) is not list or len(moves) != 3:
                raise Invalid("move slots must have three positions")
            normalized_moves = []
            for move in moves:
                _object(move, ("raw", "type", "label"))
                raw = _text(move["raw"], 100, True)
                label = move["label"]
                expected = None if raw in ("", "None") else raw
                if label != expected or (label is not None and type(label) is not str):
                    raise Invalid("raw move and label differ")
                kind = move["type"]
                if kind is not None and (type(kind) is not str or kind not in TYPES):
                    raise Invalid("unknown move type")
                normalized_moves.append(dict(raw=raw,type=kind,label=label))
            marks = slot["marks"]
            if type(marks) is not list or any(type(m) is not str or m not in ("shadow","purified") for m in marks) or len(marks)>1:
                raise Invalid("ambiguous form marker")
            roster.append(dict(species=species,cp=cp,moves=normalized_moves,marks=marks))
        clean.append(dict(name=name,slots=roster))
    # The source may reorder participants after changing sort settings.
    # Preserve duplicate rows as separate occurrences; never merge by name.
    clean.sort(key=_json)
    for index, player in enumerate(clean):
        player["snapshotParticipantIndex"]=index
    rounds = value["rounds"]
    if type(rounds) is not list or len(rounds)>256:
        raise Invalid("invalid round list")
    normalized_rounds = []
    seen=set()
    total_rows=0
    for round_value in rounds:
        _object(round_value, ("round","rows"))
        number=_integer(round_value["round"],1,256)
        if number in seen:
            raise Invalid("duplicate round")
        seen.add(number)
        rows=round_value["rows"]
        if type(rows) is not list or len(rows)>MAX_PLAYERS:
            raise Invalid("invalid set row list")
        total_rows += len(rows)
        if total_rows > MAX_SCORE_ROWS:
            raise Invalid("too many score rows")
        for row in rows:
            if type(row) is not list or not 1<=len(row)<=16:
                raise Invalid("unrecognized set observation")
            for part in row:
                _text(part,300,True)
        normalized_rounds.append(dict(round=number,rows=rows))
    normalized_rounds.sort(key=lambda x:x["round"])
    has_rows=any(r["rows"] for r in normalized_rounds)
    coverage=value.get("bracketCoverage", "visible_rows" if has_rows else "not_observed")
    if (coverage not in ("visible_rows","not_observed","explicit_no_bracket")
            or (coverage=="visible_rows") != has_rows
            or (coverage=="explicit_no_bracket" and normalized_rounds)):
        raise Invalid("bracket coverage inconsistent")
    snapshot=dict(provider="dracoviz",nativeTournamentId=value["nativeTournamentId"],title=title,
                  declaredPlayers=count,players=clean,rounds=normalized_rounds,bracketCoverage=coverage)
    encoded=_json(snapshot).encode("utf-8")
    if len(encoded)>MAX_JSON_BYTES:
        raise Invalid("snapshot too large")
    return snapshot, encoded


def _row_token(owner,snapshot_id,player):
    # Consistency token for a canonical row, not an authorization credential.
    return hashlib.sha256(_json(dict(owner=owner,snapshot=snapshot_id,participant=player)).encode("utf-8")).hexdigest()


class SnapshotStore:
    """SQLite-backed, append-only revisions with explicit attribution overrides."""
    def __init__(self,path):
        self.path=path
        with closing(self._db()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS dracoviz_snapshots_v1(
              id INTEGER PRIMARY KEY, owner TEXT NOT NULL, event TEXT NOT NULL,
              digest TEXT NOT NULL, imported_at TEXT NOT NULL, payload TEXT NOT NULL,
              UNIQUE(owner,event,digest), UNIQUE(owner,id)
            );
            CREATE TABLE IF NOT EXISTS dracoviz_attribution_v1(
              owner TEXT NOT NULL, snapshot_id INTEGER NOT NULL,
              source_index INTEGER NOT NULL, target_index INTEGER NOT NULL,
              PRIMARY KEY(owner,snapshot_id,source_index),
              UNIQUE(owner,snapshot_id,target_index),
              FOREIGN KEY(owner,snapshot_id) REFERENCES dracoviz_snapshots_v1(owner,id)
            );
            """)

    def _db(self):
        db=sqlite3.connect(self.path,timeout=5)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def import_snapshot(self,owner,value):
        owner=_text(owner,128)
        snapshot, encoded=canonical_snapshot(value)
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self._insert_canonical_in_transaction(db,owner,snapshot,encoded)

    @staticmethod
    def _insert_canonical_in_transaction(db,owner,snapshot,encoded):
        if not db.in_transaction:
            raise Invalid('snapshot insert requires a transaction')
        owner=_text(owner,128)
        digest=hashlib.sha256(encoded).hexdigest()
        event=snapshot['nativeTournamentId']
        prior=db.execute('SELECT id FROM dracoviz_snapshots_v1 WHERE owner=? AND event=? AND digest=?',(owner,event,digest)).fetchone()
        if prior:
            prior_raw,_=SnapshotStore._load(db,owner,prior[0])
            if _json(prior_raw).encode('utf-8')!=encoded:
                raise Invalid('snapshot digest mismatch')
            return dict(snapshot_id=prior[0],duplicate=True)
        inserted=db.execute('INSERT INTO dracoviz_snapshots_v1(owner,event,digest,imported_at,payload) VALUES(?,?,?,?,?)',
            (owner,event,digest,datetime.now(timezone.utc).isoformat(),encoded.decode('utf-8')))
        return dict(snapshot_id=inserted.lastrowid,duplicate=False)

    @staticmethod
    def _load(db,owner,snapshot_id):
        owner=_text(owner,128)
        _integer(snapshot_id,1,2**63-1)
        row=db.execute("SELECT payload,imported_at,event,digest FROM dracoviz_snapshots_v1 WHERE owner=? AND id=?",(owner,snapshot_id)).fetchone()
        if not row:
            raise Invalid("snapshot not found")
        try:
            payload=row[0].encode("utf-8")
            if len(payload)>MAX_JSON_BYTES or hashlib.sha256(payload).hexdigest()!=row[3]:
                raise Invalid("snapshot digest mismatch")
            try:
                raw,encoded=canonical_snapshot(json.loads(row[0]))
            except Invalid:
                raise Invalid("snapshot invalid") from None
            if encoded!=payload or raw["nativeTournamentId"]!=row[2]:
                raise Invalid("snapshot not canonical")
        except (TypeError,AttributeError,UnicodeError,RecursionError,json.JSONDecodeError):
            raise Invalid("snapshot invalid") from None
        return raw,row[1]

    def last_imported_snapshot_id(self,owner,event):
        """Last new revision inserted, not the latest official observation."""
        _text(owner,128)
        if type(event) is not str or not NATIVE_ID.fullmatch(event):
            raise Invalid("invalid native event")
        with closing(self._db()) as db:
            row=db.execute("SELECT id FROM dracoviz_snapshots_v1 WHERE owner=? AND event=? ORDER BY id DESC LIMIT 1",(owner,event)).fetchone()
            return row[0] if row else None

    def assign_roster(self,owner,snapshot_id,source_index,target_index,*,source_token,target_token):
        """Explicit correction only between a captured roster and an empty participant.

        Identical replay is a no-op. Changes or ambiguous targets are not guessed.
        """
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            raw,_=self._load(db,owner,snapshot_id)
            players=raw["players"]
            source_index=_integer(source_index,0,len(players)-1)
            target_index=_integer(target_index,0,len(players)-1)
            if (source_token!=_row_token(owner,snapshot_id,players[source_index])
                    or target_token!=_row_token(owner,snapshot_id,players[target_index])):
                raise Invalid("participant reference does not match saved snapshot")
            if source_index==target_index or len(players[source_index]["slots"])!=6 or players[target_index]["slots"]:
                raise Invalid("attribution target must be an empty captured participant")
            identity=lambda p: (p["name"],p["slots"])
            if any(sum(identity(p)==identity(players[i]) for p in players)!=1 for i in (source_index,target_index)):
                raise Invalid("ambiguous captured participant")
            old=db.execute("SELECT target_index FROM dracoviz_attribution_v1 WHERE owner=? AND snapshot_id=? AND source_index=?",
                           (owner,snapshot_id,source_index)).fetchone()
            if old:
                if old[0]==target_index:
                    return False
                raise Invalid("source already assigned")
            conflict=db.execute("SELECT 1 FROM dracoviz_attribution_v1 WHERE owner=? AND snapshot_id=? AND target_index=?",
                                (owner,snapshot_id,target_index)).fetchone()
            if conflict:
                raise Invalid("target already assigned")
            db.execute("INSERT INTO dracoviz_attribution_v1 VALUES(?,?,?,?)",(owner,snapshot_id,source_index,target_index))
            return True

    def read_snapshot(self,owner,snapshot_id):
        with closing(self._db()) as db, db:
            db.execute("BEGIN")
            return self._read_snapshot_in_transaction(db,owner,snapshot_id)

    @staticmethod
    def _read_snapshot_in_transaction(db,owner,snapshot_id):
        if not db.in_transaction:
            raise Invalid("snapshot read requires a transaction")
        raw,imported_at=SnapshotStore._load(db,owner,snapshot_id)
        overrides=db.execute("SELECT source_index,target_index FROM dracoviz_attribution_v1 WHERE owner=? AND snapshot_id=? ORDER BY source_index",
                             (owner,snapshot_id)).fetchall()
        derived=json.loads(_json(raw["players"]))
        for player in derived:
            player["participantToken"]=_row_token(owner,snapshot_id,player)
        for source,target in overrides:
            derived[target]["slots"]=derived[source]["slots"]
            derived[target]["rosterSourceIndex"]=source
            derived[source]["slots"]=[]
        for player in derived:
            source=player.get("rosterSourceIndex",player["snapshotParticipantIndex"]) if player["slots"] else None
            player["reviewedRosterToken"]=hashlib.sha256(_json(dict(
                row=player["participantToken"],source=source,slots=player["slots"])).encode("utf-8")).hexdigest()
        return dict(snapshot_id=snapshot_id,raw=raw,imported_at=imported_at,observed_at=None,participants=derived,
                    attribution=[dict(source=s,target=t) for s,t in overrides])

def catalog_slot_input(slot):
    """Keep Dracoviz's raw label; map only explicit, verified label variants."""
    cp=slot["cp"]
    if cp is not None and cp<10:
        return "invalid_observed_cp",None
    if (("shadow" in slot["marks"] and "(Shadow)" not in slot["species"])
            or ("purified" in slot["marks"] and "(Shadow)" in slot["species"])):
        return "ambiguous_form",None
    for m in slot["moves"]:
        if m["label"]=="Weather Ball" and m["type"] is not None and m["type"] not in WB:
            return "invalid_observed_move_type",None
        if m["label"]=="Mud-Slap" and m["type"] not in (None,"ground"):
            return "invalid_observed_move_type",None
    def label(move):
        if move["label"]=="Weather Ball" and move["type"] in WB:
            return WB[move["type"]]
        # Provider displays Mud-Slap; the pinned GameMaster calls this Mud Slap.
        # The existing catalog still verifies this canonical ID in the species' legal pool.
        if move["label"]=="Mud-Slap":
            return "MUD_SLAP"
        return move["label"]
    fast,charged1,charged2=(label(x) for x in slot["moves"])
    return None,dict(species=slot["species"],cp=cp,fast=fast,charged1=charged1,charged2=charged2)


def selected_roster_preview(view,index,catalog,*,participant_token,roster_token):
    """Use the existing registry catalog for a selected observed roster only.

    Pure preview: never creates an opponent, saves a roster, or runs analysis.
    The caller must use a freshly read saved view; a future write must revalidate
    the raw row AND reviewed derived roster in its owner-scoped transaction.
    """
    players=view["participants"]
    player=players[_integer(index,0,len(players)-1)]
    if not isinstance(participant_token,str) or participant_token!=player.get("participantToken"):
        raise Invalid("participant reference does not match saved snapshot")
    if not isinstance(roster_token,str) or roster_token!=player.get("reviewedRosterToken"):
        return dict(status="stale_reviewed_roster",slots=None)
    if not player["slots"]:
        return dict(status="roster_unavailable",slots=None)
    output=[]
    for slot in player["slots"]:
        reason,row=catalog_slot_input(slot)
        if reason:
            return dict(status=reason,slots=None)
        output.append(row)
    # RosterCatalog.roster retains its own legality/duplicates/missing rules.
    validated=catalog.roster(output)
    # A typed observation cannot silently resolve to a different known type.
    move_catalog=getattr(catalog,"moves",{})
    for raw,mapped in zip(player["slots"],validated):
        for field,observed in zip(("fast","charged1","charged2"),raw["moves"]):
            known=move_catalog.get(mapped.get(field),{}).get("type")
            if known and observed["type"] and known.casefold()!=observed["type"].casefold():
                return dict(status="invalid_observed_move_type",slots=None)
    return dict(status="catalog_validated_not_calculated", name=player["name"], slots=validated)
