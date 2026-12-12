"""Durable, authenticated-app-only sequential IV batch controller.

The browser may disappear; the server owns the queue. Every completed result
and next index commit in one SQLite transaction. An interrupted in-flight
calculation is re-evaluated with the existing exact-input verification.
No PvPoke ChatGPT connector or external notification service is involved.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid
import zlib

from pvpoke_input_limits import MAX_APP_REQUEST_BYTES
from pvpoke_iv_workflow import _canonical, SHA256
from pvpoke_app_selection import validate_policy
from pvpoke_mega import resolve_battle_rules

MAX_JOBS = 128
MAX_RESULT_BYTES = 20 * 1024 * 1024
MAX_DB_BYTES = 300 * 1024 * 1024
LEASE_SECONDS = 75
REF_RE = re.compile(r"^[0-9a-f]{32}$")
REQUEST_RE = re.compile(r"^[A-Za-z0-9_-]{16,80}$")


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


class DurableSelectionBatch:
    def __init__(self, runner, path: Path, *, retry_delay: float = 3.0):
        self.runner = runner
        self.path = Path(path)
        self.retry_delay = retry_delay
        self._lock = threading.RLock()
        self._workers = {}
        self._owner = uuid.uuid4().hex
        with self._db():
            pass

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=8)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA busy_timeout=8000")
            db.execute("""CREATE TABLE IF NOT EXISTS batches(
            id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
            request_hash TEXT NOT NULL, payload TEXT NOT NULL,
            state TEXT NOT NULL, idx INTEGER NOT NULL DEFAULT 0,
            attempt INTEGER NOT NULL DEFAULT 0, revision TEXT,
            error TEXT, error_detail TEXT, cancel_requested INTEGER NOT NULL DEFAULT 0,
            lease_owner TEXT, lease_until REAL NOT NULL DEFAULT 0,
            created INTEGER NOT NULL, updated INTEGER NOT NULL,
            started INTEGER NOT NULL DEFAULT 0, plan_version INTEGER NOT NULL DEFAULT 0,
            undo_jobs TEXT)""")
            cols = {r["name"] for r in db.execute("PRAGMA table_info(batches)")}
            if "error_detail" not in cols:
                db.execute("ALTER TABLE batches ADD COLUMN error_detail TEXT")
            db.execute("""CREATE TABLE IF NOT EXISTS batch_results(
                batch_id TEXT NOT NULL, idx INTEGER NOT NULL, content BLOB NOT NULL,
                PRIMARY KEY(batch_id,idx),
                FOREIGN KEY(batch_id) REFERENCES batches(id))""")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _validate(payload):
        if not isinstance(payload, dict):
            raise ValueError("計算の入力形式が不正です")
        jobs = payload.get("jobs")
        if not isinstance(jobs, list) or not 1 <= len(jobs) <= MAX_JOBS:
            raise ValueError(f"計算対象は1〜{MAX_JOBS}構成で指定してください")
        request_id = payload.get("request_id")
        if not isinstance(request_id, str) or not REQUEST_RE.fullmatch(request_id):
            raise ValueError("計算の再試行IDが不正です")
        mode = payload.get("batch_mode", "simple")
        if mode not in ("simple", "detailed"):
            raise ValueError("計算モードが不正です")
        if payload.get("report_format", "app") != "app":
            raise ValueError("Web厳選はapp形式のみ使用できます")
        if type(payload.get("force_recalculate", False)) is not bool:
            raise ValueError("再計算設定が不正です")
        focus = payload.get("focus", [])
        if not isinstance(focus, list) or len(focus) > 15 or any(
            not isinstance(x, str) or not 1 <= len(x.strip()) <= 100 for x in focus
        ):
            raise ValueError("重要な相手の設定が不正です")
        validate_policy(payload.get("policy"))
        if "rules" in payload:
            resolve_battle_rules(payload["rules"])
        meta = payload.get("meta_sha256")
        if not isinstance(meta, str) or not SHA256.fullmatch(meta):
            raise ValueError("計算中のメタ固定に必要なSHA256がありません")
        preset = payload.get("meta_preset_id")
        if preset is not None and (not isinstance(preset, str) or len(preset) > 100):
            raise ValueError("メタプリセット指定が不正です")
        # Never persist client-supplied results, progress or authentication fields.
        allowed = ("jobs", "batch_mode", "report_format", "focus", "policy",
                   "force_recalculate", "meta_sha256", "meta_preset_id", "rules", "auto_moves",
                   "compare_moves", "move_strategy", "move_threshold",
                   "move_threshold_setting", "reader_automation_digest")
        data = {key: payload[key] for key in allowed if key in payload}
        data["jobs"] = []
        for position, job in enumerate(jobs):
            if not isinstance(job, dict):
                raise ValueError("計算対象が不正です")
            candidate, ivs, _ = _canonical(job.get("candidate"), job.get("ivs"), job.get("batch_mode", mode))
            if "rules" in job:
                resolve_battle_rules(job["rules"])
            allowed_job = ("name", "rules", "reader_mega", "source_records", "source_sections", "pokemon_status",
                           "moveset_group", "moveset_plan", "batch_mode", "saved_selection",
                           "candidate_count", "warnings")
            clean = {key: job[key] for key in allowed_job if key in job}
            data["jobs"].append(dict(clean, candidate=candidate, ivs=ivs, position=position))
            if not isinstance(job.get("name", ""), str) or len(job.get("name", "")) > 120:
                raise ValueError("ポケモン名が不正です")
        encoded = _json(data).encode("utf-8")
        if len(encoded) > MAX_APP_REQUEST_BYTES - 1024:
            raise ValueError("一度に計算するデータが大きすぎます")
        digest = hashlib.sha256(encoded).hexdigest()
        return request_id, encoded.decode("utf-8"), digest

    def start(self, payload):
        request_id, content, digest = self._validate(payload)
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT id,request_hash FROM batches WHERE request_id=?",
                                  (request_id,)).fetchone()
            if existing:
                if existing["request_hash"] != digest:
                    raise ValueError("同じ再試行IDで異なる計算条件は開始できません")
                bid = existing["id"]
            else:
                if self.path.stat().st_size > MAX_DB_BYTES:
                    raise ValueError("保存容量の上限に達したため新規計算を開始できません")
                busy = db.execute("SELECT id FROM batches WHERE state IN ('running','paused') LIMIT 1").fetchone()
                if busy:
                    raise ValueError("前の計算が残っています。進捗を確認するか再開・中止してください")
                bid = uuid.uuid4().hex
                now = int(time.time())
                db.execute("""INSERT INTO batches(id,request_id,request_hash,payload,state,idx,
                    created,updated) VALUES(?,?,?,?,'running',0,?,?)""",
                           (bid, request_id, digest, content, now, now))
        self._spawn(bid)
        return self.status(bid)

    def recover(self):
        with self._db() as db:
            ids = [row["id"] for row in db.execute(
                "SELECT id FROM batches WHERE state='running'")]
        for bid in ids:
            self._spawn(bid)

    def _spawn(self, bid):
        with self._lock:
            old = self._workers.get(bid)
            if old is not None and old.is_alive():
                return
            task = threading.Thread(target=self._worker, args=(bid,), daemon=True,
                                    name="iv-selection-batch")
            self._workers[bid] = task
            task.start()

    @staticmethod
    def _valid_id(batch_id):
        if not isinstance(batch_id, str) or not REF_RE.fullmatch(batch_id):
            raise ValueError("計算IDが不正です")
        return batch_id

    def status(self, batch_id, *, include_results=False, include_plan=False, result_index=None):
        bid = self._valid_id(batch_id)
        if type(include_results) is not bool or type(include_plan) is not bool:
            raise ValueError("結果取得の指定が不正です")
        if result_index is not None and (type(result_index) is not int or not 0 <= result_index < MAX_JOBS):
            raise ValueError("結果位置が不正です")
        with self._db() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
            if not row:
                raise ValueError("保存された計算が見つかりません")
            plan = json.loads(row["payload"])
            provisional_modes = ("hypothesis_1_pl52", "hypothesis_2_pl53")
            plan_provisional = (
                (plan.get("rules") or {}).get("super_max_mode") in provisional_modes
                or any(
                    str(job.get("candidate", {}).get("species", "")).lower().startswith(("mimikyu", "minior"))
                    or (job.get("rules") or {}).get("super_max_mode") in provisional_modes
                    for job in plan.get("jobs", ())
                )
            )
            result = {"batch_id": bid, "state": row["state"], "index": row["idx"],
                      "total": len(plan["jobs"]), "error": row["error"],
                      "error_detail": row["error_detail"],
                      "cancel_requested": bool(row["cancel_requested"]),
                      "updated_at": row["updated"], "plan_version": row["plan_version"],
                      "elapsed_seconds": max(0, (time.time() if row["state"] == "running" else row["updated"])
                                             - row["created"]),
                      "started": bool(row["started"]), "can_undo": bool(row["undo_jobs"]),
                      "discard_safe": not plan.get("queue_edited", False) and not plan_provisional}
            if result_index is not None:
                item = db.execute("SELECT content FROM batch_results WHERE batch_id=? AND idx=?",
                                  (bid, result_index)).fetchone()
                result["result"] = json.loads(zlib.decompress(item["content"])) if item else None
            if include_plan:
                result["plan"] = plan
                result["request_id"] = row["request_id"]
            if include_results:
                results = list(db.execute(
                    "SELECT idx,content FROM batch_results WHERE batch_id=? ORDER BY idx", (bid,)))
                if len(results) != row["idx"] or any(i != item["idx"] for i, item in enumerate(results)):
                    raise ValueError("保存された結果の順序を検証できません")
                result["results"] = [json.loads(zlib.decompress(x["content"])) for x in results]
            return result

    def latest(self):
        with self._db() as db:
            row = db.execute("SELECT id,state,updated FROM batches ORDER BY (state IN ('running','paused')) DESC, created DESC, rowid DESC LIMIT 1").fetchone()
        return {"batch_id": row["id"] if row else None,
                "state": row["state"] if row else None,
                "updated_at": row["updated"] if row else None}

    def edit_queue(self, batch_id, species_ids=None, *, undo=False):
        bid = self._valid_id(batch_id)
        if not undo and (not isinstance(species_ids, list) or not species_ids or
                         len(species_ids) > MAX_JOBS or
                         any(not isinstance(sid, str) or len(sid) > 100 for sid in species_ids)):
            raise ValueError("除外する種族・形態を指定してください")
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
            if row is None or row["state"] == "cancelled" or row["cancel_requested"]:
                raise ValueError("この計算の順番は変更できません")
            plan = json.loads(row["payload"])
            cutoff = row["idx"] + row["started"]
            prefix, pending = plan["jobs"][:cutoff], plan["jobs"][cutoff:]
            state = row["state"]
            if undo:
                if not row["undo_jobs"]:
                    raise ValueError("元に戻せる除外がありません")
                restored = json.loads(row["undo_jobs"])
                pending = sorted([*pending, *restored], key=lambda job: job["position"])
                removed = None
                if state == "done":
                    other = db.execute("SELECT id FROM batches WHERE state IN ('running','paused')").fetchone()
                    if other:
                        raise ValueError("別の計算が終了してから元に戻してください")
                    state = "running"
            else:
                selected = set(species_ids)
                removed = [job for job in pending if job["candidate"]["species"] in selected]
                if not removed:
                    raise ValueError("選んだ種類はすでに計算を開始しました")
                pending = [job for job in pending if job["candidate"]["species"] not in selected]
                plan["queue_edited"] = True
            plan["jobs"] = prefix + pending
            db.execute("""UPDATE batches SET payload=?, undo_jobs=?, state=?, updated=?,
                          plan_version=plan_version+1 WHERE id=?""",
                       (_json(plan), _json(removed) if removed else None, state, int(time.time()), bid))
        if state == "running":
            self._spawn(bid)
        return self.status(bid, include_plan=True)

    @staticmethod
    def _origin_key(job):
        return _json([
            job["candidate"]["species"],
            job.get("ivs", ""),
            job.get("source_sections") or [],
            job.get("source_records") or [],
            job.get("pokemon_status"),
        ])

    @staticmethod
    def _moveset_key(cand):
        return (
            cand.get("fast", ""),
            cand.get("charged1", ""),
            cand.get("charged2", ""),
            cand.get("charged3") or "",
            cand.get("mega_level"),
            cand.get("level_override"),
        )

    def update_selection_modes(self, batch_id, species_modes):
        bid = self._valid_id(batch_id)
        if (not isinstance(species_modes, dict) or not species_modes or len(species_modes) > MAX_JOBS
                or any(not isinstance(k, str) or not 1 <= len(k) <= 100 or v not in ("simple", "detailed")
                       for k, v in species_modes.items())):
            raise ValueError("厳選モードの更新指定が不正です")
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
            if row is None or row["state"] == "cancelled" or row["cancel_requested"]:
                raise ValueError("この計算の設定は変更できません")
            plan = json.loads(row["payload"])
            cutoff = row["idx"] + row["started"]
            prefix = list(plan["jobs"][:cutoff])
            pending = list(plan["jobs"][cutoff:])
            used_groups = {
                str(j["moveset_group"])
                for j in plan["jobs"]
                if "moveset_group" in j and j["moveset_group"] is not None
            }
            next_group_num = max(
                (int(j["moveset_group"]) for j in plan["jobs"]
                 if isinstance(j.get("moveset_group"), int) and not isinstance(j.get("moveset_group"), bool)),
                default=-1,
            ) + 1
            next_pos = max((j.get("position", i) for i, j in enumerate(plan["jobs"])), default=-1) + 1

            def alloc_group():
                nonlocal next_group_num
                while str(next_group_num) in used_groups:
                    next_group_num += 1
                gid = next_group_num
                used_groups.add(str(gid))
                next_group_num += 1
                return gid

            changed = False
            for sid, target_mode in species_modes.items():
                all_jobs = [(i, j) for i, j in enumerate(prefix + pending) if j["candidate"]["species"] == sid]
                if not all_jobs:
                    continue
                by_origin = {}
                for pos_idx, j in all_jobs:
                    okey = self._origin_key(j)
                    gid = j["moveset_group"] if j.get("moveset_group") is not None else f"__pos_{pos_idx}"
                    by_origin.setdefault(okey, []).append((pos_idx, gid, j))

                for okey, items in by_origin.items():
                    groups = {}
                    group_order = []
                    for pos_idx, gid, j in items:
                        gkey = str(gid)
                        if gkey not in groups:
                            groups[gkey] = []
                            group_order.append(gkey)
                        groups[gkey].append((pos_idx, j))
                    latest_gkey = group_order[-1]
                    latest_items = groups[latest_gkey]
                    started_items = [(pos_idx, j) for pos_idx, j in latest_items if pos_idx < cutoff]
                    unstarted_items = [(pos_idx, j) for pos_idx, j in latest_items if pos_idx >= cutoff]

                    if not started_items:
                        earlier_same = False
                        for prev_gkey in reversed(group_order[:-1]):
                            prev_items = groups[prev_gkey]
                            if all(pos_idx < cutoff for pos_idx, _ in prev_items) and not any(
                                j.get("superseded") for _, j in prev_items
                            ):
                                prev_mode = prev_items[0][1].get("batch_mode", plan.get("batch_mode", "simple"))
                                if prev_mode == target_mode:
                                    earlier_same = True
                                break
                        if earlier_same:
                            drop_ids = {id(j) for _, j in unstarted_items}
                            pending = [j for j in pending if id(j) not in drop_ids]
                            changed = True
                        else:
                            for _, j in unstarted_items:
                                if j.get("batch_mode", plan.get("batch_mode", "simple")) != target_mode:
                                    j["batch_mode"] = target_mode
                                    changed = True
                        continue

                    started_mode = started_items[0][1].get("batch_mode", plan.get("batch_mode", "simple"))
                    if started_mode == target_mode:
                        for _, j in unstarted_items:
                            if j.get("batch_mode", plan.get("batch_mode", "simple")) != target_mode:
                                j["batch_mode"] = target_mode
                                changed = True
                        continue

                    for _, j in started_items:
                        if not j.get("superseded"):
                            j["superseded"] = True
                            changed = True
                    if unstarted_items:
                        drop_ids = {id(j) for _, j in unstarted_items}
                        pending = [j for j in pending if id(j) not in drop_ids]
                        changed = True

                    seen_moves = set()
                    new_gid = alloc_group() if "moveset_group" in latest_items[0][1] else None
                    for _, orig in latest_items:
                        mkey = self._moveset_key(orig["candidate"])
                        if mkey in seen_moves:
                            continue
                        seen_moves.add(mkey)
                        cloned = json.loads(_json(orig))
                        cloned.pop("superseded", None)
                        cloned["batch_mode"] = target_mode
                        cloned["position"] = next_pos
                        next_pos += 1
                        if new_gid is not None:
                            cloned["moveset_group"] = new_gid
                        pending.append(cloned)
                        changed = True

            if len(prefix) + len(pending) > MAX_JOBS:
                raise ValueError(f"計算対象は合計{MAX_JOBS}構成までです")

            state = row["state"]
            if changed:
                plan["jobs"] = prefix + pending
                plan["queue_edited"] = True
                if state == "done" and len(plan["jobs"]) > cutoff:
                    other = db.execute("SELECT id FROM batches WHERE state IN ('running','paused')").fetchone()
                    if other:
                        raise ValueError("別の計算が終了してから再計算を追加してください")
                    state = "running"
                db.execute(
                    """UPDATE batches SET payload=?, state=?, error=NULL, error_detail=NULL,
                       updated=?, plan_version=plan_version+1 WHERE id=?""",
                    (_json(plan), state, int(time.time()), bid),
                )
        if changed and state == "running":
            self._spawn(bid)
        return self.status(bid, include_plan=True)

    def cancel(self, batch_id):
        bid = self._valid_id(batch_id)
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state FROM batches WHERE id=?", (bid,)).fetchone()
            if row is None:
                raise ValueError("保存された計算が見つかりません")
            if row["state"] in ("done", "cancelled"):
                return self.status(bid)
            state = "cancelled" if row["state"] == "paused" else row["state"]
            db.execute("UPDATE batches SET cancel_requested=1,state=?,updated=? WHERE id=?",
                       (state, int(time.time()), bid))
        return self.status(bid)

    def resume(self, batch_id):
        bid = self._valid_id(batch_id)
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state FROM batches WHERE id=?", (bid,)).fetchone()
            if row is None or row["state"] != "paused":
                raise ValueError("再開できる一時停止中の計算ではありません")
            db.execute("""UPDATE batches SET state='running',error=NULL,error_detail=NULL,
                cancel_requested=0,lease_owner=NULL,lease_until=0,updated=? WHERE id=?""",
                       (int(time.time()), bid))
        self._spawn(bid)
        return self.status(bid)

    def _claim(self, bid):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state,lease_owner,lease_until FROM batches WHERE id=?",
                             (bid,)).fetchone()
            if row is None or row["state"] != "running":
                return False
            now = time.time()
            if row["lease_owner"] not in (None, self._owner) and row["lease_until"] > now:
                return row["lease_until"] - now
            db.execute("UPDATE batches SET lease_owner=?,lease_until=? WHERE id=?",
                       (self._owner, now + LEASE_SECONDS, bid))
        return True

    def _renew(self, bid):
        with self._db() as db:
            cursor = db.execute("""UPDATE batches SET lease_until=? WHERE id=?
                AND lease_owner=? AND state='running'""",
                (time.time() + LEASE_SECONDS, bid, self._owner))
            return cursor.rowcount == 1

    def _mark(self, bid, state, error=None, error_detail=None):
        with self._lock, self._db() as db:
            db.execute("""UPDATE batches SET state=?,error=?,error_detail=?,lease_owner=NULL,
                lease_until=0,updated=? WHERE id=? AND lease_owner=?""",
                (state, error, error_detail, int(time.time()), bid, self._owner))
            self._workers.pop(bid, None)

    @staticmethod
    def _sanitize_error_text(value):
        text = str(value or "")
        text = re.sub(r"https?://\S+", "[url]", text)
        text = re.sub(r"[A-Za-z]:\\[^\s'\"]+", "[path]", text)
        text = re.sub(r"/(?:[\w.\-]+/)+[\w.\-]*", "[path]", text)
        text = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b", "[host]", text)
        text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1[redacted]", text)
        text = " ".join(text.split())
        return text[:240]

    @classmethod
    def _format_error_detail(cls, bid, row, plan, exc, attempts):
        index = row["idx"]
        jobs = plan.get("jobs") or []
        job = jobs[index] if 0 <= index < len(jobs) else {}
        cand = job.get("candidate") or {}
        moves = " / ".join(x for x in (
            cand.get("fast"), cand.get("charged1"), cand.get("charged2"), cand.get("charged3")
        ) if x)
        mode = job.get("batch_mode", plan.get("batch_mode", "simple"))
        rules = job.get("rules", plan.get("rules"))
        cup = rules.get("cup_id") if isinstance(rules, dict) else None
        meta_sha = (plan.get("meta_sha256") or "")[:8]
        meta_id = plan.get("meta_preset_id") or "-"
        ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
        lines = [
            f"時刻: {ts}",
            f"batch_id: {bid}",
            f"進行位置: {index + 1} / {len(jobs)}（完了 {index}件・試行 {attempts}回）",
            f"対象: {job.get('name') or '-'} ({cand.get('species') or '-'})",
            f"技: {moves or '-'}",
            f"条件: mode={mode} / cup={cup or 'default'} / meta={meta_id} ({meta_sha})",
            f"エラー種別: {type(exc).__name__}",
            f"詳細: {cls._sanitize_error_text(exc)}",
        ]
        return "\n".join(lines)

    def _failed_attempt(self, bid):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT attempt FROM batches WHERE id=? AND lease_owner=?",
                             (bid, self._owner)).fetchone()
            if row is None:
                return 100
            attempts = row["attempt"] + 1
            db.execute("UPDATE batches SET attempt=?,updated=? WHERE id=?",
                       (attempts, int(time.time()), bid))
            return attempts

    def _store(self, bid, index, result):
        raw = _json(result).encode("utf-8")
        compressed = zlib.compress(raw, level=6)
        if len(raw) > MAX_RESULT_BYTES or len(compressed) > MAX_RESULT_BYTES:
            raise ValueError("計算結果が保存可能な上限を超えました")
        revision = result.get("calculation_version")
        if not isinstance(revision, str) or not SHA256.fullmatch(revision):
            raise ValueError("計算の版を検証できません")
        if self.path.stat().st_size + len(compressed) > MAX_DB_BYTES:
            raise ValueError("保存容量の上限に達しました。計算結果を保護して一時停止しました")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT idx,revision,state,lease_owner FROM batches
                WHERE id=?""", (bid,)).fetchone()
            if (row is None or row["idx"] != index or row["state"] != "running"
                    or row["lease_owner"] != self._owner):
                raise RuntimeError("計算の進行状態が変わりました")
            if row["revision"] is not None and row["revision"] != revision:
                raise ValueError("計算版が途中で変わりました。異なる結果を混ぜず一時停止しました")
            db.execute("INSERT INTO batch_results(batch_id,idx,content) VALUES(?,?,?)",
                       (bid, index, compressed))
            db.execute("""UPDATE batches SET idx=idx+1,started=0,attempt=0,revision=?,updated=?
                WHERE id=?""", (revision, int(time.time()), bid))

    def _one(self, bid, row, plan):
        index = row["idx"]
        job = plan["jobs"][index]
        mode = job.get("batch_mode", plan.get("batch_mode", "simple"))
        opts = {
            "candidate": job["candidate"], "ivs": job["ivs"], "batch_mode": mode,
            "focus_opponents": plan.get("focus", []), "report_format": "app",
            "selection_policy": plan.get("policy"),
            "meta_preset_id": plan.get("meta_preset_id"),
            "expected_meta_sha256": plan.get("meta_sha256"),
            "force_recalculate": plan.get("force_recalculate", False),
            "request_id": "batch" + bid + "-" + str(index) + "-" + str(row["attempt"]),
            "wait_seconds": 0,
            **({"rules": job.get("rules", plan.get("rules"))} if "rules" in job or "rules" in plan else {}),
        }
        response = self.runner.run(**opts)
        ref = response.get("run_ref")
        if not isinstance(ref, str) or not ref:
            raise ValueError("計算の識別情報を取得できません")
        cancel_sent = False
        while response.get("state") in ("running", "cancelling"):
            if not self._renew(bid):
                raise RuntimeError("計算処理の実行権を失いました")
            with self._db() as db:
                cancelled = db.execute("SELECT cancel_requested FROM batches WHERE id=?",
                                       (bid,)).fetchone()["cancel_requested"]
            if cancelled and not cancel_sent:
                self.runner.cancel(ref)
                cancel_sent = True
            response = self.runner.result(ref, wait_seconds=20)
            if response.get("state") == "cancelling":
                time.sleep(2)
        if response.get("state") == "cancelled":
            self._mark(bid, "cancelled")
            return False
        if response.get("state") != "done" or not response.get("complete"):
            extra = self._sanitize_error_text(response.get("error")) if response.get("error") else ""
            msg = f"計算エンジンが完了できませんでした (state={response.get('state')}, complete={response.get('complete')})"
            if extra:
                msg += f": {extra}"
            raise RuntimeError(msg)
        if response.get("meta_sha256") != plan["meta_sha256"]:
            raise ValueError("計算結果のメタが指定条件と一致しません。結果の混在を防いで停止しました")
        for key, source in (("display_name", "name"), ("source_sections", "source_sections"),
                            ("source_records", "source_records"), ("pokemon_status", "pokemon_status"),
                            ("moveset_group", "moveset_group"), ("moveset_plan", "moveset_plan"),
                            ("saved_selection", "saved_selection")):
            if source in job:
                response[key] = job[source]
        response["meta_verified_against_project"] = False
        response["meta_verification_source"] = "server snapshot; Project file unavailable in browser"
        self._store(bid, index, response)

    def _worker(self, bid):
        try:
            while True:
                lease = self._claim(bid)
                if lease is False:
                    return
                if lease is not True:
                    time.sleep(lease)
                    continue
                with self._lock, self._db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
                    if row["state"] != "running" or row["lease_owner"] != self._owner:
                        return
                    plan = json.loads(row["payload"])
                    if row["cancel_requested"] or row["idx"] >= len(plan["jobs"]):
                        state = "cancelled" if row["cancel_requested"] else "done"
                        db.execute("""UPDATE batches SET state=?,lease_owner=NULL,lease_until=0,updated=?
                                      WHERE id=?""", (state, int(time.time()), bid))
                        self._workers.pop(bid, None)
                        return
                    db.execute("UPDATE batches SET started=1 WHERE id=?", (bid,))
                try:
                    if self._one(bid, row, plan) is False:
                        return
                except Exception as exc:
                    # Invalid inputs and calculation-version conflicts cannot be repaired
                    # by repeating an expensive battle; preserve checkpoints and pause.
                    attempts = self._failed_attempt(bid)
                    if isinstance(exc, ValueError):
                        attempts = 3
                    if attempts >= 3:
                        detail = self._format_error_detail(bid, row, plan, exc, attempts)
                        self._mark(bid, "paused",
                                   "計算エンジンの処理に失敗しました。完了分は保存済みです。再開できます",
                                   detail)
                        return
                    if not self._renew(bid):
                        return
                    time.sleep(self.retry_delay * attempts)
        finally:
            with self._lock:
                if self._workers.get(bid) is threading.current_thread():
                    self._workers.pop(bid, None)
