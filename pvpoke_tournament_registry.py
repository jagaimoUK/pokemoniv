"""Private, append-only opponent registry; never forwards input to a provider."""
from collections import defaultdict
from contextlib import closing
from datetime import date
from hashlib import sha256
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

OPERATIONS = frozenset({"list-opponents", "save-roster", "list-series", "save-game", "import-rosters", "import-games",
                        "pgtm-bracket", "pgtm-recent", "pgtm-remember",
                        "rehearsal-events", "rehearsal-read", "list-events", "save-event",
                        "list-records", "prepare-record-analysis", "link-records", "link-record-material",
                        "read-record-analysis", "list-practice-positions",
                        "read-match-review", "correct-match-review", "save-match-reflection",
                        "save-selection-reflection", "list-selection-reflections",
                        "read-video-review", "save-video-review", "video-team", "video-consult",
                        "issue-video-scene", "read-video-scene", "revoke-video-scene",
                        "read-video-scene-note", "save-video-scene-note",
                        "list-video-scene-note-history", "delete-video-scene-note-history"})
FIELDS = ("species", "fast", "charged1", "charged2")
SLOT_FIELDS = (*FIELDS, "cp")
MAX_OPPONENTS, MAX_ROSTERS, MAX_SERIES = 64, 12, 64
MAX_UNASSIGNED = 192
MAX_WORKFLOW_EVENTS = 64
ID = re.compile(r"[0-9a-f]{32}\Z")
UNKNOWN = ("", "?", "不明", None)
OBSERVED_COLUMNS = ("observed1", "observed2", "observed3")
OWN_SLOTS = tuple(f"自分枠{i}" for i in range(1, 7))
OWN_ORDER = tuple(f"自分表示{i}" for i in range(1, 4))
OBSERVED_SOURCE = "imported_unordered_v1"
PGTM_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\Z")


def _pgtm_id(value):
    if type(value) is not str or not PGTM_ID.fullmatch(value):
        raise Invalid("PGTMの大会ID・対戦IDを確認してください")
    return value.lower()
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


def _observed_cp(value):
    # Optional observation only, not a basis for guessing IVs or simulated level.
    if value is None or (type(value) is str and norm(value) in ("", "?", "不明")):
        return None
    if type(value) is str:
        match = re.fullmatch(r"(?:cp\s*:?\s*)?([0-9]{1,5})", norm(value))
        value = int(match[1]) if match else None
    if type(value) is not int or not 10 <= value <= 99999:
        raise Invalid("CPは10〜99999の整数、または空欄・不明で入力してください")
    return value


_WEATHER_BALL_TYPES = {
    "WEATHER_BALL_FIRE": "ほのお", "WEATHER_BALL_ICE": "こおり",
    "WEATHER_BALL_WATER": "みず", "WEATHER_BALL_ROCK": "いわ",
    "WEATHER_BALL_NORMAL": "ノーマル",
}


def _move_index(table, field):
    index = _index(table, ("name", "name_ja", "ja", "english", "japanese", "moveName"))
    if field != "fast":
        # Some tournament rosters say only "ウェザーボール". Map only among the
        # selected form's legal moves. _aliases rejects multiple candidates.
        for identifier, japanese in _WEATHER_BALL_TYPES.items():
            if identifier not in table:
                continue
            for label in ("ウェザーボール", "Weather Ball", f"ウェザーボール({japanese})"):
                index[norm(label)].add(identifier)
    return index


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
        if type(value) is not dict or not {"species"} <= value.keys() <= set(SLOT_FIELDS):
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
                raw, "通常技" if field == "fast" else "ゲージ技", _move_index(table, field))
        if result["charged1"] is not None and result["charged1"] == result["charged2"]:
            raise Invalid("同じゲージ技が重複しています")
        cp = _observed_cp(value.get("cp"))
        if cp is not None:
            result["cp"] = cp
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
            for i, cell in enumerate(row[1:], 1):
                parts = cell.split("|")
                if len(parts) > len(SLOT_FIELDS):
                    raise Invalid(f"{i}枠目：種名|通常技|ゲージ技1|ゲージ技2|CP（末尾CPは任意）で入力してください")
                slots.append(dict(zip(SLOT_FIELDS, (p.strip() for p in parts))))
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


def _observed_game(record, picks, source, source_match=None):
    if (source != OBSERVED_SOURCE or record["lead"] is not None or record["bench"] != [None, None]
            or type(picks) is not list or len(picks) != 3
            or any(type(i) is not int or not 0 <= i < 6 for i in picks)
            or len(set(picks)) != 3):
        raise Invalid("順序不明の選出は確認済みの異なる3体を指定してください")
    result = dict(record, observed_picks=sorted(picks), observed_source=source)
    if source_match is not None:
        result["source_match"] = _pgtm_id(source_match)
    return result


def _own_pgtm(slots, order):
    # Keep source ordering for display only. Manual lead lives in the edit.
    if (type(slots) is not list or len(slots) != 6 or
            any(type(slot) is not dict or not set(FIELDS) <= slot.keys() <= set(SLOT_FIELDS)
                or not isinstance(slot["species"], str) for slot in slots)
            or len({slot["species"] for slot in slots}) != 6
            or type(order) is not list or len(order) not in (0, 3)
            or any(type(i) is not int or not 0 <= i < 6 for i in order)
            or len(set(order)) != len(order)):
        raise Invalid("自分の登録6体と選出3体を確認してください")
    return dict(slots=slots, picks=sorted(order), display_order=order)


def _stored_game(record):
    base = {"lead", "bench", "outcome"}
    observed = base | {"observed_picks", "observed_source"}
    sourced = observed | {"source_match"}
    if type(record) is not dict or set(record) not in (base, observed, sourced, sourced | {"display_order"},
                                                      sourced | {"own_pgtm"}, sourced | {"display_order","own_pgtm"}):
        raise Invalid("保存済み試合の入力項目を確認してください")
    result = _game(record["lead"], record["bench"], record["outcome"])
    if "observed_picks" in record:
        result = _observed_game(result, record["observed_picks"], record["observed_source"], record.get("source_match"))
        if "source_match" in record and result.get("source_match") != record["source_match"]:
            raise Invalid("保存済みPGTM対戦IDを確認してください")
        if "display_order" in record:
            order = record["display_order"]
            if (type(order) is not list or not all(type(i) is int for i in order)
                    or sorted(order) != result["observed_picks"]):
                raise Invalid("PGTM表示順を確認してください")
            result["display_order"] = order
        if "own_pgtm" in record:
            own = record["own_pgtm"]
            if type(own) is not dict or own != _own_pgtm(own.get("slots"), own.get("display_order")):
                raise Invalid("保存済みの自分の選出を確認してください")
            result["own_pgtm"] = own
        if result["observed_picks"] != record["observed_picks"]:
            raise Invalid("保存済みの選出順序を確認してください")
    return result


def _saved_relation(db, owner, series, game, prior, incoming):
    relation = _record_relation(json.loads(prior), incoming)
    if relation != "enrich":
        return relation
    # Unordered evidence cannot silently replace a corrected lead or bench.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tournament_match_edits_v1'").fetchone():
        edit = db.execute("""SELECT body FROM tournament_match_edits_v1
            WHERE owner=? AND source_key=? ORDER BY rowid DESC LIMIT 1""",
            (owner, f"bo3:{series}:{game}")).fetchone()
        if edit:
            corrected = _stored_game(json.loads(edit[0]))
            if corrected["lead"] is not None or corrected["bench"] != [None, None]:
                return "conflict"
    return relation


def _record_relation(prior, incoming):
    """Allow only additive evidence for an otherwise identical unplaced game."""
    try:
        prior, incoming = _stored_game(prior), _stored_game(incoming)
    except Invalid:
        return "conflict"
    if prior == incoming:
        return "same"
    # A retry with fewer fields cannot erase evidence. Accept only strict supersets.
    if prior.get("source_match") and prior.get("source_match") == incoming.get("source_match"):
        def extends(new, old):
            for key, value in old.items():
                if key == "own_pgtm" and not value["picks"]:
                    if new.get(key, {}).get("slots") != value["slots"]:
                        return False
                elif key not in new or new[key] != value:
                    return False
            return True
        if extends(incoming, prior):
            return "enrich"
        if extends(prior, incoming):
            return "same"
        return "conflict"
    left,right = ("observed_picks" in row for row in (prior,incoming))
    base = ("lead", "bench", "outcome")
    if left == right or any(prior[k] != incoming[k] for k in base):
        return "conflict"
    if not left and incoming.get("source_match"):
        # An unbound legacy row with identical win/loss is not evidence of the same PGTM match.
        return "conflict"
    return "same" if left else "enrich"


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


BULK_COLUMNS = {
    "相手名":"opponent", "opponent":"opponent",
    "相手id":"opponent_id", "opponent_id":"opponent_id",
    "編成id":"roster_id", "roster_id":"roster_id",
    "セット番号":"series", "series":"series",
    "セットid":"series_id", "series_id":"series_id",
    "大会id":"event", "event":"event",
    "試合番号":"game", "game":"game",
    "先発":"lead", "lead":"lead",
    "控え1":"bench1", "bench1":"bench1",
    "控え2":"bench2", "bench2":"bench2",
    "選出確認1":"observed1", "observed1":"observed1",
    "選出確認2":"observed2", "observed2":"observed2",
    "選出確認3":"observed3", "observed3":"observed3",
    "pgtm表示順":"pgtm_order",
    **{name:name for name in (*OWN_SLOTS, *OWN_ORDER)},
    "pgtm対戦id":"source_match", "source_match":"source_match",
    "勝敗":"outcome", "outcome":"outcome",
}
EVENT_ID = re.compile(r"[A-Za-z0-9_-]{1,40}\Z")


def _number(value, maximum, label):
    if value in UNKNOWN:
        return None
    value=norm(value)
    if not re.fullmatch(r"[0-9]{1,2}",value) or not 1<=int(value)<=maximum:
        raise Invalid(label+"を確認してください")
    return int(value)


def _bulk_header(raw):
    lines=_rows(raw,65)
    cols=[BULK_COLUMNS.get(norm(field)) for field in lines[0][1]]
    keys=set(cols)
    if cols and all(col is None for col in cols):
        # Only two documented positional formats are allowed. Do not guess
        # observed PGTM formats, ID formats, or incomplete/mixed headers.
        layouts={
            7: ("opponent","series","game","lead","bench1","bench2","outcome"),
            8: ("opponent","event","series","game","lead","bench1","bench2","outcome"),
        }
        layout=layouts.get(len(cols))
        if layout and all(len(row)==len(cols) for _,row in lines):
            return layout,lines
    if (None in keys or len(keys)!=len(cols) or not {"game","lead","bench1","bench2"}<=keys
        or not ({"opponent","opponent_id","roster_id"}&keys) or not ({"series","series_id"}&keys)):
        raise Invalid("相手名またはID、セット番号またはID、試合番号、先発、控え1、控え2のヘッダーが必要です",lines[0][0])
    if keys.intersection(OBSERVED_COLUMNS) and not set(OBSERVED_COLUMNS) <= keys:
        raise Invalid("順序不明の選出は3列すべて必要です",lines[0][0])
    if keys.intersection((*OWN_SLOTS, *OWN_ORDER)) and not {*OWN_SLOTS, *OWN_ORDER, "source_match"} <= keys:
        raise Invalid("PGTMの自分の編成・表示順の列を確認してください", lines[0][0])
    if len(lines)<2:
        raise Invalid("試合行がありません")
    return cols,lines[1:]


def _bulk_identity(db,owner,fields,binding=None,event=None):
    name=fields.get("opponent")
    oid=fields.get("opponent_id")
    rid=fields.get("roster_id")
    if binding:
        bound_oid,bound_rid=binding
        if ((oid not in UNKNOWN and oid!=bound_oid) or
                (rid not in UNKNOWN and rid!=bound_rid)):
            raise Invalid("CSV内のIDと選択した相手・編成が一致しません")
        oid,rid=bound_oid,bound_rid
    where=["r.owner=?"]
    params=[owner]
    for field,value,column,convert in (
        ("roster",rid,"r.id",_id),("opponent",oid,"o.id",_id),("name",name,"o.name",_name)):
        if value not in UNKNOWN:
            where.append(column+"=?")
            params.append(convert(value))
    if len(params)==1:
        raise Invalid("相手名か、保存済み相手・編成のIDが必要です")
    sql="""SELECT r.id,o.id,o.name,r.slots
        FROM tournament_rosters_v1 r JOIN tournament_opponents_v1 o ON o.owner=r.owner AND o.id=r.opponent
        WHERE """+" AND ".join(where)
    order=" ORDER BY o.rowid DESC,r.rowid DESC LIMIT 13"
    scoped=("""
        AND (EXISTS (SELECT 1 FROM tournament_workflow_event_rosters_v1 er WHERE er.owner=r.owner AND er.event_id=? AND er.roster=r.id)
         OR EXISTS (SELECT 1 FROM tournament_series_import_labels_v1 sl WHERE sl.owner=r.owner AND sl.event=? AND sl.roster=r.id))
    """)
    rows=db.execute(sql+scoped+order,[*params,event,event]).fetchall() if event and rid in UNKNOWN else []
    if not rows:
        rows=db.execute(sql+order,params).fetchall()
    if not rows:
        raise Invalid("一致する保存済みの相手・編成がありません")
    if len(rows)!=1:
        error=Invalid("同名の相手または複数の編成があります。6体・CP・技で該当する編成を選んでください")
        if len(rows)<=12:
            error.candidates=[
                {"roster_id":r,"opponent_id":o,"name":label,
                 "slots":[{k:s.get(k) for k in SLOT_FIELDS} for s in json.loads(raw)]}
                for r,o,label,raw in rows
            ]
        else:
            error=Invalid("候補が12件を超えました。大会を指定するか、相手を1人選んでその試合を登録してください")
        raise error
    rid,oid,name,raw=rows[0]
    return rid,oid,name,json.loads(raw)


def _bulk_bindings(raw,lines):
    if raw is None:
        return {}
    if type(raw) is not list or len(raw)>len(lines):
        raise Invalid("確認した行と選択した編成が一致しません")
    allowed={line for line,_ in lines}
    result={}
    for item in raw:
        if (type(item) is not dict or set(item)!={"row","opponent_id","roster_id"}
                or type(item["row"]) is not int or item["row"] not in allowed or item["row"] in result):
            raise Invalid("確認した行と選択した編成が一致しません")
        result[item["row"]]=(_id(item["opponent_id"]),_id(item["roster_id"]))
    return result


def _bulk_parse(db,owner,raw,catalog,bindings=None,default_event=None):
    cols,lines=_bulk_header(raw)
    chosen=_bulk_bindings(bindings,lines)
    output,errors,seen=[],[],{}
    source_scopes, scope_sources = {}, {}
    for lineno,values in lines:
        try:
            if len(values)!=len(cols):
                raise Invalid("ヘッダーと列数をそろえてください")
            fields=dict(zip(cols,values))
            sid=fields.get("series_id")
            event=fields.get("event")
            if event in UNKNOWN:
                # Never retag an explicit existing set, or supply a missing
                # PGTM identifier with a current-screen default.
                event=default_event if sid in UNKNOWN and fields.get("source_match") in UNKNOWN and not any(fields.get(k) not in UNKNOWN for k in OBSERVED_COLUMNS) else None
            elif not EVENT_ID.fullmatch(event):
                raise Invalid("大会IDには英数字、ハイフン、アンダースコアを使ってください")
            scope=event if event and _is_workflow_event(db,owner,event) else None
            rid,oid,name,slots=_bulk_identity(db,owner,fields,chosen.get(lineno),scope)
            if sid in UNKNOWN:
                sid=None
            else:
                sid=_id(sid)
                exists=db.execute("SELECT 1 FROM tournament_series_v1 WHERE owner=? AND roster=? AND id=?", (owner,rid,sid)).fetchone()
                if not exists:
                    raise Invalid("選んだ編成に一致するセットIDがありません")
            series=_number(fields.get("series"),64,"セット番号（1〜64または ?）")
            game=_number(fields.get("game"),3,"試合番号（1〜3または ?）")
            if sid and (series is not None or event is not None):
                raise Invalid("保存済みセットIDを使うときはセット番号と大会IDを空欄にしてください")
            selected={row["species"]:i for i,row in enumerate(slots)}
            picks=[]
            for col in ("lead","bench1","bench2"):
                raw_pick=fields[col]
                if raw_pick in UNKNOWN:
                    picks.append(None)
                    continue
                species=catalog.resolve_species(raw_pick)
                if species not in selected:
                    raise Invalid("選出に登録済み6体以外のポケモンがいます")
                picks.append(selected[species])
            raw_outcome=fields.get("outcome")
            outcome=None if raw_outcome in UNKNOWN else OUTCOMES.get(norm(raw_outcome))
            if raw_outcome not in UNKNOWN and outcome is None:
                raise Invalid("勝敗は勝ち・負け・引分・不明で入力してください")
            record=_game(picks[0],picks[1:],outcome)
            observed=[fields.get(col) for col in OBSERVED_COLUMNS]
            source_match=fields.get("source_match")
            if source_match in UNKNOWN:
                source_match=None
            else:
                source_match=_pgtm_id(source_match)
                event=_pgtm_id(event)
                if all(pick in UNKNOWN for pick in observed):
                    raise Invalid("PGTM対戦IDには確認済みの選出3体が必要です")
            if OWN_SLOTS[0] in fields and not source_match:
                raise Invalid("自分の編成にはPGTM対戦IDが必要です")
            if "pgtm_order" in fields and (fields["pgtm_order"] != "1" or not source_match):
                raise Invalid("PGTM表示順には対戦IDが必要です")
            if any(raw_pick not in UNKNOWN for raw_pick in observed):
                # An explicit versioned roster and event-scoped numbered game
                # bind the evidence; never resolve it by display name alone.
                if (fields.get("roster_id") in UNKNOWN or sid is not None or
                        series is None or game is None or event is None or
                        any(raw_pick in UNKNOWN for raw_pick in observed)):
                    raise Invalid("順序不明の選出は編成ID、大会ID、セット・試合番号と3体が必要です")
                observed_species=[catalog.resolve_species(raw_pick) for raw_pick in observed]
                if any(species not in selected for species in observed_species):
                    raise Invalid("選出に登録済み6体以外のポケモンがいます")
                record=_observed_game(record,[selected[species] for species in observed_species],OBSERVED_SOURCE,source_match)
                if "pgtm_order" in fields:
                    record["display_order"] = [selected[species] for species in observed_species]
                if OWN_SLOTS[0] in fields:
                    cells = [fields[k].split("|") for k in OWN_SLOTS]
                    if any(len(cell) > len(SLOT_FIELDS) for cell in cells):
                        raise Invalid("自分の編成の列を確認してください")
                    own = catalog.roster([dict(zip(SLOT_FIELDS, cell)) for cell in cells])
                    order = [_number(fields[k], 6, "自分の表示枠") for k in OWN_ORDER]
                    record["own_pgtm"] = _own_pgtm(own, [i-1 for i in order if i is not None])
                if source_match:
                    scope=(rid,event,series)
                    source=(event,source_match)
                    if source_scopes.get(source,scope)!=scope or scope_sources.get(scope,source)!=source:
                        raise Invalid("PGTM対戦IDと編成・セットの組み合わせが競合しています")
                    scope_sources[scope]=source
                    source_scopes[source]=scope
                    saved_source=db.execute("""SELECT label.roster,label.source_num,
                        json_extract(g.record,'$.source_match')
                        FROM tournament_series_import_labels_v1 label
                        JOIN tournament_games_v1 g ON g.owner=label.owner AND g.series=label.series_id
                        WHERE label.owner=? AND label.event=?
                          AND json_extract(g.record,'$.source_match') IS NOT NULL
                          AND ((label.roster=? AND label.source_num=?) OR json_extract(g.record,'$.source_match')=?)""",
                        (owner,event,rid,series,source_match)).fetchall()
                    if any(tuple(row)!=(rid,series,source_match) for row in saved_source):
                        raise Invalid("保存済みPGTM対戦IDと編成・セットの組み合わせが一致しません")
            row=dict(row=lineno,opponent_id=oid,name=name,roster_id=rid,series_id=sid,
                     series=series,event=event,game=game,**record)
            if (sid or series is not None) and game is not None:
                if sid is not None:
                    resolved=sid
                elif event is not None:
                    match=db.execute("""SELECT series_id FROM tournament_series_import_labels_v1
                       WHERE owner=? AND roster=? AND event=? AND source_num=?""",(owner,rid,event,series)).fetchone()
                    resolved=match[0] if match else None
                else:
                    match=db.execute("SELECT id FROM tournament_series_v1 WHERE owner=? AND roster=? AND source_num=?",
                                     (owner,rid,series)).fetchone()
                    resolved=match[0] if match else None
                key=(rid,resolved,None,None,game) if resolved else (rid,None,series,event,game)
                if key in seen and seen[key]!=record:
                    raise Invalid("同じ編成・セット・試合番号の行が競合しています")
                seen[key]=record
                if resolved is not None:
                    prior=db.execute("SELECT record FROM tournament_games_v1 WHERE owner=? AND series=? AND game=?",
                                     (owner,resolved,game)).fetchone()
                    if prior is not None and _saved_relation(db,owner,resolved,game,prior[0],record)=="conflict":
                        raise Invalid("保存済みの同じ試合と一致しません。既存記録は変更しません")
            output.append(row)
        except Invalid as exc:
            error={"row":lineno,"message":str(exc)}
            if getattr(exc,"candidates",None):
                error["roster_choices"]=exc.candidates
            errors.append(error)
    return output,errors


def _event_id(raw):
    if type(raw) is not str or not EVENT_ID.fullmatch(raw):
        raise Invalid("大会を選んでください")
    return raw


def _optional_date(raw):
    if raw in UNKNOWN:
        return None
    if type(raw) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",raw):
        raise Invalid("対戦日は YYYY-MM-DD で入力してください")
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        raise Invalid("実在する日付を入力してください") from None


def _is_workflow_event(db,owner,event):
    return bool(db.execute("SELECT 1 FROM tournament_workflow_events_v1 WHERE owner=? AND event_id=?",(owner,event)).fetchone())


def _require_event(db,owner,event):
    _event_id(event)
    if not (_is_workflow_event(db,owner,event) or db.execute(
        "SELECT 1 FROM tournament_series_import_labels_v1 WHERE owner=? AND event=? LIMIT 1",(owner,event)).fetchone()):
        raise Denied("registry_not_found",404)
    return event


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
              CREATE TABLE IF NOT EXISTS tournament_pgtm_recent_v1(
                owner TEXT PRIMARY KEY,tournament TEXT NOT NULL,name TEXT NOT NULL,matches TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS tournament_rosters_v1(
                owner TEXT NOT NULL,id TEXT NOT NULL,opponent TEXT NOT NULL,slots TEXT NOT NULL,
                PRIMARY KEY(owner,id),UNIQUE(owner,opponent,slots));
              CREATE INDEX IF NOT EXISTS tr_rosters_opponent ON tournament_rosters_v1(owner,opponent);
              CREATE TABLE IF NOT EXISTS tournament_roster_import_batches_v1(
                owner TEXT NOT NULL,signature TEXT NOT NULL,result TEXT NOT NULL,
                PRIMARY KEY(owner,signature));
              CREATE TABLE IF NOT EXISTS tournament_series_v1(
                owner TEXT NOT NULL,id TEXT NOT NULL,roster TEXT NOT NULL,
                source_num INTEGER,PRIMARY KEY(owner,id),UNIQUE(owner,roster,source_num));
              CREATE INDEX IF NOT EXISTS tr_series_roster ON tournament_series_v1(owner,roster);
              CREATE TABLE IF NOT EXISTS tournament_series_import_labels_v1(
                owner TEXT NOT NULL,roster TEXT NOT NULL,event TEXT NOT NULL,source_num INTEGER NOT NULL,series_id TEXT NOT NULL,
                PRIMARY KEY(owner,roster,event,source_num));
              CREATE TABLE IF NOT EXISTS tournament_workflow_events_v1(
                owner TEXT NOT NULL,event_id TEXT NOT NULL,name TEXT NOT NULL,happened_on TEXT,
                PRIMARY KEY(owner,event_id),UNIQUE(owner,name,happened_on));
              CREATE TABLE IF NOT EXISTS tournament_workflow_event_rosters_v1(
                owner TEXT NOT NULL,event_id TEXT NOT NULL,roster TEXT NOT NULL,
                PRIMARY KEY(owner,event_id,roster));
              CREATE TABLE IF NOT EXISTS tournament_record_events_v1(
                owner TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,event_id TEXT,revision TEXT NOT NULL,
                PRIMARY KEY(owner,roster,source_key));
              CREATE TABLE IF NOT EXISTS tournament_video_reviews_v1(
                owner TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,version TEXT NOT NULL,content TEXT NOT NULL,
                PRIMARY KEY(owner,roster,source_key,version));
              CREATE TABLE IF NOT EXISTS tournament_video_parts_v2(
                owner TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,version TEXT NOT NULL,
                part INTEGER NOT NULL,content TEXT NOT NULL,PRIMARY KEY(owner,roster,source_key,version,part));
              CREATE TABLE IF NOT EXISTS tournament_video_scenes_v1(
                owner TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,
                ref TEXT NOT NULL,version TEXT NOT NULL,source_us INTEGER NOT NULL,
                id TEXT NOT NULL,expires INTEGER NOT NULL,
                PRIMARY KEY(owner,roster,source_key,source_us),UNIQUE(owner,id));
              CREATE TABLE IF NOT EXISTS tournament_video_scene_notes_v1(
                owner TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,
                ref TEXT NOT NULL,version TEXT NOT NULL,source_us INTEGER NOT NULL,
                revision INTEGER NOT NULL,content TEXT,
                PRIMARY KEY(owner,roster,source_key,ref,version,source_us));
              CREATE TABLE IF NOT EXISTS tournament_video_scene_note_history_v1(
                owner TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,
                ref TEXT NOT NULL,version TEXT NOT NULL,source_us INTEGER NOT NULL,
                revision INTEGER NOT NULL,content TEXT NOT NULL,edited_at_ms INTEGER,
                PRIMARY KEY(owner,roster,source_key,ref,version,source_us,revision));
              CREATE TABLE IF NOT EXISTS tournament_video_exercises_v1(
                owner TEXT NOT NULL,scope TEXT NOT NULL,kind TEXT NOT NULL,id TEXT NOT NULL,content TEXT NOT NULL,
                PRIMARY KEY(owner,scope,kind,id));
              CREATE TABLE IF NOT EXISTS tournament_materials_v1(
                owner TEXT NOT NULL,id TEXT NOT NULL,kind TEXT NOT NULL,summary TEXT NOT NULL,content TEXT NOT NULL,
                PRIMARY KEY(owner,id));
              CREATE TABLE IF NOT EXISTS tournament_record_materials_v1(
                owner TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,kind TEXT NOT NULL,material_id TEXT,
                PRIMARY KEY(owner,roster,source_key,kind));
              CREATE TABLE IF NOT EXISTS tournament_workflow_series_details_v1(
                owner TEXT NOT NULL,series_id TEXT NOT NULL,round_label TEXT,played_on TEXT,
                PRIMARY KEY(owner,series_id));
              CREATE TABLE IF NOT EXISTS tournament_workflow_legacy_batches_v1(
                owner TEXT NOT NULL,event_id TEXT NOT NULL,roster TEXT NOT NULL,signature TEXT NOT NULL,result TEXT NOT NULL,
                PRIMARY KEY(owner,event_id,roster,signature));
              CREATE TABLE IF NOT EXISTS tournament_unassigned_games_v1(
                owner TEXT NOT NULL,roster TEXT NOT NULL,record_key TEXT NOT NULL,record TEXT NOT NULL,
                PRIMARY KEY(owner,roster,record_key));
              CREATE TABLE IF NOT EXISTS tournament_match_edits_v1(
                owner TEXT NOT NULL, roster TEXT NOT NULL, source_key TEXT NOT NULL,
                base_ref TEXT NOT NULL, body TEXT NOT NULL, own TEXT, applied_ref TEXT NOT NULL,
                PRIMARY KEY(owner,roster,source_key,base_ref));
              CREATE TABLE IF NOT EXISTS tournament_match_reflections_v1(
                owner TEXT NOT NULL, record_id TEXT NOT NULL, ref TEXT NOT NULL, snapshot TEXT NOT NULL,
                PRIMARY KEY(owner,record_id,ref));
              CREATE TABLE IF NOT EXISTS tournament_selection_reflections_v1(
                owner TEXT NOT NULL, id TEXT NOT NULL, context TEXT NOT NULL, reason TEXT NOT NULL,
                picks TEXT NOT NULL, opponents TEXT NOT NULL, PRIMARY KEY(owner,id));
              CREATE INDEX IF NOT EXISTS tournament_selection_reflections_context
                ON tournament_selection_reflections_v1(owner,context);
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
    def _event_series(db,owner,roster,event,number=None):
        if number is None:
            current=db.execute("""SELECT MAX(source_num) FROM tournament_series_import_labels_v1
                WHERE owner=? AND roster=? AND event=?""",(owner,roster,event)).fetchone()[0]
            number=(current or 0)+1
            if number>MAX_SERIES:
                raise Denied("registry_series_full",409)
        found=db.execute("""SELECT series_id FROM tournament_series_import_labels_v1
            WHERE owner=? AND roster=? AND event=? AND source_num=?""",(owner,roster,event,number)).fetchone()
        if found:
            return found[0]
        key=TournamentRegistry._series(db,owner,roster)
        db.execute("INSERT INTO tournament_series_import_labels_v1 VALUES(?,?,?,?,?)",
                   (owner,roster,event,number,key))
        return key

    @staticmethod
    def _link_event_roster(db,owner,event,roster):
        if event is not None:
            db.execute("INSERT OR IGNORE INTO tournament_workflow_event_rosters_v1 VALUES(?,?,?)",
                       (owner,event,roster))

    @staticmethod
    def _save_game(db, owner, series, game, row):
        records = dict(db.execute("SELECT game,record FROM tournament_games_v1 WHERE owner=? AND series=?", (owner,series)))
        if game is None:
            game = max(records,default=0)+1
        if type(game) is not int or not 1<=game<=3:
            raise Denied("registry_series_full",409)
        raw = _json(row)
        if game in records:
            relation=_saved_relation(db,owner,series,game,records[game],row)
            if relation=="conflict":
                raise Denied("registry_game_conflict",409)
            if relation=="enrich":
                db.execute("UPDATE tournament_games_v1 SET record=? WHERE owner=? AND series=? AND game=?",
                           (raw,owner,series,game))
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

    def _named_import(self,owner,args):
        _keys(args,("csv","preview"),("roster_id","series_id","roster_bindings","event_id"))
        if type(args["preview"]) is not bool or args.get("series_id") is not None:
            raise Invalid("複数相手CSVではセットをCSV内で指定してください")
        catalog=RosterCatalog(self.load_catalog())
        with closing(self._db()) as db, db:
            db.execute("BEGIN" if args["preview"] else "BEGIN IMMEDIATE")
            event_id=args.get("event_id")
            if event_id is not None:
                _require_event(db,owner,event_id)
            rows,errors=_bulk_parse(db,owner,args["csv"],catalog,args.get("roster_bindings"),event_id)
            unassigned=sum(not (r["series_id"] or r["series"] is not None) or r["game"] is None for r in rows)
            summary={"valid":len(rows),"invalid":len(errors),"unassigned":unassigned}
            if args["preview"] or errors:
                return {"entries":rows,"errors":errors,"counts":summary}
            saved=[]
            # Same exact logical batch may be replayed. Distinct identical
            # unknown rows inside a batch remain separately observed.
            signature=sha256(_json([{k:v for k,v in r.items() if k!="row"} for r in rows]).encode()).hexdigest()
            for index,row in enumerate(rows):
                rid,series,sid,event,game=(row[k] for k in ("roster_id","series","series_id","event","game"))
                record={k:row[k] for k in ("lead","bench","outcome","observed_picks","observed_source","source_match","display_order","own_pgtm") if k in row}
                if (sid is None and series is None) or game is None:
                    key=f"{signature}:{index}"
                    prior=db.execute("SELECT 1 FROM tournament_unassigned_games_v1 WHERE owner=? AND roster=? AND record_key=?",
                                     (owner,rid,key)).fetchone()
                    if not prior:
                        count=db.execute("SELECT COUNT(*) FROM tournament_unassigned_games_v1 WHERE owner=? AND roster=?",
                                         (owner,rid)).fetchone()[0]
                        if count>=MAX_UNASSIGNED:
                            raise Denied("registry_full",409)
                        db.execute("INSERT INTO tournament_unassigned_games_v1 VALUES(?,?,?,?)",
                                   (owner,rid,key,_json(dict(record,series=series,series_id=sid,game=game,event=event))))
                    saved.append(dict(roster_id=rid,opponent_id=row["opponent_id"],series_id=None,game=game,unassigned=True))
                    continue
                if sid is not None:
                    key=self._series(db,owner,rid,sid)
                elif event is None:
                    key=self._series(db,owner,rid,source_num=series)
                else:
                    key=self._event_series(db,owner,rid,event,series)
                    self._link_event_roster(db,owner,event,rid)
                saved.append(dict(self._save_game(db,owner,key,game,record),roster_id=rid,opponent_id=row["opponent_id"]))
            return {"saved":saved,"errors":[],"counts":summary}

    def request(self, actor, args):
        owner = _owner(actor)
        op = args.get("operation")
        try:
            if op in ("read-match-review", "correct-match-review", "save-match-reflection"):
                from pvpoke_tournament_match_review import request
                return request(self, owner, args, op)
            if op in ("save-selection-reflection", "list-selection-reflections"):
                from pvpoke_tournament_match_review import selection_reflection
                return selection_reflection(self, owner, args, save=op == "save-selection-reflection")
            if op == "video-consult":
                from pvpoke_battle_video_consult import request_consultation
                return request_consultation(self,owner,args)
            if op == "video-team":
                from pvpoke_battle_video_team import request_team
                return request_team(self, owner, args)
            if op in ("read-video-review", "save-video-review"):
                from pvpoke_battle_video_review import request_review
                return request_review(self, owner, args)
            if op in ("list-video-scene-note-history", "delete-video-scene-note-history"):
                from pvpoke_battle_video_review import request_scene_note_history
                return request_scene_note_history(self, owner, args)
            if op in ("issue-video-scene", "read-video-scene", "revoke-video-scene",
                      "read-video-scene-note", "save-video-scene-note"):
                from pvpoke_battle_video_review import request_scene
                return request_scene(self, owner, args)
            if op == "list-practice-positions":
                from pvpoke_tournament_event_analysis import list_practice_positions
                _keys(args)
                return list_practice_positions(owner)
            if op == "read-record-analysis":
                from pvpoke_tournament_event_analysis import read_saved_analysis
                _keys(args, ("id",))
                return read_saved_analysis(self, owner, _id(args["id"]))
            if op in ("list-records", "prepare-record-analysis", "link-records", "link-record-material"):
                from pvpoke_tournament_event_analysis import list_records, prepare_records, link_records, link_material
                if op == "list-records":
                    _keys(args, optional=("offset", "event_id", "opponent_id", "page_size", "video_status"))
                    return list_records(self, owner, args.get("offset", 0),
                                        event=args.get("event_id"), opponent=args.get("opponent_id"),
                                        unassigned_only="event_id" in args and args["event_id"] is None,
                                        video_status=args.get("video_status", False), page_size=args.get("page_size", 256))
                if op == "prepare-record-analysis":
                    _keys(args, ("refs", "own"))
                    return prepare_records(self, owner, args["refs"], args["own"])
                if op == "link-record-material":
                    _keys(args, ("refs", "kind", "material"))
                    return link_material(self, owner, args["refs"], args["kind"], args["material"])
                _keys(args, ("refs", "event_id"))
                with closing(self._db()) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    event = args["event_id"]
                    if event is not None:
                        _require_event(db, owner, event)
                    return link_records(db, owner, args["refs"], event)
            if op in ("rehearsal-events", "rehearsal-read"):
                from pvpoke_tournament_event_analysis import rehearsal
                fields = () if op == "rehearsal-events" else ("event_id",)
                _keys(args, fields)
                return rehearsal(self, owner, _event_id(args["event_id"]) if fields else None)
            return self._request(owner,args,op)
        except Invalid as exc:
            return {"errors":[{"row":exc.row,"message":str(exc)}]}
        except (OSError, sqlite3.Error, UnicodeError):
            raise Denied("registry_unavailable",503) from None

    def _request(self, owner, args, op):
        if op=="pgtm-bracket":
            from pvpoke_tournament_public import bracket
            _keys(args, ("tournament",))
            return bracket(args["tournament"])
        if op=="pgtm-recent":
            _keys(args)
            if not self.history.path.exists():
                return {"recent":None}
            with closing(self._db()) as db:
                row=db.execute("SELECT tournament,name,matches FROM tournament_pgtm_recent_v1 WHERE owner=?", (owner,)).fetchone()
            return {"recent":dict(tournament=row[0],name=row[1],matches=json.loads(row[2])) if row else None}
        if op=="pgtm-remember":
            _keys(args, ("tournament","name","matches"))
            tournament, name = _pgtm_id(args["tournament"]), _name(args["name"])
            matches = args["matches"]
            if (type(matches) is not list or not 1 <= len(matches) <= 64 or
                    any(type(pair) is not list or len(pair)!=2 or pair[1] not in
                        (None,"○2-0","○2-1","●0-2","●1-2") for pair in matches)
                    or len({_pgtm_id(pair[0]) for pair in matches}) != len(matches)):
                raise Invalid("大会表の行を確認してください")
            # This preference is never a match record or proof of identity.
            with closing(self._db()) as db, db:
                db.execute("""INSERT INTO tournament_pgtm_recent_v1 VALUES(?,?,?,?)
                    ON CONFLICT(owner) DO UPDATE SET tournament=excluded.tournament,
                    name=excluded.name,matches=excluded.matches""",(owner,tournament,name,_json(matches)))
            return {"remembered":True}
        if op=="list-events":
            _keys(args)
            if not self.history.path.exists():
                return {"events":[]}
            with closing(self._db()) as db:
                return {"events":[{"event_id":key,"name":label,"date":day} for key,label,day in
                    db.execute("""SELECT event_id,name,happened_on FROM tournament_workflow_events_v1
                       WHERE owner=? ORDER BY happened_on IS NULL,happened_on DESC,rowid DESC""",(owner,))]}
        if op=="save-event":
            _keys(args,("name",),("date",))
            label=_name(args["name"])
            day=_optional_date(args.get("date"))
            with closing(self._db()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                past=db.execute("""SELECT event_id FROM tournament_workflow_events_v1
                    WHERE owner=? AND name=? AND happened_on IS ?""",(owner,label,day)).fetchone()
                if past:
                    key=past[0]
                else:
                    if db.execute("SELECT COUNT(*) FROM tournament_workflow_events_v1 WHERE owner=?",(owner,)).fetchone()[0]>=MAX_WORKFLOW_EVENTS:
                        raise Denied("registry_full",409)
                    key=_new()
                    db.execute("INSERT INTO tournament_workflow_events_v1 VALUES(?,?,?,?)",(owner,key,label,day))
                return {"event":{"event_id":key,"name":label,"date":day}}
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
            _keys(args, ("name","slots"), ("opponent_id","event_id"))
            name = _name(args["name"])
            slots = RosterCatalog(self.load_catalog()).roster(args["slots"])
            with closing(self._db()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                event=args.get("event_id")
                if event is not None:
                    _require_event(db,owner,event)
                result=self._save_roster(db,owner,name,slots,args.get("opponent_id"))
                self._link_event_roster(db,owner,event,result["roster_id"])
                return result
        if op=="import-rosters":
            _keys(args, ("csv","preview"), ("reject_existing_name","event_id"))
            reject = args.get("reject_existing_name",False)
            event=args.get("event_id")
            if type(args["preview"]) is not bool or type(reject) is not bool:
                raise Invalid("CSV操作を確認してください")
            rows,errors = parse_rosters(args["csv"],RosterCatalog(self.load_catalog()))
            if errors or (args["preview"] and not reject and event is None):
                return {"entries":rows,"errors":errors}
            if reject and len(rows) != 1:
                raise Invalid("PGTMからの新規編成は確認した相手1人だけを登録してください")
            if reject and args["preview"] and event is None and not self.history.path.exists():
                return {"entries":rows,"errors":[]}
            with closing(self._db()) as db, db:
                if not args["preview"]:
                    db.execute("BEGIN IMMEDIATE")
                if event is not None:
                    _require_event(db,owner,event)
                if reject:
                    names = db.execute("SELECT name FROM tournament_opponents_v1 WHERE owner=?",(owner,)).fetchall()
                    if any(norm(row[0])==norm(rows[0]["name"]) for row in names):
                        raise Invalid("同名の相手が登録済みです。既存の編成を確認してください")
                if args["preview"]:
                    return {"entries":rows,"errors":[]}
                if reject:
                    result={"saved":[self._save_roster(db,owner,row["name"],row["slots"]) for row in rows],"errors":[]}
                    for saved in result["saved"]:
                        self._link_event_roster(db,owner,event,saved["roster_id"])
                    return result
                # Preserve ordering and multiplicity within a batch. Only a repeat
                # of the same normalized batch can reuse its write receipt.
                signature=sha256(("roster-batch-v1:"+_json(rows) if event is None else
                                  "roster-batch-event-v1:"+_json([event,rows])).encode()).hexdigest()
                prior=db.execute("SELECT result FROM tournament_roster_import_batches_v1 WHERE owner=? AND signature=?",
                                 (owner,signature)).fetchone()
                if prior:
                    return json.loads(prior[0])
                result={"saved":[self._save_roster(db,owner,row["name"],row["slots"]) for row in rows],"errors":[]}
                for saved in result["saved"]:
                    self._link_event_roster(db,owner,event,saved["roster_id"])
                db.execute("INSERT INTO tournament_roster_import_batches_v1 VALUES(?,?,?)",
                           (owner,signature,_json(result)))
                return result
        if op=="list-series":
            _keys(args, ("roster_id",))
            if not self.history.path.exists():
                raise Denied("registry_not_found",404)
            with closing(self._db()) as db:
                self._roster(db,owner,args["roster_id"])
                entries = db.execute("SELECT id FROM tournament_series_v1 WHERE owner=? AND roster=? ORDER BY rowid",
                                     (owner,args["roster_id"])).fetchall()
                result={"series":[{"id":key,"games":[{"game":game,**json.loads(row)}
                    for game,row in db.execute("SELECT game,record FROM tournament_games_v1 WHERE owner=? AND series=? ORDER BY game",
                                               (owner,key))]} for (key,) in entries]}
                unassigned=db.execute("SELECT record FROM tournament_unassigned_games_v1 WHERE owner=? AND roster=? ORDER BY rowid",
                                      (owner,args["roster_id"])).fetchall()
                for item in result["series"]:
                    detail=db.execute("""SELECT l.event,l.source_num,e.name,e.happened_on,d.round_label,d.played_on
                        FROM tournament_series_import_labels_v1 l
                        LEFT JOIN tournament_workflow_events_v1 e ON e.owner=l.owner AND e.event_id=l.event
                        LEFT JOIN tournament_workflow_series_details_v1 d ON d.owner=l.owner AND d.series_id=l.series_id
                        WHERE l.owner=? AND l.series_id=? LIMIT 1""",(owner,item["id"])).fetchone()
                    if detail:
                        item.update(zip(("event_id","set_number","event_name","event_date","round_label","played_on"),detail))
                from pvpoke_tournament_event_analysis import _records, _read_game
                changed = {(row.series,row.game):_read_game(row)
                           for row in _records(db, owner, rosters=[args["roster_id"]], limit=-1)
                           if row.edit_ref is not None}
                for item in result["series"]:
                    item["games"] = [{"game": g["game"], **changed.get((item["id"], g["game"]), g)}
                                     for g in item["games"]]
                if unassigned:
                    result["unassigned"]=[json.loads(row) for (row,) in unassigned]
                return result
        if op=="save-game":
            _keys(args, ("roster_id","lead","bench","outcome"), ("series_id","game","event_id","round_label","played_on"))
            row = _game(args["lead"],args["bench"],args["outcome"])
            event=args.get("event_id")
            round_label=_name(args["round_label"]) if args.get("round_label") not in UNKNOWN else None
            played_on=_optional_date(args.get("played_on"))
            if (round_label is not None or played_on is not None) and (event is None or args.get("series_id") is not None):
                raise Invalid("大会とラウンド・対戦日は新しいセットの登録時に指定してください")
            with closing(self._db()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                roster=args["roster_id"]
                self._roster(db,owner,roster)
                existing=args.get("series_id")
                if event is None:
                    key=self._series(db,owner,roster,existing)
                else:
                    _require_event(db,owner,event)
                    if existing is not None:
                        key=self._series(db,owner,roster,existing)
                        if not db.execute("""SELECT 1 FROM tournament_series_import_labels_v1
                            WHERE owner=? AND roster=? AND series_id=? AND event=?""",(owner,roster,key,event)).fetchone():
                            raise Denied("registry_game_conflict",409)
                    else:
                        key=self._event_series(db,owner,roster,event)
                        if round_label is not None or played_on is not None:
                            db.execute("INSERT INTO tournament_workflow_series_details_v1 VALUES(?,?,?,?)",
                                       (owner,key,round_label,played_on))
                    self._link_event_roster(db,owner,event,roster)
                return self._save_game(db,owner,key,args.get("game"),row)
        if op=="import-games":
            if args.get("roster_id") is None:
                return self._named_import(owner,args)
            _keys(args, ("roster_id","csv","preview"), ("series_id","event_id"))
            if type(args["preview"]) is not bool:
                raise Invalid("CSV操作を確認してください")
            catalog = RosterCatalog(self.load_catalog())
            with closing(self._db()) as db, db:
                db.execute("BEGIN IMMEDIATE" if not args["preview"] else "BEGIN")
                roster = args["roster_id"]
                slots = self._roster(db,owner,roster)
                event=args.get("event_id")
                explicit=args.get("series_id")
                if event is not None:
                    _require_event(db,owner,event)
                    if explicit is not None:
                        checked=self._series(db,owner,roster,explicit)
                        if not db.execute("""SELECT 1 FROM tournament_series_import_labels_v1
                            WHERE owner=? AND roster=? AND series_id=? AND event=?""",(owner,roster,checked,event)).fetchone():
                            raise Denied("registry_game_conflict",409)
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
                if event is not None:
                    # A reply may be lost after the transaction was committed.
                    # Use the same scoped receipt for deliberate manual replay;
                    # an unrelated earlier legacy set is never retroactively linked.
                    signature=sha256(_json([explicit,rows]).encode()).hexdigest()
                    prior=db.execute("""SELECT result FROM tournament_workflow_legacy_batches_v1
                        WHERE owner=? AND event_id=? AND roster=? AND signature=?""",
                        (owner,event,roster,signature)).fetchone()
                    if prior:
                        return json.loads(prior[0])
                    automatic=self._event_series(db,owner,roster,event) if rows[0][0] is None else None
                    saved=[self._save_game(db,owner,automatic or explicit or self._event_series(db,owner,roster,event,n),g,row)
                           for n,g,row in rows]
                    self._link_event_roster(db,owner,event,roster)
                    result={"saved":saved,"errors":[]}
                    db.execute("INSERT INTO tournament_workflow_legacy_batches_v1 VALUES(?,?,?,?,?)",
                               (owner,event,roster,signature,_json(result)))
                    return result
                automatic = self._series(db,owner,roster) if rows[0][0] is None else None
                saved = [self._save_game(db,owner,automatic or self._series(db,owner,roster,args.get("series_id"),s),g,row) for s,g,row in rows]
                return {"saved":saved,"errors":[]}
        raise Invalid("操作を確認してください")
