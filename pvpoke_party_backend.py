"""Party Builder worker and isolated SQLite storage.

Runs only inside the local PvPoke Web server, never through the MCP endpoint.
The public gateway already owns authentication, origin and body-size checks.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
import csv
import json
import logging
import math
import re
import secrets
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

import pvpoke_party_core as core
import pvpoke_archive as archives
import pvpoke_meta_presets as presets
import pvpoke_meta_live as meta_live
import pvpoke_iv_modes as iv_modes
from pvpoke_cp_candidates import matches as cp_matches, representative as cp_representative
from pvpoke_calculation_version import calculation_version
from pvpoke_direct_backend import DirectMatrixClient
from pvpoke_batch_v2 import valid_charged_pair
from pvpoke_party_owned_build import OWNED, IDEAL, load_candidates as owned_build_candidates

MAX_POOL = 48
MAX_META = meta_live.MAX_ROWS
SHIELDS_META = ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2))
MAX_PARTIES = 32
# A saved-scenario comparison can use three environments, each with up to five
# opposing rosters, 60 orders and 2 x 5 policy lines + one fixed exchange.
# Keep the whole latest comparison so resuming does not evict its first rows.
QUALITY_CACHE_LIMIT = 3 * 5 * 60 * 11


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _manual_iv_snapshot(value, members):
    """Canonical private draft values only; never a statement of ledger ownership."""
    from pvpoke_party_quality import owned_options_for

    if (type(value) is not dict or set(value) != {"v", "slots"}
            or type(value["v"]) is not int or value["v"] != 1
            or type(value["slots"]) is not list or len(value["slots"]) != 6):
        raise ValueError("保存する保有IV候補の形式が不正です")
    forms, rows = [], []
    for index, slot in enumerate(value["slots"]):
        if slot is None:
            forms.append(None)
            rows.append([])
            continue
        if (type(slot) is not dict or set(slot) != {"form", "ivs"}
                or type(slot["form"]) is not str or not re.fullmatch("[a-z0-9_]{1,100}", slot["form"])
                or index >= len(members) or slot["form"] != members[index].get("species")):
            raise ValueError(f"{index+1}枠目の保有IV候補と種・姿が一致しません")
        forms.append(slot["form"])
        rows.append(slot["ivs"])
    _, _, cleaned = owned_options_for({"owned_ivs": rows})
    return {"v": 1, "slots": [{"form": form, "ivs": values} if values else None
                             for form, values in zip(forms, cleaned)]}


def _retained_manual_iv_snapshot(content, members):
    """Older clients cannot send the field: preserve only still-identical forms."""
    try:
        previous = json.loads(content)
        old = _manual_iv_snapshot(previous["manual_iv_candidates"], previous["members"])
    except (TypeError, ValueError, KeyError, AttributeError):
        return None
    return {"v": 1, "slots": [slot if slot is not None and i < len(members)
                              and slot["form"] == members[i].get("species") else None
                              for i, slot in enumerate(old["slots"])]}


class PartyBuilder:
    def __init__(self, work):
        self.path = archives.archive_dir(work) / "team_builder.sqlite3"
        self._lock = threading.RLock()
        self._active = None
        self._active_run_owner = None
        self._cancel = False
        self._previous_global = None

    @property
    def running(self):
        with self._lock:
            return self._active is not None

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("PRAGMA busy_timeout=5000")
            db.execute("""CREATE TABLE IF NOT EXISTS parties(
                       id TEXT PRIMARY KEY, revision INTEGER NOT NULL, name TEXT NOT NULL,
                       content TEXT NOT NULL, updated INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS runs(
                       id TEXT PRIMARY KEY, status TEXT NOT NULL, details TEXT NOT NULL,
                       updated INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS party_run_owners(
                       job_id TEXT PRIMARY KEY, principal TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS cells(
                       key TEXT PRIMARY KEY, rating INTEGER NOT NULL,
                       created INTEGER NOT NULL)""")
            db.execute("CREATE TABLE IF NOT EXISTS meta_weights(species TEXT PRIMARY KEY, weight REAL NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS quality_cells(key TEXT PRIMARY KEY, result TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS party_instance_bindings_v1(
                       party_id TEXT PRIMARY KEY, party_revision INTEGER NOT NULL,
                       protection_enabled INTEGER NOT NULL, links TEXT NOT NULL)""")
            yield db

    def quality_results(self, keys):
        if not keys:
            return {}
        placeholders = ",".join("?" for _ in keys)
        with self._db() as db:
            return {key: json.loads(value) for key, value in db.execute(
                f"SELECT key,result FROM quality_cells WHERE key IN ({placeholders})", tuple(keys))}

    def save_quality_results(self, results):
        if not results:
            return
        with self._lock, self._db() as db:
            db.executemany("INSERT OR REPLACE INTO quality_cells VALUES(?,?)",
                           ((key, _json(value)) for key, value in results.items()))
            db.execute("""DELETE FROM quality_cells WHERE rowid IN
                       (SELECT rowid FROM quality_cells ORDER BY rowid DESC LIMIT -1 OFFSET ?)""",
                       (QUALITY_CACHE_LIMIT,))

    def meta_weights(self, changes=None):
        """Owner-wide defaults; atomic per-species patches preserve unrelated edits."""
        if changes is not None:
            if not isinstance(changes, dict) or len(changes) > MAX_META:
                raise ValueError("重要度の更新は最大500種のオブジェクトです")
            for sid, value in changes.items():
                if (not isinstance(sid, str) or not re.fullmatch(r"[a-z0-9_]{1,100}", sid)
                    or isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value < 0):
                    raise ValueError("重要度はポケモンIDと0以上の有限数で指定してください")
        with self._lock, self._db() as db:
            if changes:
                db.executemany("""INSERT INTO meta_weights VALUES(?,?)
                    ON CONFLICT(species) DO UPDATE SET weight=excluded.weight""", changes.items())
            return {"weights": dict(db.execute("SELECT species,weight FROM meta_weights"))}

    @staticmethod
    def _legacy_scope(db, table):
        """Use the existing owner default on migrated databases; older DBs are single-owner."""
        if table not in {"parties", "runs"}:
            raise ValueError("Unknown party storage table")
        if any(col[1] == "owner_scope" for col in db.execute(f"PRAGMA table_info({table})")):
            return "owner_scope='owner'"
        return "1=1"

    @staticmethod
    def _practice_visibility(db, owner):
        legacy_scope = PartyBuilder._legacy_scope(db, "parties")
        if not owner or legacy_scope == "1=1":
            return legacy_scope, ()
        return f"({legacy_scope} OR owner_scope=?)", (f"practice:{owner}",)

    def list_parties(self, *, owner=None):
        with self._db() as db:
            scope, owner_params = self._practice_visibility(db, owner)
            return {"items": [{"id": x[0], "revision": x[1], "name": x[2], "member_count": x[3]}
                              for x in db.execute(
                                  f"SELECT id,revision,name,json_array_length(content, '$.members') "
                                  f"FROM parties WHERE {scope} ORDER BY updated DESC LIMIT ?",
                                  (*owner_params, MAX_PARTIES))]}

    def get_party(self, pid, *, owner=None):
        if not isinstance(pid, str) or len(pid) > 64:
            raise ValueError("パーティIDが不正です")
        with self._db() as db:
            scope, owner_params = self._practice_visibility(db, owner)
            row = db.execute(f"SELECT revision,name,content FROM parties WHERE id=? AND {scope}",
                             (pid, *owner_params)).fetchone()
        if row is None:
            raise ValueError("保存したパーティが見つかりません")
        from pvpoke_party_instance_binding import without_private_fields
        return {"id": pid, "revision": row[0], "name": row[1], **without_private_fields(json.loads(row[2]))}

    def save_party(self, payload, *, inventory=None, owner=None):
        name, members = payload.get("name"), payload.get("members")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError("パーティ名は1〜60文字で入力してください")
        if not isinstance(members, list) or len(members) > 6 or any(not isinstance(x, dict) for x in members):
            raise ValueError("パーティは最大6体の配列で指定してください")
        pid = payload.get("id") or uuid.uuid4().hex
        rev = payload.get("revision", 0)
        practice_opponent = payload.get("practice_opponent") is True
        if practice_opponent and (not owner or rev != 0):
            raise ValueError("練習相手の保存先を確認できません")
        if not isinstance(pid, str) or len(pid) > 64 or type(rev) is not int or rev < 0:
            raise ValueError("保存のrevisionが不正です")
        # Physical identities are private sidecar evidence, not combatant fields.
        from pvpoke_party_instance_binding import without_private_fields
        members = without_private_fields(members)
        binding_request = payload.get("owned_bindings")
        has_bindings = "owned_bindings" in payload
        has_protection = "protection_enabled" in payload
        if has_protection and type(payload["protection_enabled"]) is not bool:
            raise ValueError("保護設定はON/OFFで指定してください")
        if has_bindings:
            if inventory is None:
                raise ValueError("保有個体を確認できません")
            from pvpoke_party_instance_binding import verify_bindings
            links = verify_bindings(inventory, members, binding_request)
        content = {k: payload.get(k) for k in (
            "members", "locked_slots", "manual_pair_tags", "meta_preset_id", "meta_sha256",
            "group_weights", "ruleset", "mega_rules", "opponents", "candidate_pool", "strategy", "strategy_refinement",
            "opponent_uncertainty", "opponent_hypotheses")}
        content = without_private_fields(content)
        content["members"] = members
        if "quality_locks" in payload:
            from pvpoke_party_quality import locks_for
            content["quality_locks"] = locks_for({"locks": payload["quality_locks"]})
        has_manual = "manual_iv_candidates" in payload
        if has_manual:
            content["manual_iv_candidates"] = _manual_iv_snapshot(payload["manual_iv_candidates"], members)

        def serialized_content():
            result = _json(content)
            if len(result.encode("utf-8")) > 100_000:
                raise ValueError("保存データが大きすぎます")
            return result

        serialized = serialized_content()
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if practice_opponent and self._legacy_scope(db, "parties") == "1=1":
                # Older releases already filter this existing schema shape.
                # Keep practice records out of their legacy namespace on rollback.
                db.execute("ALTER TABLE parties ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'owner'")
            scope, owner_params = self._practice_visibility(db, owner)
            current = db.execute(f"SELECT revision,content,name FROM parties WHERE id=? AND {scope}",
                                 (pid, *owner_params)).fetchone()
            if practice_opponent:
                practice_scope = f"practice:{owner}"
                if current is not None:
                    if (current == (1, serialized, name.strip()) and
                            db.execute("SELECT owner_scope FROM parties WHERE id=?", (pid,)).fetchone() == (practice_scope,)):
                        return {"id": pid, "revision": 1, "saved": True}
                    raise RuntimeError("保存競合: 同じ保存番号がすでに使われています")
                names = db.execute(f"SELECT name FROM parties WHERE {scope}", owner_params).fetchall()
                if any(saved_name.casefold() == name.strip().casefold() for saved_name, in names):
                    raise RuntimeError("同じ名前のパーティがあります")
            if current is None:
                if rev != 0:
                    raise ValueError("保存先が存在しません。新規作成してください")
                if db.execute(f"SELECT count(*) FROM parties WHERE {scope}", owner_params).fetchone()[0] >= MAX_PARTIES:
                    raise ValueError("保存できるパーティは最大32件です")
                try:
                    fields = (pid, 1, name.strip(), serialized, int(time.time()))
                    if practice_opponent:
                        db.execute("INSERT INTO parties(id,revision,name,content,updated,owner_scope) VALUES(?,?,?,?,?,?)",
                                   (*fields, practice_scope))
                    else:
                        db.execute("INSERT INTO parties(id,revision,name,content,updated) VALUES(?,?,?,?,?)", fields)
                except sqlite3.IntegrityError as exc:
                    raise ValueError("保存先を利用できません。新規作成してください") from exc
                rev = 1
            else:
                if current[0] != rev:
                    raise RuntimeError("保存競合: 別のタブで編集されています")
                if not has_manual:
                    retained = _retained_manual_iv_snapshot(current[1], members)
                    if retained is not None:
                        content["manual_iv_candidates"] = retained
                        serialized = serialized_content()
                result = db.execute(
                    f"UPDATE parties SET revision=?,name=?,content=?,updated=? WHERE id=? AND revision=? AND {scope}",
                    (rev + 1, name.strip(), serialized, int(time.time()), pid, rev, *owner_params))
                if result.rowcount != 1:
                    raise RuntimeError("保存競合: 別のタブで編集されています")
                rev += 1
            previous = db.execute("SELECT party_revision,protection_enabled,links FROM party_instance_bindings_v1 WHERE party_id=?", (pid,)).fetchone()
            # Existing parties without verified sidecar have unknown identity.
            protection = payload["protection_enabled"] if has_protection else bool(previous[1]) if previous else True
            # Without an explicit identity selection, a save is ambiguous:
            # same IV can be a different physical copy. Preserve previous evidence
            # conservatively as unresolved, but never report it as a slot binding.
            from pvpoke_party_instance_binding import DEFER
            unresolved = []
            prior = {"slots":[], "unresolved":[]}
            if previous:
                prior = json.loads(previous[2])
                if isinstance(prior, list):
                    prior = {"slots":prior,"unresolved":[]}
            if not has_bindings:
                links = [DEFER] * len(members)
            else:
                # Revalidate under the party write transaction. SQLite files
                # are separate, so later observation changes remain stale.
                links = verify_bindings(inventory, members, binding_request)
            if not has_bindings or DEFER in links:
                unresolved = list(prior["unresolved"])
                for idx,link in enumerate(prior["slots"]):
                    if link is not None and (idx>=len(links) or links[idx]==DEFER):
                        unresolved.append(link)
            links=[None if link==DEFER else link for link in links]
            evidence = {"slots": links, "unresolved": unresolved}
            db.execute("""INSERT INTO party_instance_bindings_v1 VALUES(?,?,?,?)
                       ON CONFLICT(party_id) DO UPDATE SET party_revision=excluded.party_revision,
                       protection_enabled=excluded.protection_enabled, links=excluded.links""",
                       (pid, rev, int(protection), _json(evidence)))
        return {"id": pid, "revision": rev, "saved": True}

    def party_instance_status(self, pid, *, inventory, owner=None):
        with self._db() as db:
            scope, owner_params = self._practice_visibility(db, owner)
            row = db.execute(f"""SELECT parties.revision, parties.content, b.protection_enabled,b.links
                FROM parties LEFT JOIN party_instance_bindings_v1 b ON b.party_id=parties.id
                AND b.party_revision=parties.revision WHERE parties.id=? AND {scope}""", (pid, *owner_params)).fetchone()
        if row is None:
            raise ValueError("保存したパーティが見つかりません")
        members = json.loads(row[1])["members"]
        from pvpoke_party_instance_binding import resolve_bindings
        evidence = json.loads(row[3]) if row[3] is not None else {"slots":[None]*len(members),"unresolved":[]}
        if isinstance(evidence, list):
            evidence = {"slots":evidence,"unresolved":[]}
        ledger_revision, slots = resolve_bindings(inventory, members, evidence["slots"])
        # Never give a projection with a concurrent party revision or a
        # changed ledger snapshot. Not a cross-file transaction/cleanup permit.
        if self.get_party(pid, owner=owner)["revision"] != row[0] or inventory.revision() != ledger_revision:
            raise RuntimeError("保有個体またはパーティが更新されました")
        return {"party_revision": row[0], "ledger_revision":ledger_revision,
                "protection_enabled": bool(row[2]) if row[2] is not None else None,
                "unresolved_count":len(evidence["unresolved"]), "slots": slots}

    def protection_projection(self, *, inventory):
        """Owner-only conservative review facts, never deletion/cleanup permission."""
        from pvpoke_party_instance_binding import assert_owner
        assert_owner(inventory)
        # Read one party snapshot. A legacy unlinked party or a stale observation
        # conservatively protects its group (form + exact IV), not a guessed copy.
        with self._db() as db:
            scope = self._legacy_scope(db, "parties")
            rows = db.execute(f"""SELECT parties.id,parties.revision,parties.content,
                b.protection_enabled,b.links FROM parties LEFT JOIN party_instance_bindings_v1 b
                ON b.party_id=parties.id AND b.party_revision=parties.revision WHERE {scope}""").fetchall()
        ledger = inventory.revision()
        versions, groups, identities = [], [], set()
        for pid, rev, content, protection, raw in rows:
            versions.append((pid,rev))
            if protection == 0:
                continue
            party = json.loads(content)
            evidence = json.loads(raw) if raw else {"slots":[],"unresolved":[]}
            if isinstance(evidence,list):
                evidence={"slots":evidence,"unresolved":[]}
            # Group-level conservative exclusion cannot claim individual identity.
            for member in [*party.get("members",[]), *(link.get("observed",{}) for link in evidence["unresolved"])]:
                if isinstance(member,dict) and member.get("species"):
                    group = {"species":member["species"], **{k:member.get(k) for k in ("atk","def","hp")}}
                    if group not in groups:
                        groups.append(group)
            # Keep IDs even when current record is stale; only exclude, never delete.
            identities.update(link["instance_id"] for link in [*evidence["slots"],*evidence["unresolved"]] if link)
        # A linked copy may have evolved/purified since it was saved. Include
        # both historical and current observed groups, not just original form.
        if identities:
            with inventory.store._reader() as db:
                if not inventory._exists(db) or inventory._revision(db)!=ledger:
                    raise RuntimeError("保有個体の保護を確認できません")
                for ident in identities:
                    observed=inventory._instance(db,ident)
                    if not observed or not observed.get("species_id"):
                        raise RuntimeError("保有個体の保護を確認できません")
                    ivs=observed.get("ivs",{})
                    group={"species":observed["species_id"],"atk":ivs.get("attack"),
                           "def":ivs.get("defense"),"hp":ivs.get("hp")}
                    if group not in groups:
                        groups.append(group)
        with self._db() as db:
            scope = self._legacy_scope(db, "parties")
            after = db.execute(f"SELECT id,revision FROM parties WHERE {scope}").fetchall()
        if sorted(after) != sorted(versions) or inventory.revision()!=ledger:
            raise RuntimeError("保護対象が更新されました")
        return {"ledger_revision":ledger,"party_revisions":versions,"protected_groups":groups,
                "protected_instance_ids":sorted(identities),"cleanup_authorized":False}

    def run_status(self, job_id, *, run_owner=None, internal=False):
        if not isinstance(job_id, str) or len(job_id) > 64:
            raise ValueError("ジョブIDが不正です")
        with self._db() as db:
            scope = self._legacy_scope(db, "runs")
            row = db.execute(f"""SELECT status,details FROM runs
                LEFT JOIN party_run_owners ON party_run_owners.job_id=runs.id
                WHERE runs.id=? AND {scope} AND
                (principal=? OR (principal IS NULL AND ?))""",
                (job_id, run_owner, run_owner in (None, "instance"))).fetchone()
        if row is None:
            raise ValueError("ジョブIDが見つかりません")
        data = json.loads(row[1])
        if not internal:
            data.pop("_pattern", None)
            data.pop("_comparison", None)
        return {"job_id": job_id, "status": row[0], **data}

    def compare_selection(self, job_id, selection, *, run_owner):
        """Read one authorized, completed job without modifying the stored report."""
        from pvpoke_party_diagnostic import projection

        if not run_owner:
            raise ValueError("分析の所有者を確認してください")
        job = self.run_status(job_id, run_owner=run_owner, internal=True)
        filters = job.get("_comparison")
        if job["status"] != "done" or not isinstance(filters, dict):
            raise ValueError("比較元の分析結果を確認できません。再分析してください")
        try:
            comparison = projection(job["result"], filters, run_key=job_id, selection=selection)
        except (KeyError, IndexError, ValueError, TypeError, OverflowError) as exc:
            raise ValueError("比較に必要なデータが不足しているか、条件が変わりました") from exc
        return {"job_id": job_id, "selection": selection, "comparison": comparison}

    def _record(self, jid, status, data):
        if not jid:
            return
        with self._lock, self._db() as db:
            scope = self._legacy_scope(db, "runs")
            db.execute(f"""INSERT INTO runs(id,status,details,updated) VALUES(?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET status=excluded.status,
                       details=excluded.details,updated=excluded.updated WHERE {scope}""",
                       (jid, status, _json(data), int(time.time())))
            if status == "queued" and self._active == jid and self._active_run_owner is not None:
                db.execute("INSERT INTO party_run_owners VALUES (?,?)",
                           (jid, self._active_run_owner))
            # Retention is independent for each principal and legacy jobs.
            principal = self._active_run_owner if self._active == jid else None
            stale = db.execute(f"""SELECT runs.id FROM runs LEFT JOIN party_run_owners
                       ON party_run_owners.job_id=runs.id
                       WHERE {scope} AND principal IS ?
                       ORDER BY updated DESC,runs.rowid DESC LIMIT -1 OFFSET 32""", (principal,)).fetchall()
            if stale:
                db.executemany(f"DELETE FROM runs WHERE id=? AND {scope}", stale)
                db.executemany("DELETE FROM party_run_owners WHERE job_id=?", stale)

    @staticmethod
    def _normalize(rows, catalog, species, cpms, engine, label):
        if not isinstance(rows, list) or not rows:
            raise ValueError(label + "を登録してください")
        prepared = []
        for i, raw in enumerate(rows):
            if not isinstance(raw, dict):
                raise ValueError(label + "の形式が不正です")
            sid = str(raw.get("species") or "").strip().lower()
            # PvPoke CSV export adds -shadow to the actual _shadow species ID.
            # Canonicalize before catalog/legality checks; never change the source CSV.
            if sid.endswith("_shadow-shadow"):
                sid = sid.removesuffix("-shadow")
            if not sid:
                raise ValueError(f"{label}: {i + 1}枠目のポケモンが未選択です")
            p = catalog.get(sid)
            if p is None:
                raise ValueError(label + ": 未登録ポケモン " + sid)
            moves = [raw.get(k, "") for k in ("fast", "charged1", "charged2")]
            if any(not isinstance(move, str) for move in moves):
                raise ValueError(label + ": 技の形式が不正です " + sid)
            moves = [move.strip().upper() for move in moves]
            if (moves[0] not in p["fastMoves"] or
                not valid_charged_pair(moves[1], moves[2], p["chargedMoves"])):
                raise ValueError(label + ": 技構成が不正です " + sid)
            ivs = [raw.get(k) for k in ("atk", "def", "hp")]
            observed_cp = raw.get("observed_cp")
            level_override = raw.get("level_override")
            if observed_cp is not None:
                if type(observed_cp) is not int or not 10 <= observed_cp <= engine.CP_CAP:
                    raise ValueError(f"{label}: CPは10〜{engine.CP_CAP}の整数で指定してください")
                known = not all(v is None for v in ivs)
                if known and any(type(v) is not int or not 0 <= v <= 15 for v in ivs):
                    raise ValueError(label + ": 個体値は0〜15の整数を3つ指定してください")
                pokemon = species[sid]
                levels = iv_modes._levels(pokemon, cpms, engine.MAX_LEVEL)
                if level_override is not None:
                    levels = [(lv, cpm) for lv, cpm in levels if lv == level_override]
                floor = iv_modes.species_iv_floor(pokemon, moves)
                candidates = (c for c in cp_matches(pokemon["baseStats"], levels, observed_cp, ivs if known else None)
                              if min(c.attack, c.defense, c.stamina) >= floor)
                best = cp_representative(candidates, pokemon["baseStats"], cpms)
                if best is None:
                    raise ValueError(f"{label}: {sid} の指定CP・個体値に一致する個体がありません")
                ivs = [best.attack, best.defense, best.stamina]
                level_override = best.level
            elif all(x is None for x in ivs):
                atk, defense, hp, _ = iv_modes.select_opponent_ivs(
                    species[sid], cpms, "default", moves=moves,
                    cp_cap=engine.CP_CAP, level_cap=engine.MAX_LEVEL)
                ivs = [atk, defense, hp]
            if any(type(v) is not int or not 0 <= v <= 15 for v in ivs):
                raise ValueError(label + ": 個体値は0〜15の整数を3つ指定してください")
            source = dict(zip(engine.HEADER, [sid, *moves, *ivs]))
            if level_override is not None:
                source["level_override"] = level_override
            raw_ml = raw.get("mega_level")
            raw_c3 = raw.get("charged3")
            if (raw_ml is not None and raw_ml != "") or (raw_c3 is not None and str(raw_c3).strip()):
                from pvpoke_mega import is_mega_form
                sp_tags = set(p.get("tags") or ()) | set(species[sid].get("tags") or ())
                mega_capable = is_mega_form(sid) or ("mega" in sp_tags)
                if raw_ml is not None and raw_ml != "":
                    if type(raw_ml) is not int or not 1 <= raw_ml <= 4:
                        raise ValueError(label + ": mega_levelは1〜4の整数で指定してください")
                    if not mega_capable:
                        raise ValueError(label + ": メガレベルはメガ・ゲンシ形態のみ指定できます")
                    source["mega_level"] = raw_ml
                if raw_c3 is not None and str(raw_c3).strip():
                    c3 = str(raw_c3).strip().upper()
                    if not mega_capable:
                        raise ValueError(label + ": 追加ゲージ技はメガ・ゲンシ形態のみ指定できます")
                    has_extra_key = ("extraChargedMoves" in p) or ("extraChargedMoves" in species[sid])
                    extra = set(p.get("extraChargedMoves") or species[sid].get("extraChargedMoves") or ())
                    if has_extra_key and c3 not in extra:
                        raise ValueError(label + ": 未対応の追加ゲージ技です " + sid)
                    if c3 in moves[1:]:
                        raise ValueError(label + ": 追加ゲージ技が通常ゲージ技と重複しています " + sid)
                    source["charged3"] = c3
            p0 = engine.optimize([source], species, cpms, label)[0]
            if observed_cp is not None and p0["cp"] != observed_cp:
                raise ValueError(f"{label}: {sid} の指定CPを再現できません")
            if "mega_level" in source and "mega_level" not in p0:
                p0["mega_level"] = source["mega_level"]
            if "charged3" in source and "charged3" not in p0:
                p0["charged3"] = source["charged3"]
            p0["id"] = core.combatant_id(p0)
            p0["meta_group_id"] = str(raw.get("meta_group_id") or sid)
            # Species clause intentionally separate from battle identity.
            p0["roster_clause_id"] = str(species[sid].get("dex") or sid.replace("_shadow", ""))
            prepared.append(p0)
        return prepared

    @staticmethod
    def _unique(rows):
        return list({r["id"]: r for r in reversed(rows)}.values())[::-1]

    def start(self, args, *, catalog, species, cpms, engine, work, global_lock, global_status,
              release_owner=None, run_owner=None):
        if not isinstance(args, dict) or args.get("mode") not in ("analyze", "select", "build", "strategy", "practice_draw"):
            raise ValueError("パーティ計算モードが不正です")
        if "pattern_match" in args and (args["mode"] != "select" or not isinstance(args["pattern_match"], str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{64}", args["pattern_match"])):
            raise ValueError("試合の参照が不正です")
        if "spectator" in args:
            from pvpoke_party_spectator import validate
            validate(args, engine)
            if run_owner is None:
                raise ValueError("観戦の所有者を確認してください")
        if run_owner is not None and (type(run_owner) is not str or
                not re.fullmatch(r"instance|oauth:[a-f0-9]{64}", run_owner)):
            raise ValueError("計算の所有者を確認してください")
        if args.get("_resolved_scenarios") and run_owner is None:
            raise ValueError("シナリオの保存先を確認してください")
        if "quality" in args:
            from pvpoke_party_quality import dynamic, locks_for, owned_options_for
            dynamic.settings(args["quality"])
            locks_for(args["quality"])
            owned_options_for(args["quality"])
        if args["mode"] == "practice_draw":
            from pvpoke_party_selection_practice import OPPONENT_MODES
            if args.get("opponent_mode") not in OPPONENT_MODES or args.get("opponents"):
                raise ValueError("相手の抽選条件が不正です")
        if "practice_slots" in args:
            slots = args["practice_slots"]
            if (args["mode"] != "select" or not isinstance(slots, list) or len(slots) != 3
                    or any(type(i) is not int or not 0 <= i < 6 for i in slots) or len(set(slots)) != 3
                    or args.get("auto_replacements") or args.get("auto_complete")):
                raise ValueError("選出練習は異なる3枠を順に指定してください")
        self._mega_policy_from_args(args, engine_cp_cap=getattr(engine, "CP_CAP", 1500))
        if os.environ.get("PVP_ENGINE", "browser").lower() not in ("direct", "node"):
            raise ValueError("パーティ計算はDirectエンジンが必要です")
        with global_lock, self._lock:
            if self._active is not None or global_status.get("state") in ("running", "cancelling"):
                raise RuntimeError("他の計算中です。完了後に開始してください")
            jid = uuid.uuid4().hex
            prev_global = (global_status, global_lock, dict(global_status))
            self._active = jid
            self._active_run_owner = run_owner
            self._cancel = False
            self._previous_global = prev_global
            try:
                self._active_started = time.monotonic()
                self._record(jid, "queued", {
                    "message": "準備しています", "progress": 0,
                    "elapsed_seconds": 0.0, "eta_seconds": None,
                })
                global_status["state"] = "running"
                global_status["message"] = "パーティ作成の計算中"
                task = threading.Thread(target=self._worker, args=(
                    jid, args, catalog, species, cpms, engine, work, global_lock, release_owner), daemon=True)
                task.start()
            except Exception:
                self._active = None
                self._active_run_owner = None
                self._active_started = None
                self._previous_global = None
                global_status["state"] = prev_global[2].get("state", "idle")
                global_status["message"] = prev_global[2].get("message", "")
                raise
        return {"job_id": jid, "status": "queued"}

    def cancel(self, jid, *, run_owner=None):
        with self._lock:
            allowed = (run_owner in (None, "instance") if self._active_run_owner is None
                       else run_owner == self._active_run_owner)
            if not jid or jid != self._active or not allowed:
                return {"cancel_requested": False}
            self._cancel = True
            return {"cancel_requested": True}

    def _worker(self, jid, args, catalog, species, cpms, engine, work, global_lock, release_owner=None):
        started = time.monotonic()
        with self._lock:
            self._active_started = started
        try:
            result = self._compute(jid, args, catalog, species, cpms, engine, work)
            internal = {}
            if result.get("workspace") or result.get("kind") == "strategic_preview":
                # The projection belongs to the same run, owner and retention period.
                # Persist only its minimal inputs, never the full analysis request.
                keys = ("group_weights", "complement_groups", "scenario_refs")
                inputs = {key: args[key] for key in keys if key in args}
                if args.get("_resolved_scenarios") is not None:
                    # Omit saved names, source notes, moves and build details.
                    inputs["_resolved_scenarios"] = [
                        dict(id=s["id"], revision=s["revision"],
                             rows=[dict(species=r["species"], weight=r["weight"]) for r in s["rows"]])
                        for s in args["_resolved_scenarios"]]
                internal["_comparison"] = inputs
            result["elapsed_seconds"] = round(time.monotonic() - started, 2)
            private = result.pop("_pattern", None)
            if private:
                internal["_pattern"] = private
            self._record(jid, "done", {**internal, "progress": 100,
                         "elapsed_seconds": result["elapsed_seconds"], "eta_seconds": 0, "result": result})
        except Exception as exc:
            status = "cancelled" if str(exc) == "cancelled" else "error"
            # Background exceptions can contain internal file paths, SQL
            # details or subprocess output. Do not persist them in a status
            # record readable through the authenticated browser API.
            if status == "cancelled":
                message = "cancelled"
            elif isinstance(exc, ValueError):
                # Keep established, actionable input-validation feedback.
                message = str(exc)[:400]
            else:
                logging.warning("Party worker failed: %s", type(exc).__name__)
                message = "パーティ計算に失敗しました。再試行してください"
            self._record(jid, status, {"message": message, "progress": 0})
        finally:
            # Always acquire the shared web lock before this worker lock.
            # The reverse order could deadlock with a concurrent start request.
            with global_lock, self._lock:
                if self._active == jid:
                    self._active = None
                    self._active_run_owner = None
                    if self._previous_global:
                        status, _, previous = self._previous_global
                        status.clear()
                        status.update(previous)
                        self._previous_global = None
                    if release_owner is not None:
                        try:
                            release_owner()
                        except Exception:
                            pass

    @staticmethod
    def _mega_policy_from_args(args, *, engine_cp_cap=None):
        from pvpoke_mega import resolve_battle_rules, resolve_party_mega_rules
        ruleset = args.get("ruleset", "cp1500-lv50")
        raw_mega = args.get("mega_rules")
        if raw_mega is not None:
            if not isinstance(raw_mega, dict):
                raise ValueError("メガルール設定はオブジェクトで指定してください")
            rule_input = {"ruleset": ruleset, **raw_mega}
        else:
            rule_input = ruleset
        policy = resolve_party_mega_rules(rule_input)
        if engine_cp_cap is not None:
            meta_rules = raw_mega if isinstance(raw_mega, dict) else {}
            battle_rule = resolve_battle_rules({
                "league": meta_rules.get("league"),
                "cup_id": policy["effective_cup"],
                "cp_cap": meta_rules.get("cp_cap"),
            })
            if battle_rule["cp_cap"] not in (None, engine_cp_cap) or policy["effective_cup"] in (
                "ultra", "open_ultra", "ultra_mega", "master", "open_master"
            ) and engine_cp_cap == 1500:
                raise ValueError(f"現在はCP{engine_cp_cap}（スーパーリーグ系）のみ対応しています")
        if not policy["rule_verified"] or policy["max_megas_in_three"] is None:
            raise ValueError("大会・カップのメガ許可数が未確認のため、一律1体と仮定して計算できません")
        return policy

    def _compute(self, jid, args, catalog, species, cpms, engine, work):
        if "spectator" in args:
            from pvpoke_party_spectator import compute
            return compute(self, jid, args, catalog, species, cpms, engine, work)
        mega_policy = self._mega_policy_from_args(args, engine_cp_cap=getattr(engine, "CP_CAP", 1500))
        effective_six_mega_cap = self._effective_six_mega_cap(mega_policy)
        strategic = args.get("strategic_preview",False)
        if type(strategic) is not bool or strategic and (
                args["mode"] not in ("build","analyze") or args.get("auto_complete")
                or args.get("auto_replacements") or args.get("mode")=="build" and not args.get("complete_partial")):
            raise ValueError("補完と選出の比較条件が不正です")
        if args["mode"] == "strategy":
            return self._strategy(jid, args, catalog, species, cpms, engine, work)
        own_raw = args.get("members")
        locked_raw = []
        build_from_meta = False
        owned_build = None
        build_source = args.get("build_source")
        if ("build_source" in args and (args["mode"] != "build" or build_source not in (OWNED,IDEAL)
                or args.get("complete_partial") is not True)):
            raise ValueError("構築候補の指定が不正です")
        complete_partial = args.get("complete_partial", False)
        if type(complete_partial) is not bool or (complete_partial and args["mode"] != "build"):
            raise ValueError("入力枠からの補完は自動構築で指定してください")
        completion_heatmap = args.get("completion_heatmap", False)
        if type(completion_heatmap) is not bool or (completion_heatmap and args["mode"] not in ("build", "analyze")):
            raise ValueError("6体の相性表は構築または分析で指定してください")
        auto_complete = args["mode"] in ("analyze", "select") and args.get("auto_complete") is True
        refine = args.get("strategy_refinement", args["mode"] == "build" or auto_complete)
        if type(refine) is not bool:
            raise ValueError("詳細戦略の統合は真偽値で指定してください")
        uncertainty_enabled = args.get('opponent_uncertainty', False)
        if type(uncertainty_enabled) is not bool:
            raise ValueError('技・IV感度比較は真偽値で指定してください')
        hypotheses = []
        if uncertainty_enabled:
            raw_hypotheses = args.get('opponent_hypotheses', [])
            if not isinstance(raw_hypotheses, list) or len(raw_hypotheses) > 8:
                raise ValueError('相手の追加技仮説は最大8件です')
            if raw_hypotheses:
                hypotheses = self._unique(self._normalize(raw_hypotheses, catalog, species, cpms, engine, '相手の追加技仮説'))
        seek_swaps = args["mode"] in ("analyze", "select") and (
            args.get("auto_replacements") is True or auto_complete)
        if (args.get("auto_replacements") not in (None, True, False) or
                args.get("auto_complete") not in (None, True, False)):
            raise ValueError("入れ替え探索の指定が不正です")
        if not isinstance(own_raw, list):
            raise ValueError("自分のパーティ入力が必要です")
        if args["mode"] == "build":
            indices = args.get("locked_slots") or []
            if (not isinstance(indices, list) or
                any(type(i) is not int or i < 0 or i >= min(6, len(own_raw)) for i in indices)):
                raise ValueError("固定枠の指定が正しくありません")
            if complete_partial:
                indices = self._partial_completion_slots(own_raw, indices)
            locked_raw = [own_raw[i] for i in dict.fromkeys(indices)]
            raw_candidates = args.get("candidate_pool", [])
            if raw_candidates is None:
                raw_candidates = []
            if not isinstance(raw_candidates, list):
                raise ValueError("自動構築の候補形式が正しくありません")
            if build_source == OWNED:
                if raw_candidates:
                    raise ValueError("保有モードは手持ち台帳のみを空き枠の候補にします")
                if args.get("ruleset","cp1500-lv50") != "cp1500-lv50" or args.get("mega_rules"):
                    return {"kind":"owned_build_unavailable","inventory":{"status":"unsupported_rules"}}
                from pvpoke_mega import is_mega_form
                fixed = self._normalize(locked_raw,catalog,species,cpms,engine,"入力済み枠") if locked_raw else []
                if len(set(x["roster_clause_id"] for x in fixed)) != len(fixed):
                    raise ValueError("入力済み枠に同じ種族が複数あります")
                if any(is_mega_form(x["species"]) or x["species"].startswith("minior") for x in fixed):
                    return {"kind":"owned_build_unavailable","inventory":{"status":"unsupported_rules"}}
                needed = 6-len(fixed)
                # The completely filled analysis does not require inventory
                # access or discover previously entered rows as owned.
                carried, owned_build = (
                    owned_build_candidates(catalog=catalog,species=species,cpms=cpms,engine=engine,fixed=fixed,
                        capacity=MAX_POOL-len(fixed),pages=4 if "quality" in args or strategic else 1,
                        diversify_forms=strategic,
                        normalize=lambda rows:self._normalize(
                            rows,catalog,species,cpms,engine,"手持ち個体"))
                    if needed else ([], {"source":OWNED,"status":"ok","ledger_revision":None,
                                      "eligible_records":0,"compared_configurations":0,"unique_additional_species":0}))
                owned_build.update(fixed_count=len(fixed),required_additional_species=needed)
                if owned_build["status"] != "ok" or owned_build["unique_additional_species"] < needed:
                    return {"kind":"owned_build_unavailable","inventory":{
                        **owned_build,"status":("insufficient" if owned_build["status"]=="ok" else owned_build["status"])}}
            if complete_partial and len(locked_raw) == 6:
                raw_candidates = []
            pool_raw = locked_raw + raw_candidates
            # Only a wholly empty roster may fall back to the selected meta.
            build_from_meta = (not raw_candidates if complete_partial else
                               not pool_raw and all(
                                   isinstance(row, dict) and not (row.get("species") or row.get("raw_name"))
                                   for row in own_raw
                               ))
        else:
            pool_raw = own_raw
        if owned_build is not None:
            # All new cards are already normalized at their observed current
            # CP/PL. No access to the legacy theoretical meta fallback.
            pool_raw = fixed + carried
            build_from_meta = False
        if not build_from_meta and not 1 <= len(pool_raw) <= MAX_POOL:
            raise ValueError("固定枠を含む候補は1〜48体までです")
        if args["mode"] != "build" and len(own_raw) != 6:
            raise ValueError("分析するパーティは6体必要です")
        if args["mode"] == "build" and not build_from_meta and len(pool_raw) < 6:
            raise ValueError("自動構築は6体以上の候補が必要です")
        pool = (self._unique(pool_raw) if owned_build is not None else
                self._unique(self._normalize(pool_raw,catalog,species,cpms,engine,"自分の候補")) if pool_raw else [])
        if any(p["species"].startswith("minior") for p in pool):
            raise ValueError("メテノの対面ごとの最良戦略は単一の実行可能戦略ではないため、パーティ計算では未対応です")
        if len(pool) < 6 and args["mode"] == "build" and not build_from_meta:
            raise ValueError("異なる候補が6体必要です")
        if args["mode"] != "build" and len(pool) != 6:
            raise ValueError("同じポケモン・技・個体値の重複があります")
        clauses = [p["roster_clause_id"] for p in pool]
        if args["mode"] != "build" and len(set(clauses)) != 6:
            raise ValueError("同種のポケモンは6体へ重複登録できません")
        from pvpoke_mega import is_mega_form
        if args["mode"] != "build" and sum(1 for p in pool if is_mega_form(p["species"])) > mega_policy["max_megas_in_six"]:
            raise ValueError(f"6体登録のメガ候補上限（最大{mega_policy['max_megas_in_six']}体）を超えています")
        if args["mode"] == "practice_draw":
            if args.get("ruleset", "cp1500-lv50") != "cp1500-lv50" or args.get("mega_rules"):
                raise ValueError("相手の自動抽選はスーパーリーグ標準のみです。他のルールでは相手を指定してください")
            return self._practice_draw(jid, args["opponent_mode"], pool, catalog, species, cpms, engine, work)
        preset_id = args.get("meta_preset_id") or "legacy"
        if strategic and args.get("_resolved_scenarios"):
            # Immutable saved scenarios are independent of the live preset and its draft.
            meta, weights = [], {}
        else:
            meta_file, preset = presets.snapshot(work, preset_id, catalog,
                                                  args.get("meta_sha256"))
            with meta_file.open(encoding="utf-8-sig", newline="") as stream:
                meta_raw = [dict(zip(engine.HEADER[:4], row))
                            for row in csv.reader(stream) if row]
            if len(meta_raw) > MAX_META:
                raise ValueError(f"メタは最大{MAX_META}技構成です。プリセットを絞ってください")
            meta = self._unique(self._normalize(meta_raw, catalog, species, cpms, engine, "メタ"))
            weights = core.weight_rows(meta, args.get("group_weights"))
            # Excluded groups need neither simulation nor search evaluation.
            meta = [row for row in meta if weights[row["id"]] > 0]
        if strategic and build_from_meta:
            from pvpoke_party_field import sample
            pinned = {p["roster_clause_id"] for p in pool}
            pool.extend(sample([p for p in meta if p["roster_clause_id"] not in pinned],
                               weights, MAX_POOL-len(pool)))
            if len({p["roster_clause_id"] for p in pool})<6:
                raise ValueError("補完候補が6種に足りません")
        elif build_from_meta:
            used = {row["roster_clause_id"] for row in pool}
            if len(used) < 6:
                for row in meta:
                    clause_id = row["roster_clause_id"]
                    if (clause_id in used or row["species"].startswith("minior") or
                            (mega_policy["max_megas_in_three"] == 0 and is_mega_form(row["species"]))):
                        continue
                    used.add(clause_id)
                    pool.append(row)
                    if len(pool) == 24:
                        break
            if len(pool) < 6:
                raise ValueError("選択中のメタに利用可能な候補が6種ありません。別のメタを選ぶか、候補を追加してください")
        base_roster = [p["id"] for p in pool] if seek_swaps else []
        replacement_pool = []
        swap_source = "none"
        if seek_swaps:
            raw_candidates = args.get("candidate_pool") or []
            if not isinstance(raw_candidates, list):
                raise ValueError("入れ替え候補の形式が不正です")
            if raw_candidates:
                if len(raw_candidates) > MAX_POOL - len(base_roster):
                    raise ValueError("入れ替え候補は自分の6体と合わせて最大48体です")
                replacement_pool = self._unique(self._normalize(
                    raw_candidates, catalog, species, cpms, engine, "入れ替え候補"))
                swap_source = "registered"
            else:
                # Explore only a bounded number of meta hypotheses, not every species.
                used = {p["roster_clause_id"] for p in pool}
                for p in meta:
                    if p["roster_clause_id"] in used:
                        continue
                    used.add(p["roster_clause_id"])
                    replacement_pool.append(p)
                    if len(replacement_pool) == (24 if auto_complete else 12):
                        break
                swap_source = "meta_provisional"
            pool = self._unique(pool + replacement_pool)
        enemy_raw = args.get("opponents") or []
        if args["mode"] == "select" and len(enemy_raw) != 6:
            raise ValueError("選出計算には相手6体が必要です")
        if enemy_raw and len(enemy_raw) != 6:
            raise ValueError("相手を指定する場合は6体にしてください")
        enemy = self._normalize(enemy_raw, catalog, species, cpms, engine, "相手6体") if enemy_raw else []
        if enemy and len({r["roster_clause_id"] for r in enemy}) != 6:
            raise ValueError("相手の6体に同種重複があります")
        if enemy and sum(1 for r in enemy if is_mega_form(r["species"])) > mega_policy["max_megas_in_six"]:
            raise ValueError(f"相手6体登録のメガ候補上限（最大{mega_policy['max_megas_in_six']}体）を超えています")
        self._record(jid, "running", {"progress": 2, "message": "対面を準備しています"})
        version = calculation_version(engine.DATA)
        if version is None:
            raise ValueError("エンジンの計算版を検証できません。キャッシュを使わず中止しました")
        if strategic:
            from pvpoke_party_field import run
            fixed_slots = list(dict.fromkeys(indices)) if args["mode"]=="build" else []
            fixed_cards = self._normalize(locked_raw,catalog,species,cpms,engine,"固定枠") if locked_raw else []
            return run(self,args,jid,pool=pool,locked=[p["id"] for p in fixed_cards],
                       indices=fixed_slots,meta=meta,weights=weights,enemy=enemy,version=version,
                       engine=engine,catalog=catalog,species=species,cpms=cpms,work=work,
                       inventory=owned_build)
        recommendation_ids = {p["id"] for p in replacement_pool} - set(base_roster)
        matrix, stats = self._matrix(
            jid, pool, self._unique(meta + enemy), version, engine, work,
            enemy_ids={p["id"] for p in enemy},
            recommendation_only_ids=recommendation_ids)
        ids = base_roster if seek_swaps else [p["id"] for p in pool]
        opponents = [p["id"] for p in meta]
        clause = {p["id"]: p["roster_clause_id"] for p in pool}
        own_mega_ids = {p["id"] for p in pool if is_mega_form(p["species"])}
        if args["mode"] == "build":
            from pvpoke_mega import is_mega_form
            locked = [p["id"] for p in self._normalize(
                locked_raw, catalog, species, cpms, engine, "固定枠")] if locked_raw else []
            # Search cannot put the same species in two slots.
            groups = {}
            for p in pool:
                groups.setdefault(p["roster_clause_id"], []).append(p["id"])
            # Check species and Mega legality constraints in the search output as well.
            result = self._build_legal(
                ids, opponents, matrix, weights, locked, clause, args,
                mega_ids=own_mega_ids, mega_policy=mega_policy)
            if complete_partial:
                result["filled_slots"] = [i for i in range(6) if i not in indices]
            if build_from_meta and len(locked) < 6:
                result["source"] = "meta_provisional"
            if owned_build is not None:
                result.update(source=OWNED,inventory=owned_build)
            elif build_source == IDEAL:
                result["reference_only"] = True
            ids = result["roster"]
        else:
            result = {"roster": ids}
        whole = core.team_summary(ids, opponents, matrix, weights)
        swaps = None
        if seek_swaps:
            locked_slots = args.get("locked_slots") or []
            if (not isinstance(locked_slots, list) or
                    any(type(i) is not int or i < 0 or i >= len(ids)
                        for i in locked_slots)):
                raise ValueError("固定枠の指定が不正です")
            swaps = core.recommend_single_swaps(
                ids, list(recommendation_ids), opponents, matrix, weights,
                {p["id"]: p["roster_clause_id"] for p in pool},
                locked_slots=locked_slots, mega_ids=own_mega_ids,
                max_megas=effective_six_mega_cap)
            swaps["source"] = swap_source
            swaps["candidate_count"] = len(recommendation_ids)
        optimization = None
        if auto_complete:
            self._record(jid, "running", {"progress": 96,
                "message": "最終パーティと弱点表を組み立てています", "cache": stats})
            choice_ids = list(dict.fromkeys([*ids, *recommendation_ids]))
            optimization = core.iterative_party_optimization(
                ids, choice_ids, opponents, matrix, weights, clause,
                locked_slots=locked_slots, max_steps=10, beam_width=8,
                max_finalists=3, mega_ids=own_mega_ids,
                max_megas=effective_six_mega_cap)
            optimization["source"] = swap_source
            optimization["candidate_count"] = len(recommendation_ids)
            if optimization["finalists"]:
                selected = self._completion_targets(enemy, meta, ids, matrix, weights)
                display_ids = [p["id"] for p in selected]
                # Obtain all nine directional cells only for the displayed targets
                # and the original/finalist rosters; reuse already-computed ratings.
                compare_ids = set(ids)
                for proposed in optimization["finalists"]:
                    compare_ids.update(proposed["roster"])
                matrix, extra = self._matrix(
                    jid, [p for p in pool if p["id"] in compare_ids],
                    selected[:20], version, engine, work,
                    enemy_ids={p["id"] for p in enemy}, full_conditions=True, known=matrix)
                stats = {k: stats[k] + extra[k] for k in stats}
                optimization["shields"] = [list(s) for s in core.ALL_SHIELDS]
                optimization["baseline_roster"] = list(ids)
                optimization["heatmap_targets"] = display_ids
                optimization["enemy_targets"] = [p["id"] for p in enemy]
                optimization["baseline_by_shield"] = {
                    f"{a}-{b}": core.party_matchup_heatmap(ids, display_ids, matrix, (a, b))
                    for a, b in core.ALL_SHIELDS}
                optimization["baseline_heatmap"] = optimization["baseline_by_shield"]["2-2"]
                for proposed in optimization["finalists"]:
                    proposed["by_shield"] = {
                        f"{a}-{b}": core.party_matchup_heatmap(proposed["roster"], display_ids, matrix, (a, b))
                        for a, b in core.ALL_SHIELDS}
                    proposed["heatmap"] = proposed["by_shield"]["2-2"]
        refinement = None
        if refine:
            from pvpoke_party_strategy import StrategyAnalysis
            finalists = (result["finalists"] if args["mode"] == "build" else
                         optimization["finalists"] if optimization and optimization["finalists"]
                         else [{"roster": ids}])
            refinement = StrategyAnalysis(self, jid, version, engine, work).refine(
                ids, finalists, {p["id"]: p for p in self._unique(pool + meta + enemy)},
                meta, matrix, weights)
            if args["mode"] == "build":
                result["finalists"] = refinement["finalists"]
                ids = result["roster"] = refinement["finalists"][0]["roster"]
                whole = core.team_summary(ids, opponents, matrix, weights)
            elif optimization:
                optimization["finalists"] = refinement["finalists"]
        uncertainty = None
        if uncertainty_enabled:
            from pvpoke_party_uncertainty import analyze as analyze_uncertainty
            finalists = (result['finalists'] if args['mode'] == 'build' else
                         optimization['finalists'] if optimization and optimization['finalists']
                         else [{'roster': ids}])
            uncertainty = analyze_uncertainty(self, jid, version, engine, work, ids, finalists,
                {p['id']: p for p in self._unique(pool + meta + enemy)}, meta, matrix, weights,
                hypotheses, catalog, species, cpms)
            if args['mode'] == 'build':
                result['finalists'] = uncertainty['finalists']
                ids = result['roster'] = uncertainty['finalists'][0]['roster']
                whole = core.team_summary(ids, opponents, matrix, weights)
            elif optimization:
                optimization['finalists'] = uncertainty['finalists']
        if args["mode"] == "build":
            # Search uses unordered sets for ranking. Restore the screen's fixed
            # positions only after final ranking/refinement, for every returned roster.
            fixed = dict(zip(dict.fromkeys(indices), locked))
            for proposed in result["finalists"]:
                proposed["roster"] = self._restore_build_slots(proposed["roster"], fixed)
            ids = result["roster"] = self._restore_build_slots(ids, fixed)
            whole = core.team_summary(ids, opponents, matrix, weights)
        lineup_heatmap = None
        if completion_heatmap and (args["mode"] == "build" or not (optimization and optimization["finalists"])):
            sheet = result if args["mode"] == "build" else {"finalists": [{"roster": list(ids)}]}
            if args["mode"] != "build":
                lineup_heatmap = sheet
            selected = self._completion_targets(enemy, meta, ids, matrix, weights)
            display_ids = [p["id"] for p in selected]
            compare_ids = {p for row in sheet["finalists"] for p in row["roster"]}
            matrix, extra = self._matrix(
                jid, [p for p in pool if p["id"] in compare_ids],
                selected, version, engine, work,
                enemy_ids={p["id"] for p in enemy}, full_conditions=True, known=matrix)
            stats = {k: stats[k] + extra[k] for k in stats}
            sheet["shields"] = [list(s) for s in core.ALL_SHIELDS]
            sheet["heatmap_targets"] = display_ids
            sheet["enemy_targets"] = [p["id"] for p in enemy]
            for proposed in sheet["finalists"]:
                proposed["by_shield"] = {
                    f"{a}-{b}": core.party_matchup_heatmap(proposed["roster"], display_ids, matrix, (a, b))
                    for a, b in core.ALL_SHIELDS}
                proposed["heatmap"] = proposed["by_shield"]["2-2"]
        # Standard six conditions are diagnostic weights, not battle frequencies.
        condition_weights = {(2, 2): .50, (1, 1): .20, (0, 0): .10,
                             (0, 1): .20 / 3, (0, 2): .20 / 3, (1, 2): .20 / 3}
        scenarios = {str(a) + "-" + str(b): core.team_summary(
            ids, opponents, matrix, weights, (a, b)) for a, b in SHIELDS_META}
        if refinement:
            from pvpoke_party_strategy import classify_pair
            detail_cells = {(c['member'], c['opponent']): c for c in refinement['cells']}
            selected_targets = [p for p in meta if p['id'] in refinement['targets']]
        pairs = []
        for a, b in __import__("itertools").combinations(ids, 2):
            by_condition = [(shields, core.pair_summary(a, b, opponents, matrix, weights, shields))
                            for shields in SHIELDS_META]
            main = core.pair_summary(a, b, opponents, matrix, weights)
            for metric in ("balance", "coverage", "hole"):
                main[metric] = round(sum(condition_weights[s] * v[metric]
                                         for s, v in by_condition), 6)
            main["standard_balance"] = next(v["balance"] for s, v in by_condition
                                             if s == (2, 2))
            main["conditions"] = {str(s[0]) + "-" + str(s[1]): {
                "balance": v["balance"], "hole": v["hole"]}
                for s, v in by_condition}
            if refinement:
                roles = classify_pair(a, b, selected_targets, detail_cells, matrix)
                main.update(roles)
                main['detail_status'] = ('標本内を評価済み' if all(
                    r['status'] == 'calculated' for r in roles.values()) else '一部未評価')
            pairs.append(main)
        pairs.sort(key=lambda r: -r["balance"])
        enemy_mega_ids = {p["id"] for p in enemy if is_mega_form(p["species"])}
        max_megas_3 = mega_policy["max_megas_in_three"]
        triples = [{"members": list(group),
                    "summary": core.team_summary(group, opponents, matrix, weights)}
                   for group in core.legal_triples(
                       ids, clause=clause, mega_ids=own_mega_ids, max_megas=max_megas_3)]
        triples.sort(key=lambda r: (r["summary"]["unknown_weight"], r["summary"]["d0"],
                                    r["summary"]["severity0"]))
        threats = core.dangerous_pairs(
            [row["members"] for row in triples[:3]], opponents, matrix, weights,
            {p["id"]: p["roster_clause_id"] for p in meta})
        comparison_rows = [] if args["mode"] == "select" and "practice_slots" not in args else None
        chosen = (core.choose_three(
            ids, [p["id"] for p in enemy], matrix,
            clause=clause, mega_ids=own_mega_ids, max_megas=max_megas_3,
            enemy_clause={p["id"]: p["roster_clause_id"] for p in enemy},
            enemy_mega_ids=enemy_mega_ids, enemy_max_megas=max_megas_3, comparison_rows=comparison_rows)
                  if enemy else {"status": "相手6体が未指定"})
        if chosen.get("status") != "計算済み" or not chosen.get("recommendations"):
            comparison_rows = None
        private = {}
        if self._active_run_owner and version and (comparison_rows or "practice_slots" in args):
            from pvpoke_party_pattern_favorites import selection_snapshot
            raw = selection_snapshot(args, pool, enemy, mega_policy, engine, version)
            private["_pattern"] = dict(raw, evaluation_version=core.EVALUATION_VERSION)
        if "practice_slots" in args:
            from pvpoke_party_selection_practice import review_after_choice, pattern_source
            practice = review_after_choice(
                [ids[i] for i in args["practice_slots"]], ids, [p["id"] for p in enemy], matrix,
                own_clause=clause, opponent_clause={p["id"]: p["roster_clause_id"] for p in enemy},
                mega_ids=own_mega_ids | enemy_mega_ids, max_megas=max_megas_3,
                suggested=[row["selection"] for row in chosen.get("recommendations", [])],
            )
            practice["pattern_source"] = pattern_source(engine.DATA, version)
            return {**private, "kind": "selection_practice", "review": practice,
                    "labels": {p["id"]: p["species"] for p in pool + enemy}}
        labels = {p["id"]: {"species": p["species"],
                  "moves": [p["fast"], p["charged1"], p["charged2"]],
                  "ivs": [p["atk"], p["def"], p["hp"]],
                  "cp": p["cp"], "level": p["level"],
                  **({"mega_level": p["mega_level"]} if p.get("mega_level") is not None else {}),
                  **({"charged3": p["charged3"]} if p.get("charged3") else {})}
                  for p in self._unique(pool + meta + enemy)}
        not_calculated = list(refinement["unknown"]) if refinement else [
            "通常技限定の圧力", "受け後の仕事", "観測ベースのシールド温存",
            "交代後の状態引継ぎ", "実戦3対3の勝率"]
        if uncertainty:
            not_calculated = [x for x in not_calculated if x != "相手IVの感度分析"]
            not_calculated.append("技・IV感度の未評価条件（標本外を含む）")
        report = {"roster": ids, "meta": {"id": preset_id, "sha256": preset["sha256"],
                "hypotheses": len(meta), "assumption": "仮説等分は使用率ではありません"},
                "labels": labels, "team": whole, "scenarios": scenarios,
                "matchup_brief": {
                    "source": "configured" if enemy else "preset",
                    "rows": core.party_matchup_brief(
                        ids, [p["id"] for p in enemy] or opponents, matrix, weights),
                },
                "condition_weights": {"2-2": .50, "1-1": .20, "0-0": .10,
                    "0-1": .20 / 3, "0-2": .20 / 3, "1-2": .20 / 3},
                "pairs": pairs,
                "triples": triples, "danger_pairs": threats, "selection": chosen, "search": result if args["mode"] == "build" else None,
                "recommendations": swaps, "optimization": optimization, "refinement": refinement,
                **({"lineup_heatmap": lineup_heatmap} if lineup_heatmap else {}),
                "uncertainty": uncertainty, "mega_policy": mega_policy,
                "calculation_version": version, "evaluation_version": core.EVALUATION_VERSION,
                "cache": stats, "not_calculated": not_calculated}

        if comparison_rows:
            report.update(private)
            from pvpoke_party_selection_practice import recommendation_preview, pattern_source
            report["opponent_preview"] = recommendation_preview(comparison_rows, ids, matrix)
            report["opponent_preview"]["pattern_source"] = pattern_source(engine.DATA, version)
        if "quality" in args and args["mode"] in ("build", "analyze"):
            from pvpoke_party_quality import compare
            self._record(jid, "running", {"progress": 98, "message": "静的比較が完了。3対3を比較中",
                                         "static_result": report})
            def quality_progress(partial):
                self._record(jid, "running", {"progress": 99, "message": "3対3の結果を順次更新中",
                    "static_result": {"roster": report["roster"], "labels": report["labels"],
                                      "search": report["search"], "quality": partial}})

            try:
                report["quality"] = compare(self, args, report, pool=pool, enemy=enemy, meta=meta,
                    matrix=matrix, weights=weights, hypotheses=hypotheses, catalog=catalog,
                    species=species, cpms=cpms, engine=engine, work=work,
                    on_progress=quality_progress if jid else None)
            except Exception as exc:
                if self._cancel:
                    raise ValueError("cancelled") from exc
                logging.warning("Optional party comparison unavailable: %s", type(exc).__name__)
                report["quality"] = {"status": "unavailable"}
        # The regular report remains usable when the additional GL panel is
        # unavailable. Run on its original six, never on the search pool.
        if (args.get("workspace_analysis") is True and args["mode"] == "analyze"
                and not seek_swaps and args.get("quality", {}).get("intent") == "current"
                and not args.get("comparison_members") and not args.get("scenario_refs")):
            from pvpoke_party_field import run as field_run
            self._record(jid, "running", {"progress": 99, "message": "相手6体ごとに選出と盾の使い方を比較中",
                "static_result": report})
            try:
                by_id = {p["id"]: p for p in pool}
                report["workspace"] = field_run(self, args, jid,
                    pool=[by_id[k] for k in ids], locked=[], indices=[],
                    meta=meta, weights=weights, enemy=enemy, version=version,
                    engine=engine, catalog=catalog, species=species, cpms=cpms,
                    work=work, inventory=None)
            except Exception as exc:
                if self._cancel:
                    raise ValueError("cancelled") from exc
                logging.warning("Party selection panel unavailable: %s", type(exc).__name__)
                report["workspace_unavailable"] = True
        return report

    def _strategy(self, jid, args, catalog, species, cpms, engine, work):
        from pvpoke_mega import is_mega_form
        from pvpoke_party_strategy import StrategyAnalysis, normalize_config
        mega_policy = self._mega_policy_from_args(args)
        own_raw, enemy_raw = args.get("members"), args.get("opponents")
        if not isinstance(own_raw, list) or len(own_raw) != 6:
            raise ValueError("詳細分析には自分の6体が必要です")
        if not isinstance(enemy_raw, list) or len(enemy_raw) not in (1, 6):
            raise ValueError("詳細分析には相手1体または6体が必要です")
        own = self._normalize(own_raw, catalog, species, cpms, engine, "自分6体")
        enemy = self._normalize(enemy_raw, catalog, species, cpms, engine, "相手")
        for roster in (own, enemy):
            if len({p["roster_clause_id"] for p in roster}) != len(roster):
                raise ValueError("大会の同種重複制限により同じ種族枠を複数選べません")
            if sum(1 for p in roster if is_mega_form(p["species"])) > mega_policy["max_megas_in_six"]:
                raise ValueError(f"6体登録のメガ候補上限（最大{mega_policy['max_megas_in_six']}体）を超えています")
        if any(p["species"].startswith("minior") for p in own + enemy):
            raise ValueError("メテノの固定方針による詳細分析は未対応です")
        config = normalize_config(args.get("strategy", {}), own, enemy)
        version = calculation_version(engine.DATA)
        if version is None:
            raise ValueError("詳細計算のエンジン版を確認できません")
        return StrategyAnalysis(self, jid, version, engine, work).compute(own, enemy, config)

    @staticmethod
    def _completion_targets(enemy, meta, ids, matrix, weights):
        # Rank only by the six conditions computed for every meta opponent;
        # a missing cell isn't a loss or a draw.
        def risk_key(target):
            ratings = [max((rating for p in ids
                            if (rating := matrix.get((p, target["id"], shield))) is not None),
                           default=None)
                       for shield in SHIELDS_META]
            best = min((x for x in ratings if x is not None), default=501)
            return (-int(best <= 500), -weights.get(target["id"], 0),
                    best, target["species"])

        selected = []
        used = set()
        for target in [*enemy, *sorted(meta, key=risk_key)]:
            key = target["roster_clause_id"]
            if key not in used:
                used.add(key)
                selected.append(target)
                if len(selected) == 20:
                    break
        return selected

    @staticmethod
    def _partial_completion_slots(rows, locks):
        """Retain every populated input slot; never turn an unresolved name into a hole."""
        if len(rows) != 6 or not all(isinstance(row, dict) for row in rows):
            raise ValueError("入力枠からの補完は空欄を含む6枠で指定してください")
        filled = []
        for i, row in enumerate(rows):
            if str(row.get("species") or "").strip():
                filled.append(i)
            elif str(row.get("raw_name") or "").strip():
                raise ValueError(f"{i + 1}枠目のポケモン名を候補から選択してください")
            elif i in locks:
                raise ValueError(f"{i + 1}枠目は空欄のため固定できません")
        return filled

    @staticmethod
    def _effective_six_mega_cap(policy):
        if policy is None:
            return None
        cap = policy["max_megas_in_six"]
        pick = policy["max_megas_in_three"]
        return min(cap, 3 + pick) if pick is not None else cap

    @staticmethod
    def _restore_build_slots(roster, fixed):
        remaining = iter(x for x in roster if x not in fixed.values())
        return [fixed[i] if i in fixed else next(remaining) for i in range(len(roster))]

    @staticmethod
    def _build_legal(ids, opponents, matrix, weights, locked, clause, args,
                     *, mega_ids=None, mega_policy=None):
        if len({clause[x] for x in locked}) != len(locked):
            raise ValueError("固定枠に同種が含まれています")
        megas = set(mega_ids or ())
        effective_six_mega_cap = PartyBuilder._effective_six_mega_cap(mega_policy)
        if effective_six_mega_cap is not None and sum(1 for x in locked if x in megas) > effective_six_mega_cap:
            raise ValueError("固定枠のメガ候補数が大会・カップの許可上限を超えています")
        # Only choose one variant of each species for each final six.
        # Wrap rank with explicit legality rather than silently accepting duplicates.
        locked_clauses = {clause[x] for x in locked}
        candidates = [
            value for value in ids
            if value in locked or clause[value] not in locked_clauses
        ]
        width = min(32, max(1, int(args.get("beam_width", 16))))

        def _mega_legal(partial, candidate):
            if effective_six_mega_cap is None or candidate not in megas:
                return True
            return sum(1 for x in partial if x in megas) < effective_six_mega_cap

        built = core.beam_search(
            candidates, opponents, matrix, weights,
            locks=locked, width=width, expansion=24,
            clause=clause, is_legal=_mega_legal, max_finalists=3,
        )
        return {"roster": built["roster"], "finalists": built["finalists"],
                "locked": locked, "beam_width": width,
                "candidate_count": len(candidates), "scope": "候補内の暫定結果。全探索ではありません"}

    def _practice_draw(self, jid, mode, pool, catalog, species, cpms, engine, work):
        from pvpoke_party_selection_practice import choose_practice_opponent, recover_practice_opponent
        from pvpoke_team_battle import (
            BattleRequestError, EVAL_SHIELDS, generate_cpu_roster, prepare_roster, public_cards,
        )
        version = calculation_version(engine.DATA)
        if version is None:
            raise ValueError("エンジンの計算版を検証できません")
        game_data = dict(catalog=catalog, species=species, cpms=cpms, engine=engine)
        rng = secrets.SystemRandom()
        public = public_cards(pool)

        def simulate(candidates, opponents, shields):
            own = [{**row, "id": row["combatant_id"]} for row in candidates]
            foes = [{**row, "id": row["combatant_id"]} for row in opponents]
            matrix, _ = self._matrix(jid, own, foes, version, engine, work, enemy_ids=set(),
                                     full_conditions=True, shields_list=shields)
            return matrix

        # Retain only this job's exact public-team comparison. A fallback
        # fills unseen columns, never re-dispatches already measured pairs.
        comparison = {}

        def compare(candidates, opponents, shields):
            missing = [b for b in opponents if any(
                (a["combatant_id"], b["combatant_id"], sh) not in comparison
                for a in candidates for sh in shields)]
            if missing:
                comparison.update(simulate(candidates, missing, shields))
            return comparison

        band = None

        def pick(diverse, by_id, qualified):
            nonlocal band
            scored = diverse if mode == "random" else qualified
            candidates = [[by_id[cid] for cid in item[2]] for item in scored]
            own = prepare_roster(public, **game_data) if mode != "random" else []
            chosen, band = choose_practice_opponent(mode, candidates, own, compare, rng, EVAL_SHIELDS)
            ids = {row["combatant_id"] for row in chosen}
            return next(item for item in scored if set(item[2]) == ids)

        def recover(candidates, verify):
            nonlocal band
            own = prepare_roster(public, **game_data)
            chosen = recover_practice_opponent(mode, own, candidates, compare, EVAL_SHIELDS, verify, rng)
            if chosen is not None:
                band = mode
            return chosen

        try:
            roster, _, _ = generate_cpu_roster("random", public, [], rng=rng,
                simulate_matrix=simulate, game_data=game_data, practice_pick=pick,
                practice_recover=recover if mode in ("even", "easy") else None)
        except BattleRequestError as exc:
            raise ValueError(str(exc)) from exc
        return {"kind": "practice_opponent", "opponents": public_cards(roster), "band": band}

    def _matrix(self, jid, pool, opponents, version, engine, work, *, enemy_ids,
                recommendation_only_ids=frozenset(), full_conditions=False, known=None,
                shields_list=None, pinned_gamemaster=None, matrix_deadline=None,
                matrix_progress=None):
        # Cache namespaced by exact prepared inputs, engine/data version and direction.
        # Standard Matrix results are never confused with detailed policy outcomes.
        matrix, stats = dict(known or {}), {"hits": 0, "computed": 0}
        active_shields = tuple(shields_list) if shields_list is not None else core.ALL_SHIELDS
        total = len(pool) * len(opponents) * len(active_shields)
        done = 0
        matrix_started = time.monotonic()
        with self._db() as db:
            client = None
            try:
                for shield in active_shields:
                    for start in range(0, len(pool), 6):
                        own_chunk = pool[start:start + 6]
                        for col in range(0, len(opponents), 10):
                            if matrix_deadline is not None:
                                with self._lock:
                                    if jid and self._cancel:
                                        raise ValueError("cancelled")
                                if time.monotonic() >= matrix_deadline:
                                    raise ValueError("観戦の相性計算が時間上限に達しました")
                            opp_chunk = opponents[col:col + 10]
                            keys = {(p["id"], q["id"]): core.digest(
                                ["party-cell-v1", version, p["id"], q["id"], shield])
                                for p in own_chunk for q in opp_chunk}
                            missing = []
                            for p in own_chunk:
                                for q in opp_chunk:
                                    pair = (p["id"], q["id"])
                                    # All nine conditions for the 6v6; only six for meta.
                                    if not full_conditions and ((p["id"] in recommendation_only_ids and shield != core.STANDARD) or (shield not in SHIELDS_META and q["id"] not in enemy_ids)):
                                        continue
                                    if pair + (shield,) in matrix:
                                        continue
                                    row = db.execute("SELECT rating FROM cells WHERE key=?",
                                                     (keys[pair],)).fetchone()
                                    if row is None:
                                        missing.append(pair)
                                    else:
                                        matrix[pair + (shield,)] = row[0]
                                        stats["hits"] += 1
                            if missing:
                                missing_set = set(missing)
                                if matrix_deadline is not None and time.monotonic() >= matrix_deadline:
                                    raise ValueError("観戦の相性計算が時間上限に達しました")
                                if client is None:
                                    options = {} if pinned_gamemaster is None else {
                                        "gamemaster_sha256": pinned_gamemaster[1],
                                        "timeout_seconds": 10}
                                    client = DirectMatrixClient(
                                        gamemaster=(engine.DATA / "gamemaster.json" if pinned_gamemaster is None
                                                    else pinned_gamemaster[0]), log_dir=work, **options)
                                values = client.simulate(own_chunk, opp_chunk, shield)
                                for a, p in enumerate(own_chunk):
                                    for b, q in enumerate(opp_chunk):
                                        pair = (p["id"], q["id"])
                                        if not full_conditions and ((p["id"] in recommendation_only_ids and shield != core.STANDARD) or (shield not in SHIELDS_META and q["id"] not in enemy_ids)):
                                            continue
                                        if pair not in missing_set:
                                            continue  # Valid cached cell wins; do not count as new.
                                        rating = values[a + 1][b + 1]
                                        matrix[pair + (shield,)] = rating
                                        # Minior's per-opponent policy max is not a fixed strategy.
                                        if not p["species"].startswith("minior"):
                                            db.execute("INSERT OR REPLACE INTO cells VALUES(?,?,?)",
                                                       (keys[pair], rating, int(time.time())))
                                        stats["computed"] += 1
                                db.commit()
                            done += len(own_chunk) * len(opp_chunk)
                            with self._lock:
                                if jid and self._cancel:
                                    raise ValueError("cancelled")
                                job_started = getattr(self, "_active_started", None) or matrix_started
                            now = time.monotonic()
                            job_elapsed = round(max(0.0, now - job_started), 1)
                            phase_elapsed = max(0.0, now - matrix_started)
                            eta_seconds = (
                                max(1, int(round(phase_elapsed * (total - done) / done)))
                                if total > 0 and 0 < done < total and phase_elapsed >= 0.5
                                else (0 if total > 0 and done >= total else None)
                            )
                            progress = min(95, 2 + int(91 * done / total)) if total else 95
                            if matrix_progress is not None:
                                lower, upper = matrix_progress
                                progress = lower + int((upper - lower) * done / total) if total else upper
                            self._record(jid, "running", {
                                "progress": progress,
                                "elapsed_seconds": job_elapsed,
                                "eta_seconds": eta_seconds,
                                "done_cells": done,
                                "total_cells": total,
                                "message": "比較用の全シールド条件を計算しています" if full_conditions else "対面を計算しています",
                                "cache": stats,
                            })
                # Bound storage size; never delete parties or saved analyses.
                db.execute("""DELETE FROM cells WHERE key IN
                           (SELECT key FROM cells ORDER BY created DESC LIMIT -1 OFFSET 120000)""")
                db.commit()
            finally:
                if client is not None:
                    client.close()
        return matrix, stats

    @staticmethod
    def _default_member_row(sid, catalog, *, template=None, shared_moves=None, override_moves=None, return_source=False):
        entry = catalog.get(sid)
        if entry is None:
            raise ValueError("未登録ポケモン " + str(sid))
        fast_pool = list(entry.get("fastMoves") or ())
        charged_pool = list(entry.get("chargedMoves") or ())
        extra_pool = list(entry.get("extraChargedMoves") or ())
        from pvpoke_mega import is_mega_form

        def _valid_moveset(src):
            if not isinstance(src, dict):
                return None
            f = src.get("fast")
            c1 = src.get("charged1")
            c2 = src.get("charged2")
            if (all(isinstance(move, str) for move in (f, c1, c2))
                    and f in fast_pool and valid_charged_pair(c1, c2, charged_pool)):
                return f, c1, c2
            return None

        dm = entry.get("default_moves")
        defaults = list(entry.get("defaultMoves") or ())
        catalog_moves = _valid_moveset(dm)
        if catalog_moves:
            fast, c1, c2 = catalog_moves
            move_source = "catalog_default"
        elif (len(defaults) >= 3 and all(isinstance(m, str) for m in defaults[:3])
              and defaults[0] in fast_pool and valid_charged_pair(defaults[1], defaults[2], charged_pool)):
            fast, c1, c2 = defaults[0], defaults[1], defaults[2]
            move_source = "catalog_default"
        else:
            fast = defaults[0] if len(defaults) > 0 and defaults[0] in fast_pool else (fast_pool[0] if fast_pool else "")
            c1 = defaults[1] if len(defaults) > 1 and defaults[1] in charged_pool else (charged_pool[0] if charged_pool else "")
            c2 = defaults[2] if len(defaults) > 2 and defaults[2] in charged_pool and defaults[2] != c1 else ""
            if not c2:
                c2 = next((m for m in charged_pool if m != c1), "")
            move_source = "fallback"

        tpl_moves = _valid_moveset(template)
        if tpl_moves is not None:
            fast, c1, c2 = tpl_moves
            move_source = "template"

        shared_triple = _valid_moveset(shared_moves)
        if shared_triple is not None:
            fast, c1, c2 = shared_triple
            move_source = "shared_moveset"

        override_triple = _valid_moveset(override_moves)
        if override_triple is not None:
            fast, c1, c2 = override_triple
            move_source = "override"

        row = {"species": sid, "fast": fast, "charged1": c1, "charged2": c2}
        if isinstance(template, dict):
            for k in ("atk", "def", "hp"):
                if type(template.get(k)) is int and 0 <= template[k] <= 15:
                    row[k] = template[k]
        for meta_src in (template, shared_moves, override_moves):
            if not isinstance(meta_src, dict):
                continue
            if is_mega_form(sid):
                ml = meta_src.get("mega_level")
                if type(ml) is int and 1 <= ml <= 4:
                    row["mega_level"] = ml
                c3 = meta_src.get("charged3")
                if isinstance(c3, str) and c3 in extra_pool and c3 not in (c1, c2):
                    row["charged3"] = c3
                elif c3 == "" and meta_src is override_moves:
                    row.pop("charged3", None)
        if is_mega_form(sid) and "mega_level" not in row:
            tags = entry.get("tags") or ()
            row["mega_level"] = 4 if "supermega" in tags else 3
        return (row, move_source) if return_source else row

    @staticmethod
    def _labels_for(items):
        return {
            p["id"]: {
                "species": p["species"],
                "moves": [p["fast"], p["charged1"], p["charged2"]],
                "ivs": [p["atk"], p["def"], p["hp"]],
                "cp": p["cp"],
                "level": p["level"],
                **({"mega_level": p["mega_level"]} if p.get("mega_level") is not None else {}),
                **({"charged3": p["charged3"]} if p.get("charged3") is not None else {}),
            }
            for p in items
        }

    def _load_meta_and_weights(self, args, catalog, species, cpms, engine, work):
        preset_id = args.get("meta_preset_id") or "legacy"
        meta_file, preset = presets.snapshot(work, preset_id, catalog, args.get("meta_sha256"))
        with meta_file.open(encoding="utf-8-sig", newline="") as stream:
            meta_raw = [dict(zip(engine.HEADER[:4], row)) for row in csv.reader(stream) if row]
        if len(meta_raw) > MAX_META:
            raise ValueError(f"メタは最大{MAX_META}技構成です。プリセットを絞ってください")
        meta = self._unique(self._normalize(meta_raw, catalog, species, cpms, engine, "メタ"))
        weights = core.weight_rows(meta, args.get("group_weights"))
        meta = [row for row in meta if weights[row["id"]] > 0]
        return meta, weights, preset

    def compare_swap(self, args, *, catalog, species, cpms, engine, work):
        mega_policy = self._mega_policy_from_args(args, engine_cp_cap=getattr(engine, "CP_CAP", 1500))
        own_raw = args.get("members")
        if not isinstance(own_raw, list) or len(own_raw) != 6:
            raise ValueError("比較するパーティは6体必要です")
        slot = args.get("slot")
        all_slots = slot == "all"
        if not all_slots and (type(slot) is not int or not 0 <= slot < 6):
            raise ValueError("交換枠は0〜5の整数または全枠を指定してください")
        blocked_slots = {}
        if all_slots:
            locked = args.get("locked_slots", [])
            fine = args.get("quality_locks", [{} for _ in range(6)])
            if (not isinstance(locked, list) or any(type(i) is not int or not 0 <= i < 6 for i in locked)
                    or not isinstance(fine, list) or len(fine) != 6
                    or any(not isinstance(x, dict) or set(x) - {"species", "individual", "moves"}
                           or any(type(v) is not bool for v in x.values()) for x in fine)):
                raise ValueError("固定条件の指定が不正です")
            for i, rules in enumerate(fine):
                # Match existing manual apply's conservative fixed-slot boundary.
                if i in locked or any(rules.values()):
                    blocked_slots[i] = "locked"
        rep_raw = args.get("replacement")
        if not isinstance(rep_raw, dict):
            raise ValueError("交換先のポケモンを指定してください")

        members = self._normalize(own_raw, catalog, species, cpms, engine, "自分の6体")
        if len({p["id"] for p in members}) != 6:
            raise ValueError("同じポケモン・技・個体値の重複があります")
        if len({p["roster_clause_id"] for p in members}) != 6:
            raise ValueError("同種のポケモンは6体へ重複登録できません")

        replacement_list = self._normalize([rep_raw], catalog, species, cpms, engine, "交換先")
        replacement = replacement_list[0]
        from pvpoke_mega import is_mega_form
        mega_counts = {}
        for i in (range(6) if all_slots else [slot]):
            after_members = list(members)
            after_members[i] = replacement
            if len({p["roster_clause_id"] for p in after_members}) != 6:
                if not all_slots:
                    raise ValueError("交換後の6体に同種重複があります")
                blocked_slots.setdefault(i, "duplicate")
            mega_counts[i] = sum(1 for p in after_members if is_mega_form(p["species"]))
            if mega_counts[i] > mega_policy["max_megas_in_six"]:
                if not all_slots:
                    raise ValueError(f"交換後の6体登録がメガ上限（最大{mega_policy['max_megas_in_six']}体）を超えています")
                blocked_slots.setdefault(i, "mega_limit")
            if all_slots and members[i]["id"] == replacement["id"]:
                blocked_slots.setdefault(i, "identical")

        enemy_raw = args.get("opponents") or []
        if enemy_raw and len(enemy_raw) != 6:
            raise ValueError("相手を指定する場合は6体にしてください")
        enemy = self._normalize(enemy_raw, catalog, species, cpms, engine, "相手6体") if enemy_raw else []
        meta, weights, preset = self._load_meta_and_weights(args, catalog, species, cpms, engine, work)
        version = calculation_version(engine.DATA)
        if version is None:
            raise ValueError("エンジンの計算版を検証できません。キャッシュを使わず中止しました")

        pool = self._unique(members + [replacement])
        matrix, stats = self._matrix(
            None, pool, self._unique(meta + enemy), version, engine, work,
            enemy_ids={p["id"] for p in enemy}, full_conditions=True)

        before_ids = [p["id"] for p in members]
        selected = []
        group_ids = set()
        for target in enemy:
            key = target["roster_clause_id"]
            if key not in group_ids:
                selected.append(target)
                group_ids.add(key)

        def risk_key(target):
            ratings = [max((v for p in before_ids
                            if (v := matrix.get((p, target["id"], shield))) is not None), default=500)
                       for shield in core.ALL_SHIELDS]
            best = min((x for x in ratings if x is not None), default=500)
            return (-int(best <= 500), -weights.get(target["id"], 0), best, target["species"])

        for target in sorted(meta, key=risk_key):
            key = target["roster_clause_id"]
            if key not in group_ids:
                selected.append(target)
                group_ids.add(key)
            if len(selected) >= 20:
                break
        display_targets = [p["id"] for p in selected[:20]]

        opponents = [p["id"] for p in meta]
        common = {
            "kind": "swap_comparison",
            "replacement": {
                "species": replacement["species"],
                "fast": replacement["fast"],
                "charged1": replacement["charged1"],
                "charged2": replacement["charged2"],
                "atk": replacement["atk"],
                "def": replacement["def"],
                "hp": replacement["hp"],
                "level_override": replacement["level"],
                **({"mega_level": replacement["mega_level"]} if replacement.get("mega_level") is not None else {}),
                **({"charged3": replacement["charged3"]} if replacement.get("charged3") is not None else {}),
            },
            "labels": self._labels_for(self._unique(pool + meta + enemy)),
            "mega_policy": {
                **mega_policy,
            },
            "meta": {"id": preset["id"], "name": preset["name"], "sha256": preset["sha256"]},
            "cache": stats,
            "comparison_scope": {
                "ranking_meta_rows": len(meta),
                "specified_opponent_rows": len(enemy),
                "distinct_target_rows": len(self._unique(meta + enemy)),
                "display_rows": len(display_targets),
                "display_cap": 20,
                "display_omitted_rows": len(self._unique(meta + enemy)) - len(display_targets),
            },
        }
        def comparison_at(i):
            return core.compare_single_swap(
                before_ids, i, replacement["id"], opponents, matrix, weights,
                display_targets=display_targets)
        if not all_slots:
            return {**common, "comparison": comparison_at(slot),
                    "mega_policy": {**mega_policy, "after_megas_in_six": mega_counts[slot]}}

        rows = []
        for i in range(6):
            row = {"slot": i, "old": before_ids[i]}
            if i in blocked_slots:
                rows.append({**row, "status": "excluded", "reason": blocked_slots[i]})
                continue
            comp = comparison_at(i)
            summary = comp["summary"]
            complete = summary["before"]["complete"] and summary["after"]["complete"]
            before, after = (core._summary_rank(summary[k]) for k in ("before", "after"))
            direction = ("unknown" if not complete else
                         "improved" if after < before else "worse" if after > before else "equal")
            rows.append({**row, "status": direction, "comparison": comp,
                         "after_megas_in_six": mega_counts[i]})
        known = [r for r in rows if r["status"] in ("improved", "equal", "worse")]
        known.sort(key=lambda r: (core._summary_rank(r["comparison"]["summary"]["after"]), r["slot"]))
        prev = None
        for position, row in enumerate(known, 1):
            current = core._summary_rank(row["comparison"]["summary"]["after"])
            rank = position if current != prev else rank
            row["rank"] = rank
            prev = current
        return {**common, "kind": "swap_rank", "rows": known + [r for r in rows if r["status"] in ("excluded", "unknown")],
                "ranking_shield": "2-2", "ranking_basis": "same_meta_static_not_probability"}

    def mega_importance(self, args, *, catalog, species, cpms, engine, work):
        mega_policy = self._mega_policy_from_args(args, engine_cp_cap=getattr(engine, "CP_CAP", 1500))
        own_raw = args.get("members")
        if not isinstance(own_raw, list) or len(own_raw) != 6:
            raise ValueError("比較するパーティは6体必要です")
        target_slot = args.get("slot")
        if target_slot is not None and (type(target_slot) is not int or not 0 <= target_slot < 6):
            raise ValueError("対象枠は0〜5の整数で指定してください")

        members = self._normalize(own_raw, catalog, species, cpms, engine, "自分の6体")
        if len({p["id"] for p in members}) != 6:
            raise ValueError("同じポケモン・技・個体値の重複があります")

        species_movesets = args.get("species_movesets")
        if species_movesets is not None and not isinstance(species_movesets, dict):
            raise ValueError("species_movesets must be an object")
        species_movesets = species_movesets or {}

        form_overrides = args.get("form_overrides")
        if form_overrides is not None and not isinstance(form_overrides, dict):
            raise ValueError("form_overrides must be an object")
        form_overrides = form_overrides or {}

        from pvpoke_mega import base_species_id, is_mega_form, is_shadow_form, mega_forms_for_base
        all_species_ids = set(catalog.keys())
        variants_by_slot = {}
        move_sources_by_slot = {}
        variant_nodes = []

        slots = [target_slot] if target_slot is not None else list(range(len(members)))
        for slot in slots:
            member = members[slot]
            sid = member["species"]
            raw_template = own_raw[slot] if isinstance(own_raw[slot], dict) else {}
            slot_overrides = form_overrides.get(str(slot))
            if not isinstance(slot_overrides, dict):
                slot_overrides = {}
            if is_mega_form(sid):
                base_sid = base_species_id(sid)
                mega_sids = [sid]
                active_kind = "mega"
            elif is_shadow_form(sid):
                base_sid = sid.removesuffix("_shadow")
                mega_sids = mega_forms_for_base(base_sid, all_species_ids, catalog)
                active_kind = "shadow"
            else:
                base_sid = sid
                mega_sids = mega_forms_for_base(base_sid, all_species_ids, catalog)
                active_kind = "normal"

            if not mega_sids:
                continue

            mega_sid = mega_sids[0]
            shadow_sid = f"{base_sid}_shadow" if f"{base_sid}_shadow" in catalog else None
            normal_sid = base_sid if base_sid in catalog else None

            slot_map = {"active_kind": active_kind}
            slot_sources = {}
            for kind, vsid in (("normal", normal_sid), ("shadow", shadow_sid), ("mega", mega_sid)):
                if not vsid:
                    continue
                override_src = slot_overrides.get(kind)
                if isinstance(override_src, dict):
                    row, src = self._default_member_row(
                        vsid, catalog,
                        template=raw_template,
                        shared_moves=species_movesets.get(vsid),
                        override_moves=override_src,
                        return_source=True,
                    )
                    p_obj = self._normalize([row], catalog, species, cpms, engine, f"{slot + 1}枠目の{kind}形態")[0]
                elif vsid == sid:
                    p_obj = member
                    src = "party_slot"
                else:
                    row, src = self._default_member_row(
                        vsid, catalog,
                        template=raw_template,
                        shared_moves=species_movesets.get(vsid),
                        return_source=True,
                    )
                    p_obj = self._normalize([row], catalog, species, cpms, engine, f"{slot + 1}枠目の{kind}形態")[0]
                slot_map[kind] = p_obj["id"]
                slot_sources[kind] = src
                variant_nodes.append(p_obj)
            variants_by_slot[slot] = slot_map
            move_sources_by_slot[slot] = slot_sources

        meta, weights, preset = self._load_meta_and_weights(args, catalog, species, cpms, engine, work)
        opponents = [p["id"] for p in meta]
        if not variants_by_slot:
            return {
                "kind": "mega_importance",
                "mega_importance": {
                    "items": [],
                    "rule_allowed": mega_policy["max_megas_in_three"] > 0,
                    "shields": [list(core.STANDARD)],
                    "scope": "現在の6体にメガシンカ対象ポケモンが含まれていません。",
                },
                "labels": self._labels_for(self._unique(members + meta)),
                "mega_policy": mega_policy,
                "meta": {"id": preset["id"], "name": preset["name"], "sha256": preset["sha256"]},
                "cache": {"hits": 0, "computed": 0},
            }

        version = calculation_version(engine.DATA)
        if version is None:
            raise ValueError("エンジンの計算版を検証できません。キャッシュを使わず中止しました")

        pool = self._unique(members + variant_nodes)
        matrix, stats = self._matrix(
            None, pool, meta, version, engine, work,
            enemy_ids=set(), full_conditions=False)

        importance = core.evaluate_mega_importance(
            [p["id"] for p in members], variants_by_slot, opponents, matrix, weights,
            mega_policy=mega_policy)
        labels_map = self._labels_for(self._unique(pool + meta))
        for item in importance.get("items") or ():
            slot_sources = move_sources_by_slot.get(item.get("slot"), {})
            item["move_sources"] = dict(slot_sources)
            for kind, form_entry in (item.get("forms") or {}).items():
                if isinstance(form_entry, dict) and kind in slot_sources:
                    form_entry["move_source"] = slot_sources[kind]
            mega_lbl = labels_map.get(item.get("mega_id")) or {}
            mega_sid = mega_lbl.get("species")
            mega_cat = catalog.get(mega_sid) if mega_sid else None
            extra_moves = list((mega_cat or {}).get("extraChargedMoves") or ())
            if extra_moves and not mega_lbl.get("charged3"):
                notes = item.setdefault("diagnostic_notes", [])
                notes.insert(
                    0,
                    "追加ゲージ技（3つ目）が未設定のため、メガレベルによる技ダメージ補正が反映されていません。"
                    "下の「技を確認・変更」で追加ゲージ技を設定して再分析すると評価が変わる場合があります。",
                )

        return {
            "kind": "mega_importance",
            "mega_importance": importance,
            "labels": labels_map,
            "mega_policy": mega_policy,
            "meta": {"id": preset["id"], "name": preset["name"], "sha256": preset["sha256"]},
            "cache": stats,
        }


def owned_candidates_for_party(ownership_store, catalog: dict, *, limit: int = 128) -> dict:
    """Export confirmed-owned inventory records into validated Party Builder candidate rows."""
    from pvpoke_mega import is_mega_form

    snap = ownership_store.list_snapshot(state="confirmed_owned", limit=limit, include_scopes=False)
    items = []
    skipped = 0
    for record in snap.get("items") or ():
        sid = str(record.get("species_id") or "").strip().lower()
        entry = catalog.get(sid) if isinstance(catalog, dict) else None
        if not entry:
            skipped += 1
            continue
        fast_pool = list(entry.get("fastMoves") or ())
        charged_pool = list(entry.get("chargedMoves") or ())
        if not fast_pool or not charged_pool:
            skipped += 1
            continue
        default_moves = entry.get("default_moves") if isinstance(entry.get("default_moves"), dict) else {}
        obs_moves = record.get("current_moves") if isinstance(record.get("current_moves"), dict) else {}
        obs_fast = str(obs_moves.get("fast") or "").strip().upper()
        fast = obs_fast if obs_fast in fast_pool else (
            default_moves.get("fast") if default_moves.get("fast") in fast_pool else fast_pool[0]
        )
        obs_charged = [str(m or "").strip().upper() for m in (obs_moves.get("charged") or ()) if str(m or "").strip()]
        c1 = obs_charged[0] if len(obs_charged) >= 1 and obs_charged[0] in charged_pool else None
        c2 = obs_charged[1] if len(obs_charged) >= 2 and obs_charged[1] in charged_pool and obs_charged[1] != c1 else None
        if not c1:
            def_c1 = default_moves.get("charged1")
            c1 = def_c1 if def_c1 in charged_pool and def_c1 != c2 else next((m for m in charged_pool if m != c2), None)
        if not c2:
            def_c2 = default_moves.get("charged2")
            c2 = def_c2 if def_c2 in charged_pool and def_c2 != c1 else next((m for m in charged_pool if m != c1), None)
        if len(set(charged_pool)) == 1:
            if obs_fast not in fast_pool or obs_charged != [c1]:
                skipped += 1
                continue
            c2 = ""
        if not valid_charged_pair(c1, c2, charged_pool):
            skipped += 1
            continue

        ivs = record.get("ivs") if isinstance(record.get("ivs"), dict) else {}
        try:
            raw_atk = ivs["attack"] if "attack" in ivs else ivs["atk"]
            raw_def = ivs["defense"] if "defense" in ivs else ivs["def"]
            atk = int(raw_atk)
            defense = int(raw_def)
            hp = int(ivs["hp"])
        except (KeyError, TypeError, ValueError):
            skipped += 1
            continue
        if not all(0 <= v <= 15 for v in (atk, defense, hp)):
            skipped += 1
            continue

        row = {
            "species": sid,
            "fast": fast,
            "charged1": c1,
            "charged2": c2,
            "atk": atk,
            "def": defense,
            "hp": hp,
            "instance_id": record.get("instance_id"),
            "current_cp": record.get("current_cp"),
            "instance_revision": record.get("revision"),
        }
        cur_lv = record.get("current_level")
        if isinstance(cur_lv, (int, float)) and 1 <= cur_lv <= 50:
            row["level_override"] = cur_lv
        tags = set(entry.get("tags") or ())
        mega_capable = is_mega_form(sid) or ("mega" in tags)
        raw_ml = record.get("mega_level")
        if mega_capable and type(raw_ml) is int and 1 <= raw_ml <= 4:
            row["mega_level"] = raw_ml
        extra_pool = list(entry.get("extraChargedMoves") or ())
        raw_c3 = record.get("charged3") or (obs_charged[2] if len(obs_charged) >= 3 else None)
        if mega_capable and isinstance(raw_c3, str):
            c3 = raw_c3.strip().upper()
            if c3 and c3 in extra_pool and c3 not in (c1, c2):
                row["charged3"] = c3
        items.append(row)

    return {
        "ledger_revision": snap.get("ledger_revision", 0),
        "items": items,
        "has_more": bool(snap.get("has_more", False)),
        "skipped_count": skipped,
    }
