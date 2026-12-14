#!/usr/bin/env python3
"""User-authorized PvPoke meta snapshot synchronization over the authenticated MCP.

ChatGPT Project source cannot be polled by Railway. The ChatGPT skill explicitly
supplies the current Project rows when a calculation is requested.
"""
from __future__ import annotations
import csv
from collections import Counter
import hashlib
import io
import math
import os
import uuid
from pathlib import Path

import pvpoke_meta_sync as meta
import pvpoke_24_workflow as workflow
import pvpoke_archive as archives

MAX_BYTES = 80_000
MAX_ROWS = 500
BUNDLED = Path(__file__).resolve().parent / "pvpoke_meta_opponents.csv"


def uploaded_path(work: Path) -> Path:
    return archives.archive_dir(work) / "project_meta_opponents.csv"


def active_path(work: Path) -> Path:
    user = uploaded_path(work)
    return user if user.is_file() else BUNDLED


def digest(csv_data: str) -> str:
    rows = _parse(csv_data)
    return hashlib.sha256(meta.serialize(rows).encode("utf-8")).hexdigest()


def _input_rows(csv_data: str, *, allow_custom_stats=False):
    if not isinstance(csv_data, str) or len(csv_data.encode("utf-8")) > MAX_BYTES:
        raise ValueError("メタ一覧が空、または80KBを超えています")
    found = False
    reader = csv.reader(io.StringIO(csv_data.lstrip('\ufeff')))
    for fields in reader:
        if not fields or (len(fields) == 1 and not fields[0].strip()):
            continue
        fields = tuple(f.strip() for f in fields)
        if len(fields) not in ((4, 8) if allow_custom_stats else (4,)) or any(not f for i, f in enumerate(fields) if i != 3):
            expected = "種IDと技の4列（ゲージ技が1つなら4列目は空欄）" + ("、またはレベル・攻撃・防御・HPを加えた8列" if allow_custom_stats else "")
            raise ValueError(f"メタ一覧{reader.line_num}行目は{expected}にしてください")
        if len(fields) == 8:
            try:
                level, *ivs = map(float, fields[4:])
                valid = (math.isfinite(level) and 1 <= level <= 51 and (level * 2).is_integer()
                         and all(math.isfinite(iv) and iv.is_integer() and 0 <= iv <= 15 for iv in ivs))
            except ValueError:
                valid = False
            if not valid:
                raise ValueError(f"メタ一覧{reader.line_num}行目のレベル・個体値が不正です（レベル1〜51の0.5刻み、個体値0〜15の整数）")
        found = True
        yield reader.line_num, fields
    if not found:
        raise ValueError("メタ一覧が空です")


def _parse(csv_data: str, *, trusted=False) -> list[tuple[str, str, str, str]]:
    if trusted:
        # Generated rows are already engine-validated; upload size/row limits
        # must not truncate automatic moveset expansion or flashcard decks.
        rows = [tuple(row) for row in csv.reader(io.StringIO(csv_data)) if row]
        if not rows or any(len(r) != 4 or not all(r[:3]) for r in rows):
            raise ValueError('保存済みメタの形式が不正です')
        return rows
    rows = []
    for _, row in _input_rows(csv_data):
        rows.append(row)
        if len(rows) > MAX_ROWS:
            raise ValueError("メタ一覧は最大500行までです")
    return rows


def normalize_input(content: str) -> dict:
    """Import PvPoke CSV as move sets; custom stats are explicitly reported, not used."""
    rows, source_lines, duplicates, custom_stats_lines, seen = [], [], [], [], set()
    input_count = duplicate_count = custom_stats_count = 0
    for line, fields in _input_rows(content, allow_custom_stats=True):
        input_count += 1
        if len(fields) == 8:
            custom_stats_count += 1
            if len(custom_stats_lines) < 30:
                custom_stats_lines.append(line)
        row = fields[:4]
        key = (workflow.engine.canonical_export_species(row[0]),
               *(move.upper() for move in row[1:]))
        if key in seen:
            duplicate_count += 1
            if len(duplicates) < 30:
                duplicates.append(line)
            continue
        seen.add(key)
        rows.append(row)
        source_lines.append(line)
        if len(rows) > MAX_ROWS:
            raise ValueError("重複を整理した後のメタ一覧は最大500技構成までです")
    return {'csv': meta.serialize(rows), 'source_lines': source_lines,
            'input_rows': input_count, 'duplicate_count': duplicate_count,
            'duplicate_lines': duplicates, 'duplicate_line_limit': 30,
            'custom_stats_count': custom_stats_count, 'custom_stats_lines': custom_stats_lines,
            'custom_stats_line_limit': 30}


def _validated_upload(work: Path, content: str, species: dict):
    proposal = normalize_input(content)
    rows, rendered = _validated_rows(work, proposal.pop('csv'), species,
                                     source_lines=proposal.pop('source_lines'))
    return rows, rendered, proposal


def get_status(work: Path) -> dict:
    target = active_path(work)
    rows = meta.read_rows(target)
    rendered = meta.serialize(rows)
    return {
        "source": "project_synced" if target != BUNDLED else "bundled",
        "rows": len(rows),
        "sha256": hashlib.sha256(rendered.encode("utf-8")).hexdigest(),
        "max_rows": MAX_ROWS,
    }


def _validated_rows(work: Path, content: str, species: dict, *, source_lines=None, trusted=False):
    """Validate all proposed rows with the actual battle engine, without replacing active meta."""
    rows = _parse(content, trusted=trusted)
    rendered = meta.serialize(rows)
    destination = uploaded_path(work)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_text(rendered, encoding="utf-8")
        _, errors = workflow.load_meta(temporary, species)
        if errors:
            raise ValueError("メタ一覧の検証失敗: " + "; ".join(
                f"{source_lines[e['line'] - 1] if source_lines else e['line']}行 {e['reason']}" for e in errors[:10]
            ))
    finally:
        temporary.unlink(missing_ok=True)
    return rows, rendered


def preview(work: Path, content: str, species: dict) -> dict:
    """Read-only proposal: show validated changes, preserve current snapshot."""
    rows, rendered, input_info = _validated_upload(work, content, species)
    existing = meta.read_rows(active_path(work))
    old = get_status(work)
    proposed = hashlib.sha256(rendered.encode("utf-8")).hexdigest()
    before, after = Counter(existing), Counter(rows)
    added = list((after - before).elements())
    removed = list((before - after).elements())
    return {
        "rows": len(rows),
        "sha256": proposed,
        "previous_sha256": old["sha256"],
        "changed": proposed != old["sha256"],
        "current_rows": old["rows"],
        "current_source": old["source"],
        "added_count": len(added),
        "removed_count": len(removed),
        "added": [",".join(row) for row in added[:30]],
        "removed": [",".join(row) for row in removed[:30]],
        "diff_limit": 30,
        **input_info,
    }


def sync(work: Path, content: str, species: dict, *,
         expected_previous_sha256: str | None = None,
         expected_sha256: str | None = None) -> dict:
    """Validate every move against current GM; atomically save valid inputs.

    This is called under the web server's execution lock, never while running.
    Failed or partial validation must not replace the active snapshot.
    """
    # Preview state is an optimistic lock: never overwrite a newer snapshot.
    old = get_status(work)
    if expected_previous_sha256 is not None and old["sha256"] != expected_previous_sha256:
        raise ValueError("メタは確認後に更新されました。再度プレビューしてください")
    rows, rendered, input_info = _validated_upload(work, content, species)
    checksum = hashlib.sha256(rendered.encode("utf-8")).hexdigest()
    if expected_sha256 is not None and checksum != expected_sha256:
        raise ValueError("ファイル内容がプレビューと異なります。再確認してください")
    if old["sha256"] == checksum:
        return {"changed": False, **old, **input_info}
    destination = uploaded_path(work)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_text(rendered, encoding="utf-8")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return {"changed": True, **get_status(work), **input_info}

