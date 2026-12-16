"""Private, append-only opponent registry; never forwards input to a provider."""
from collections import defaultdict
from contextlib import closing
import csv
import io
import json
import re
import secrets
import sqlite3
import unicodedata

from pvpoke_tournament_ai import _owner
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_history import TournamentHistory, validate_alias

OPERATIONS = frozenset({"list-opponents", "save-roster", "list-series", "save-game", "import-rosters", "import-games"})
FIELDS = ("species", "fast", "charged1", "charged2")
MAX_OPPONENTS, MAX_ROSTERS, MAX_SERIES = 64, 12, 64
ID = re.compile(r"[0-9a-f]{32}\Z")
UNKNOWN = ("", "?", "不明", None)
OUTCOMES = {"win": "win", "勝ち": "win", "勝": "win", "loss": "loss", "負け": "loss",
            "負": "loss", "draw": "draw", "引分": "draw", "引き分け": "draw"}


class Invalid(ValueError):
    def __init__(self, message, row=0):
        super().__init__(message)
        self.row = row


def norm(value):
    return unicodedata.normalize("NFKC", value).strip().casefold()


def _aliases(raw, field, table):
    if raw in UNKNOWN:
        return None
    if type(raw) is not str or len(raw) > 100:
        raise Invalid(field + "を確認してください")
    key = norm(raw)
    matches = table.get(key, set())
    if len(matches) != 1:
        raise Invalid(field + "を特定できません。正式な種・形態または技を指定してください")
    return next(iter(matches))


def _index(rows, fields):
    result = defaultdict(set)
    for key, row in rows.items():
        if type(key) is not str or type(row) is not dict:
            continue
        names = [key, *[row.get(field) for field in fields]]
        if "aliases" in fields and type(row.get("aliases")) is list:
            names.extend(row["aliases"])
        for label in names:
            if type(label) is str and label:
                result[norm(label)].add(key)
    return result


class RosterCatalog:
    def __init__(self, catalog):
        if type(catalog) is not dict or catalog.get("ready") is not True or type(catalog.get("species")) is not dict:
            raise Denied("catalog_unavailable", 503)
        self.species = catalog["species"]
        self.index = _index(self.species, ("name", "aliases"))
        self.moves = catalog.get("moves", {})

    def resolve_species(self, raw):
        if type(raw) is str and raw in self.species:
            return raw
        return _aliases(raw, "ポケモン", self.index)

    def slot(self, value):
        if type(value) is not dict or not {"species"} <= value.keys() <= set(FIELDS):
            raise Invalid("ポケモンの枠を確認してください")
        species = self.resolve_species(value["species"])
        if species is None:
            raise Invalid("ポケモンの種・形態が必要です")
        entry = self.species[species]
        result = {"species": species}
        for field in FIELDS[1:]:
            legal = entry.get("fastMoves" if field == "fast" else "chargedMoves", ())
            raw = value.get(field)
            table = {k: self.moves.get(k, {}) for k in legal}
            result[field] = raw if type(raw) is str and raw in table else _aliases(
                raw, "通常技" if field == "fast" else "ゲージ技", _index(table, ("name", "name_ja", "ja", "english", "japanese", "moveName")))
        if result["charged1"] is not None and result["charged1"] == result["charged2"]:
            raise Invalid("同じゲージ技が重複しています")
        return result

    def roster(self, slots):
        if type(slots) is not list or len(slots) != 6:
            raise Invalid("ポケモンを6体指定してください")
        output = []
        for i, slot in enumerate(slots, 1):
            try:
                output.append(self.slot(slot))
            except Invalid as exc:
                raise Invalid(f"{i}枠目：{exc}") from None
        if len({slot["species"] for slot in output}) != 6:
            raise Invalid("同じ種・形態が重複しています")
        return output


def _name(value):
    try:
        name = validate_alias(value)
    except Denied:
        raise Invalid("相手名を確認してください") from None
    if not name:
        raise Invalid("相手名が必要です")
    return name


def _rows(raw, limit):
    if type(raw) is not str or not 0 < len(raw.encode("utf-8")) <= 18000:
        raise Invalid("CSVの長さを確認してください")
    source = csv.reader(io.StringIO(raw.lstrip("\ufeff"), newline=""), strict=True)
    result = []
    try:
        for row in source:
            if any(x.strip() for x in row):
                if len(result) >= limit or any(len(x)>500 for x in row):
                    raise Invalid("行数または項目が上限を超えています", source.line_num)
                result.append((source.line_num, [x.strip() for x in row]))
    except csv.Error:
        raise Invalid("CSVの引用符を確認してください", source.line_num) from None
    if not result:
        raise Invalid("CSVが空です")
    return result


def parse_rosters(raw, catalog):
    rows = _rows(raw, MAX_OPPONENTS * 6 + 1)
    first = [norm(x) for x in rows[0][1]]
    legacy = first in (["相手名", "ポケモン名", "通常技", "ゲージ技1", "ゲージ技2"],
                       ["opponent", "species", "fast", "charged1", "charged2"])
    if legacy or first[0] in ("相手名", "opponent"):
        rows = rows[1:]
    if not rows:
        raise Invalid("編成行がありません")
    if legacy:
        groups = {}
        for lineno, row in rows:
            if len(row) != 5:
                raise Invalid("旧形式は5列です", lineno)
            group = groups.setdefault(row[0], (lineno, [row[0]]))
            group[1].append("|".join(row[1:]))
        rows = list(groups.values())
    output = []
    errors = []
    for lineno, row in rows:
        try:
            if len(row) != 7:
                raise Invalid("相手名とポケモン6体の計7列を入力してください")
            slots = []
            for cell in row[1:]:
                parts = cell.split("|")
                if len(parts) > 4:
                    raise Invalid("各ポケモンは 種名|通常技|ゲージ技1|ゲージ技2 です")
                slots.append(dict(zip(FIELDS, (p.strip() for p in parts))))
            output.append({"name": _name(row[0]), "slots": catalog.roster(slots)})
        except Invalid as exc:
            errors.append({"row": lineno, "message": str(exc)})
    return output, errors


def _game(lead, bench, outcome):
    if type(bench) is not list or len(bench) != 2:
        raise Invalid("控え2枠を指定してください。不明は未選択で構いません")
    indices = [x for x in [lead, *bench] if x is not None]
    if any(type(x) is not int or not 0 <= x < 6 for x in indices) or len(set(indices)) != len(indices):
        raise Invalid("登録された6体から同じ枠を重複せず指定してください")
    if outcome is not None and outcome not in ("win", "loss", "draw"):
        raise Invalid("勝敗を確認してください")
    return {"lead": lead, "bench": sorted(bench, key=lambda v: 6 if v is None else v), "outcome": outcome}


def parse_games(raw, slots, catalog):
    rows = _rows(raw, 65)
    if norm(rows[0][1][0]) in ("先発", "lead", "セット番号", "series", "試合番号", "game"):
        rows = rows[1:]
    if not rows:
        raise Invalid("試合行がありません")
    selected = {row["species"]: i for i, row in enumerate(slots)}
    result, errors = [], []
    for lineno, values in rows:
        try:
            if len(values) in (3, 4):
                series, game, parts = None, None, values
            elif len(values) in (5, 6):
                series, game, *parts = values
                if series in ("", "?") or game in ("", "?"):
                    # Kept in legacy v1 manual CSV; never infer a BO3 identity.
                    raise Invalid("セット・試合不明の旧CSVは従来の入力欄を使ってください")
                if not re.fullmatch(r"[0-9]{1,2}", series) or not 1 <= int(series) <= 64 or game not in ("1", "2", "3"):
                    raise Invalid("セット番号は1〜64、試合番号は1〜3です")
                series, game = int(series), int(game)
            else:
                raise Invalid("先発,控え1,控え2,勝敗（任意）を指定してください")
            picks = []
            for raw_pick in parts[:3]:
                if raw_pick in UNKNOWN:
                    picks.append(None)
                    continue
                sid = catalog.resolve_species(raw_pick)
                if sid not in selected:
                    raise Invalid("選出に登録済み6体以外のポケモンがいます")
                picks.append(selected[sid])
            outcome = None
            if len(parts) == 4 and parts[3] not in UNKNOWN:
                outcome = OUTCOMES.get(norm(parts[3]))
                if outcome is None:
                    raise Invalid("勝敗は勝ち・負け・引分・不明で入力してください")
            result.append((series, game, _game(picks[0], picks[1:], outcome)))
        except Invalid as exc:
            errors.append({"row": lineno, "message": str(exc)})
    if result and len({row[0] is None for row in result}) > 1:
        errors.append({"row": 0, "message": "自動番号と明示番号を混在させないでください"})
    return result, errors


def _id(value):
    if type(value) is not str or not ID.fullmatch(value):
        raise Invalid("相手・編成・セットを選び直してください")
    return value


def _new():
    return secrets.token_hex(16)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _keys(args, required=(), optional=()):
    if not ({"operation", *required} <= args.keys() <= {"operation", *required, *optional}):
        raise Invalid("入力項目を確認してください")


class TournamentRegistry:
    def __init__(self, storage, catalog):
        self.history = TournamentHistory(storage)
        self.load_catalog = catalog

    def _db(self):
        db = self.history._db()
        try:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS tournament_opponents_v1(
                owner TEXT NOT NULL,id TEXT NOT NULL,name TEXT NOT NULL,PRIMARY KEY(owner,id));
              CREATE TABLE IF NOT EXISTS tournament_rosters_v1(
                owner TEXT NOT NULL,id TEXT NOT NULL,opponent TEXT NOT NULL,slots TEXT NOT NULL,
                PRIMARY KEY(owner,id),UNIQUE(owner,opponent,slots));
              CREATE INDEX IF NOT EXISTS tr_rosters_opponent ON tournament_rosters_v1(owner,opponent);
              CREATE TABLE IF NOT EXISTS tournament_series_v1(
                owner TEXT NOT NULL,id TEXT NOT NULL,roster TEXT NOT NULL,
                source_num INTEGER,PRIMARY KEY(owner,id),UNIQUE(owner,roster,source_num));
              CREATE INDEX IF NOT EXISTS tr_series_roster ON tournament_series_v1(owner,roster);
              CREATE TABLE IF NOT EXISTS tournament_games_v1(
                owner TEXT NOT NULL,series TEXT NOT NULL,game INTEGER NOT NULL,record TEXT NOT NULL,
                PRIMARY KEY(owner,series,game));
            """)
            return db
        except Exception:
            db.close()
            raise

    @staticmethod
    def _roster(db, owner, key):
        found = db.execute("SELECT slots FROM tournament_rosters_v1 WHERE owner=? AND id=?", (owner, _id(key))).fetchone()
        if found is None:
            raise Denied("registry_not_found", 404)
        return json.loads(found[0])

    @staticmethod
    def _save_roster(db, owner, name, slots, opponent=None):
        if opponent is None:
            if db.execute("SELECT COUNT(*) FROM tournament_opponents_v1 WHERE owner=?", (owner,)).fetchone()[0] >= MAX_OPPONENTS:
                raise Denied("registry_full",409)
            opponent = _new()
            db.execute("INSERT INTO tournament_opponents_v1 VALUES(?,?,?)", (owner, opponent, name))
        else:
            old = db.execute("SELECT name FROM tournament_opponents_v1 WHERE owner=? AND id=?", (owner,_id(opponent))).fetchone()
            if not old:
                raise Denied("registry_not_found",404)
            if old[0] != name:
                raise Denied("registry_name_conflict",409)
        raw = _json(slots)
        row = db.execute("SELECT id FROM tournament_rosters_v1 WHERE owner=? AND opponent=? AND slots=?",
                         (owner,opponent,raw)).fetchone()
        if row:
            return {"opponent_id":opponent, "roster_id":row[0]}
        if db.execute("SELECT COUNT(*) FROM tournament_rosters_v1 WHERE owner=? AND opponent=?", (owner,opponent)).fetchone()[0] >= MAX_ROSTERS:
            raise Denied("registry_full",409)
        key = _new()
        db.execute("INSERT INTO tournament_rosters_v1 VALUES(?,?,?,?)", (owner,key,opponent,raw))
        return {"opponent_id":opponent, "roster_id":key}

    @staticmethod
    def _series(db, owner, roster, key=None, source_num=None):
        if key is not None:
            row = db.execute("SELECT id FROM tournament_series_v1 WHERE owner=? AND roster=? AND id=?", (owner,roster,_id(key))).fetchone()
            if not row:
                raise Denied("registry_not_found",404)
            return row[0]
        if source_num is not None:
            row = db.execute("SELECT id FROM tournament_series_v1 WHERE owner=? AND roster=? AND source_num=?", (owner,roster,source_num)).fetchone()
            if row:
                return row[0]
        if db.execute("SELECT COUNT(*) FROM tournament_series_v1 WHERE owner=? AND roster=?", (owner,roster)).fetchone()[0] >= MAX_SERIES:
            raise Denied("registry_full",409)
        key = _new()
        db.execute("INSERT INTO tournament_series_v1 VALUES(?,?,?,?)", (owner,key,roster,source_num))
        return key

    @staticmethod
    def _save_game(db, owner, series, game, row):
        records = dict(db.execute("SELECT game,record FROM tournament_games_v1 WHERE owner=? AND series=?", (owner,series)))
        if game is None:
            game = max(records,default=0)+1
        if type(game) is not int or not 1<=game<=3:
            raise Denied("registry_series_full",409)
        raw = _json(row)
        if game in records:
            if raw != records[game]:
                raise Denied("registry_game_conflict",409)
        else:
            db.execute("INSERT INTO tournament_games_v1 VALUES(?,?,?,?)", (owner,series,game,raw))
        return {"series_id":series,"game":game}

    def link_report(self,actor,roster_id,report):
        owner=_owner(actor)
        try:
            key=_id(roster_id)
            if type(report) is not dict or not self.history.path.exists():
                raise Denied("registry_not_found",404)
            with closing(self._db()) as db:
                row=db.execute("""SELECT r.opponent,o.name,r.slots FROM tournament_rosters_v1 r
                    JOIN tournament_opponents_v1 o ON o.owner=r.owner AND o.id=r.opponent
                    WHERE r.owner=? AND r.id=?""", (owner,key)).fetchone()
            if row is None:
                raise Denied("registry_not_found",404)
            opponent,name,raw=row
            slots=json.loads(raw)
            if (report.get("rosters",{}).get("opponent") != [slot["species"] for slot in slots]
                or report.get("opponent_moves") != [{k:slot[k] for k in FIELDS[1:]} for slot in slots]):
                raise Denied("registry_roster_mismatch",409)
            return name,(opponent,key)
        except Invalid:
            raise Denied("invalid_history_request",400) from None
        except Denied:
            raise
        except (OSError,sqlite3.Error,ValueError,TypeError,AttributeError):
            raise Denied("registry_unavailable",503) from None

    def request(self, actor, args):
        owner = _owner(actor)
        op = args.get("operation")
        try:
            return self._request(owner,args,op)
        except Invalid as exc:
            return {"errors":[{"row":exc.row,"message":str(exc)}]}
        except (OSError, sqlite3.Error, UnicodeError):
            raise Denied("registry_unavailable",503) from None

    def _request(self, owner, args, op):
        if op=="list-opponents":
            _keys(args)
            if not self.history.path.exists():
                return {"opponents":[]}
            with closing(self._db()) as db:
                rows = db.execute("SELECT id,name FROM tournament_opponents_v1 WHERE owner=? ORDER BY rowid DESC", (owner,)).fetchall()
                return {"opponents":[{"id":key,"name":name,"rosters":[{"id":rid,"slots":json.loads(slots)}
                    for rid,slots in db.execute("SELECT id,slots FROM tournament_rosters_v1 WHERE owner=? AND opponent=? ORDER BY rowid DESC", (owner,key))]}
                    for key,name in rows]}
        if op=="save-roster":
            _keys(args, ("name","slots"), ("opponent_id",))
            name = _name(args["name"])
            slots = RosterCatalog(self.load_catalog()).roster(args["slots"])
            with closing(self._db()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                return self._save_roster(db,owner,name,slots,args.get("opponent_id"))
        if op=="import-rosters":
            _keys(args, ("csv","preview"))
            if type(args["preview"]) is not bool:
                raise Invalid("CSV操作を確認してください")
            rows,errors = parse_rosters(args["csv"],RosterCatalog(self.load_catalog()))
            if args["preview"] or errors:
                return {"entries":rows,"errors":errors}
            with closing(self._db()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                return {"saved":[self._save_roster(db,owner,row["name"],row["slots"]) for row in rows],"errors":[]}
        if op=="list-series":
            _keys(args, ("roster_id",))
            if not self.history.path.exists():
                raise Denied("registry_not_found",404)
            with closing(self._db()) as db:
                self._roster(db,owner,args["roster_id"])
                entries = db.execute("SELECT id FROM tournament_series_v1 WHERE owner=? AND roster=? ORDER BY rowid",
                                     (owner,args["roster_id"])).fetchall()
                return {"series":[{"id":key,"games":[{"game":game,**json.loads(row)}
                    for game,row in db.execute("SELECT game,record FROM tournament_games_v1 WHERE owner=? AND series=? ORDER BY game",
                                               (owner,key))]} for (key,) in entries]}
        if op=="save-game":
            _keys(args, ("roster_id","lead","bench","outcome"), ("series_id","game"))
            row = _game(args["lead"],args["bench"],args["outcome"])
            with closing(self._db()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                self._roster(db,owner,args["roster_id"])
                key = self._series(db,owner,args["roster_id"],args.get("series_id"))
                return self._save_game(db,owner,key,args.get("game"),row)
        if op=="import-games":
            _keys(args, ("roster_id","csv","preview"), ("series_id",))
            if type(args["preview"]) is not bool:
                raise Invalid("CSV操作を確認してください")
            catalog = RosterCatalog(self.load_catalog())
            with closing(self._db()) as db, db:
                db.execute("BEGIN IMMEDIATE" if not args["preview"] else "BEGIN")
                roster = args["roster_id"]
                slots = self._roster(db,owner,roster)
                rows,errors = parse_games(args["csv"],slots,catalog)
                if errors:
                    return {"errors":errors}
                if rows[0][0] is None and len(rows)>3:
                    raise Invalid("自動採番は新規の1セット3試合までです")
                if rows[0][0] is None and args.get("series_id"):
                    raise Invalid("自動採番CSVは新規セットでのみ使用できます")
                if rows[0][0] is not None and args.get("series_id") and len({s for s,_,_ in rows})>1:
                    raise Invalid("指定のセットに追加できるのは1セット分のみです")
                if args["preview"]:
                    return {"entries":[{"series":s,"game":g,**row} for s,g,row in rows],"errors":[]}
                automatic = self._series(db,owner,roster) if rows[0][0] is None else None
                saved = [self._save_game(db,owner,automatic or self._series(db,owner,roster,args.get("series_id"),s),g,row) for s,g,row in rows]
                return {"saved":saved,"errors":[]}
        raise Invalid("操作を確認してください")
