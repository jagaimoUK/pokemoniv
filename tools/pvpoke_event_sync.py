#!/usr/bin/env python3
"""Event-aware PvPoke data update proposals. Does not deploy or modify user data."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import urllib.request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pvpoke_batch_v2 import charged_move_pool, valid_charged_pair

SNAPSHOT = ROOT / "pvpoke_data_snapshot.py"
RECOMMENDATIONS = ROOT / "data/pvpoke_recommended_moves.json"
try:
    JST = ZoneInfo("Asia/Tokyo")
except ZoneInfoNotFoundError:
    JST = timezone(timedelta(hours=9), "JST")
ICS = (
    "https://github.com/othyn/go-calendar/releases/latest/download/gocal__community_day.ics",
    "https://github.com/othyn/go-calendar/releases/latest/download/gocal__event.ics",
    "https://github.com/othyn/go-calendar/releases/latest/download/gocal__go_battle_league.ics",
    "https://github.com/othyn/go-calendar/releases/latest/download/gocal__season.ics",
)
PVP_REPO = "pvpoke/pvpoke"
PVP_API = f"https://api.github.com/repos/{PVP_REPO}/commits/master"
PVP_COMMIT_API = f"https://api.github.com/repos/{PVP_REPO}/commits/{{commit}}"
PVP_RAW = f"https://raw.githubusercontent.com/{PVP_REPO}/{{commit}}/src/{{path}}"
UPSTREAM = {
    "gamemaster.json": "data/gamemaster.json",
    "Pokemon.js": "js/pokemon/Pokemon.js",
    "rankings": "data/rankings/all/overall/rankings-1500.json",
}
import math

RANKING_FILES = {
    "normal_gl": "data/rankings/all/overall/rankings-1500.json",
    "mega_gl": "data/rankings/mega/overall/rankings-1500.json",
}

def render_quota_candidate(commit, inputs, previous_json, *, minimum_rows=100):
    """Build one paired snapshot without writing any file or publishing any result."""
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Unpinned source version")
    if set(inputs) != set(RANKING_FILES):
        raise ValueError("Both exact league datasets are required")
    result = {"source_commit": commit, "sources": {}}
    for league, path in RANKING_FILES.items():
        raw = inputs[league]
        if type(raw) is not bytes or len(raw) > 12_000_000:
            raise ValueError("Invalid input size")
        rows = json.loads(raw)
        if not isinstance(rows, list) or not minimum_rows <= len(rows) <= 5000:
            raise ValueError("Invalid league size")
        scores = {}
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Invalid league row")
            species, score = row.get("speciesId"), row.get("score")
            if not isinstance(species, str) or not re.fullmatch(r"[a-z0-9_]{1,80}", species):
                raise ValueError("Invalid form identifier")
            if species in scores:
                raise ValueError("Duplicate form identifier")
            if type(score) not in (int, float) or not 0 <= score <= 100 or not math.isfinite(score):
                raise ValueError("Invalid ranking score")
            scores[species] = score
        result[league] = scores
        result["sources"][league] = {
            "source": f"https://raw.githubusercontent.com/pvpoke/pvpoke/{commit}/src/{path}",
            "source_sha256": hashlib.sha256(raw).hexdigest(),
        }
    old = json.loads(previous_json) if previous_json else {}
    if all(old.get(key) == result[key] for key in RANKING_FILES):
        return previous_json, False
    return json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n", True


QUOTA = ROOT / "data/pvpoke_gl_overall_79782032.json"

MOVE_ID = re.compile(r"^[A-Z0-9_]{1,64}$")
SPECIES_ID = re.compile(r"^[a-z0-9_]{1,100}$")
CPMS_RE = re.compile(r"\bvar\s+cpms\s*=\s*\[([^\]]+)\]", re.S)
COMMIT_RE = re.compile(r"(?m)^COMMIT = '([0-9a-f]{40})'$")
UPDATED_AT_RE = re.compile(r"(?m)^SOURCE_UPDATED_AT = '([^']*)'$")


def download(url: str, limit: int = 12_000_000) -> bytes:
    headers = {"User-Agent": "pokemoniv-event-update/1.0"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=25) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError("Upstream response exceeded limit")
    return body


def unfold_ics(raw: str) -> list[str]:
    if not raw.startswith("BEGIN:VCALENDAR"):
        raise ValueError("Not an iCalendar document")
    result = []
    for line in raw.replace("\r\n", "\n").split("\n"):
        if line.startswith((" ", "\t")) and result:
            result[-1] += line[1:]
        else:
            result.append(line)
    return result


def parse_start(line: str) -> datetime | None:
    if not line.startswith("DTSTART"):
        return None
    head, sep, value = line.partition(":")
    if not sep:
        raise ValueError("Invalid DTSTART")
    tz_match = re.search(r"TZID=([^;:]+)", head)
    if tz_match:
        tz_name = tz_match.group(1)
        try:
            zone = ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            zone = JST if tz_name == "Asia/Tokyo" else timezone.utc
    else:
        zone = JST
    if re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value, "%Y%m%d").replace(tzinfo=zone)
    value = value.strip()
    if not re.fullmatch(r"\d{8}T\d{6}Z?", value):
        raise ValueError("Unexpected DTSTART encoding")
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    return datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=zone)


def read_event_starts(raw: bytes) -> list[dict]:
    lines = unfold_ics(raw.decode("utf-8-sig"))
    events, block = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            block = {}
        elif line == "END:VEVENT":
            if block and block.get("start"):
                events.append(block)
            block = None
        elif block is not None:
            if line.startswith("DTSTART"):
                block["start"] = parse_start(line)
            elif line.startswith("SUMMARY:"):
                block["name"] = line[8:][:160]
    if not events:
        raise ValueError("Calendar did not contain dated events")
    return events


def relevant_events(events: list[dict], now: datetime) -> list[dict]:
    """Checks around each event START, never continuously through a long season."""
    now = now.astimezone(JST)
    found = []
    for event in events:
        start = event["start"].astimezone(JST)
        delta = now - start
        if -timedelta(days=1) <= delta <= timedelta(days=2):
            found.append({"name": event.get("name", ""), "start_jst": start.isoformat()})
    return found


def eligible(now: datetime, event_lists: list[list[dict]], *, force=False) -> tuple[bool, list[dict]]:
    now = now.astimezone(JST)
    matches = relevant_events([e for group in event_lists for e in group], now)
    return force or now.weekday() == 0 or bool(matches), matches[:30]


def is_unreleased_species(species: dict) -> bool:
    tags = species.get("tags") or []
    return species.get("released") is False or "unreleased" in tags


def is_duplicate_species(species: dict) -> bool:
    tags = species.get("tags") or []
    return "duplicate" in tags


def load_recommended_with_audit(data: bytes, gm: dict) -> tuple[dict[str, list[str]], dict]:
    """Validate GL recommendations against GameMaster and exclude unreleased/duplicate entries."""
    entries = json.loads(data)
    if not isinstance(entries, list) or not 100 <= len(entries) <= 5000:
        raise ValueError("Invalid GL rankings length")
    pokemon = {p["speciesId"]: p for p in gm["pokemon"]}
    result = {}
    excluded_unreleased = []
    excluded_duplicates = []
    excluded_illegal = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Invalid rankings row")
        sid, moves = entry.get("speciesId"), entry.get("moveset")
        if not isinstance(sid, str) or not SPECIES_ID.fullmatch(sid):
            continue
        if isinstance(moves, list) and len(moves) == 2:
            moves = [*moves, ""]
        if (not isinstance(moves, list) or len(moves) != 3
                or not all(isinstance(m, str) and MOVE_ID.fullmatch(m) for m in moves[:2])
                or (moves[2] != "" and not (isinstance(moves[2], str) and MOVE_ID.fullmatch(moves[2])))):
            excluded_illegal.append(sid)
            continue
        species = pokemon.get(sid)
        if not species:
            excluded_illegal.append(sid)
            continue
        if is_unreleased_species(species):
            excluded_unreleased.append(sid)
            continue
        if is_duplicate_species(species):
            excluded_duplicates.append(sid)
            continue
        if moves[0] not in species["fastMoves"]:
            excluded_illegal.append(sid)
            continue
        if not valid_charged_pair(moves[1], moves[2], charged_move_pool(species)):
            excluded_illegal.append(sid)
            continue
        result[sid] = moves
    if len(result) < 100:
        raise ValueError("Too few valid GL recommendations")
    audit = {
        "excluded_unreleased": sorted(set(excluded_unreleased)),
        "excluded_duplicates": sorted(set(excluded_duplicates)),
        "excluded_illegal_count": len(excluded_illegal),
    }
    return dict(sorted(result.items())), audit


def load_recommended(data: bytes, gm: dict) -> dict[str, list[str]]:
    recommended, _ = load_recommended_with_audit(data, gm)
    return recommended


def validate_gm(data: bytes, pokemon_js: bytes) -> dict:
    gm = json.loads(data)
    if not isinstance(gm, dict) or not isinstance(gm.get("pokemon"), list) or not isinstance(gm.get("moves"), list):
        raise ValueError("Invalid GameMaster schema")
    if len(gm["pokemon"]) < 800 or len(gm["moves"]) < 200:
        raise ValueError("Suspiciously small GameMaster")
    ids = [m["moveId"] for m in gm["moves"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate move IDs")
    known = set(ids)
    species_ids = set()
    for p in gm["pokemon"]:
        sid = p["speciesId"]
        if sid in species_ids:
            raise ValueError("Duplicate species ID")
        species_ids.add(sid)
        if not set(p["fastMoves"] + p["chargedMoves"]).issubset(known):
            raise ValueError("Move reference missing in " + sid)
        extra = p.get("extraChargedMoves") or []
        if not set(extra).issubset(known):
            raise ValueError("Extra move reference missing in " + sid)
    match = CPMS_RE.search(pokemon_js.decode("utf-8"))
    if not match or not 90 <= len(match.group(1).split(",")) <= 200:
        raise ValueError("Unexpected Pokemon.js CPM array")
    return gm


def diff_gamemaster(old_gm: dict | None, new_gm: dict) -> dict:
    """Summarize move/species differences and flag any unreleased or duplicate additions."""
    if not old_gm:
        return {"available": False}
    old_moves = {m["moveId"]: m for m in old_gm.get("moves", []) if m.get("moveId")}
    new_moves = {m["moveId"]: m for m in new_gm.get("moves", []) if m.get("moveId")}
    old_pokemon = {p["speciesId"]: p for p in old_gm.get("pokemon", []) if p.get("speciesId")}
    new_pokemon = {p["speciesId"]: p for p in new_gm.get("pokemon", []) if p.get("speciesId")}

    added_moves = sorted(set(new_moves) - set(old_moves))
    removed_moves = sorted(set(old_moves) - set(new_moves))
    changed_move_defs = sorted(k for k in set(old_moves) & set(new_moves) if old_moves[k] != new_moves[k])
    added_species = sorted(set(new_pokemon) - set(old_pokemon))
    removed_species = sorted(set(old_pokemon) - set(new_pokemon))

    species_move_additions = []
    species_move_removals = []
    released_changes = []
    unreleased_changes = []
    duplicate_additions = [sid for sid in added_species if is_duplicate_species(new_pokemon[sid])]

    for sid in sorted(set(old_pokemon) & set(new_pokemon)):
        op, np = old_pokemon[sid], new_pokemon[sid]
        if op.get("released") != np.get("released"):
            released_changes.append({"species": sid, "from": op.get("released"), "to": np.get("released")})
        af = sorted(set(np.get("fastMoves", [])) - set(op.get("fastMoves", [])))
        rf = sorted(set(op.get("fastMoves", [])) - set(np.get("fastMoves", [])))
        ac = sorted(set(np.get("chargedMoves", [])) - set(op.get("chargedMoves", [])))
        rc = sorted(set(op.get("chargedMoves", [])) - set(np.get("chargedMoves", [])))
        ae = sorted(set(np.get("extraChargedMoves", []) or []) - set(op.get("extraChargedMoves", []) or []))
        if af or ac or ae:
            entry = {"species": sid, "fast": af, "charged": ac, **({"extra_charged": ae} if ae else {})}
            if is_unreleased_species(np):
                unreleased_changes.append(entry)
            else:
                species_move_additions.append(entry)
        if rf or rc:
            entry = {"species": sid, "fast": rf, "charged": rc}
            if is_unreleased_species(np):
                unreleased_changes.append(entry)
            else:
                species_move_removals.append(entry)

    for sid in added_species:
        if is_unreleased_species(new_pokemon[sid]):
            unreleased_changes.append({"species": sid, "new_species": True})

    return {
        "available": True,
        "added_moves": added_moves,
        "removed_moves": removed_moves,
        "changed_move_defs": changed_move_defs,
        "added_species": added_species,
        "removed_species": removed_species,
        "species_move_additions_count": len(species_move_additions),
        "species_move_additions_sample": species_move_additions[:30],
        "species_move_removals_count": len(species_move_removals),
        "species_move_removals_sample": species_move_removals[:20],
        "released_changes": released_changes,
        "unreleased_changes": unreleased_changes,
        "duplicate_additions": duplicate_additions,
    }


def diff_recommendations(old_moves: dict | None, new_moves: dict[str, list[str]]) -> dict:
    old = old_moves if isinstance(old_moves, dict) else {}
    added = sorted(set(new_moves) - set(old))
    removed = sorted(set(old) - set(new_moves))
    changed = [
        {"species": sid, "from": old[sid], "to": new_moves[sid]}
        for sid in sorted(set(old) & set(new_moves))
        if old[sid] != new_moves[sid]
    ]
    return {
        "added_count": len(added),
        "removed_count": len(removed),
        "changed_count": len(changed),
        "added_sample": added[:20],
        "removed_sample": removed[:20],
        "changed_sample": changed[:20],
    }


def current_pinned_commit(source: str) -> str:
    match = COMMIT_RE.search(source)
    return match.group(1) if match else ""


def updated_snapshot(source: str, commit: str, sha: dict[str, str], *, updated_at: str | None = None) -> str:
    changed, n = re.subn(r"(?m)^COMMIT = '[0-9a-f]{40}'$",
                         f"COMMIT = '{commit}'", source)
    if n != 1:
        raise ValueError("Could not safely locate pinned commit")
    if updated_at is not None and UPDATED_AT_RE.search(changed):
        changed, n = UPDATED_AT_RE.subn(f"SOURCE_UPDATED_AT = '{updated_at}'", changed)
        if n != 1:
            raise ValueError("Could not safely locate SOURCE_UPDATED_AT")
    for filename, digest in (("gamemaster.json", sha["gamemaster.json"]),
                             ("Pokemon.js", sha["Pokemon.js"])):
        pattern = r"(?m)^    '" + re.escape(filename) + r"': \('([^']+)', '[0-9a-f]{64}'\),$"
        def replace(match, name=filename, value=digest):
            return f"    '{name}': ('{match.group(1)}', '{value}'),"
        changed, n = re.subn(pattern, replace, changed)
        if n != 1:
            raise ValueError("Could not safely locate pin: " + filename)
    return changed


def _atomic_write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp",
                                     mode="wb", delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(content)
            tmp.flush()
        except Exception:
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _apply_candidate_files(changes):
    # Backup exact bytes before mutating any path. This handles ordinary I/O
    # failures, not abrupt process termination or a second storage failure.
    originals = {path: path.read_bytes() if path.exists() else None for path, _ in changes}
    completed = []
    try:
        for path, content in changes:
            _atomic_write_bytes(path, content.encode("utf-8"))
            completed.append(path)
    except OSError as exc:
        failures = []
        for path in reversed(completed):
            try:
                old = originals[path]
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    _atomic_write_bytes(path, old)
            except OSError:
                failures.append(path.name)
        if failures:
            raise OSError(f"{exc}; restoration failed for: {', '.join(failures)}") from exc
        return exc
    return None


def candidate(now: datetime, *, fetch=download, target_commit: str | None = None) -> dict:
    """One coherent upstream revision; never replaces the running application's state."""
    if target_commit is not None:
        if not re.fullmatch(r"[0-9a-f]{40}", target_commit):
            raise ValueError("Invalid target commit")
        meta_raw = fetch(PVP_COMMIT_API.format(commit=target_commit))
    else:
        meta_raw = fetch(PVP_API)
    commit_meta = json.loads(meta_raw)
    commit = commit_meta["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid upstream commit")
    if target_commit is not None and commit != target_commit:
        raise ValueError("Upstream commit does not match requested pin")
    commit_date = (commit_meta.get("commit", {}).get("committer", {}).get("date")
                   or commit_meta.get("commit", {}).get("author", {}).get("date")
                   or now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    commit_message = (commit_meta.get("commit", {}).get("message") or "").splitlines()[0][:160]

    data = {name: fetch(PVP_RAW.format(commit=commit, path=path))
            for name, path in UPSTREAM.items()}
    gm = validate_gm(data["gamemaster.json"], data["Pokemon.js"])
    recommended, audit = load_recommended_with_audit(data["rankings"], gm)
    sha = {key: hashlib.sha256(data[key]).hexdigest() for key in ("gamemaster.json", "Pokemon.js")}
    old_source = SNAPSHOT.read_text(encoding="utf-8")
    previous_commit = current_pinned_commit(old_source)

    old_gm = None
    if previous_commit and previous_commit != commit:
        try:
            old_gm = json.loads(fetch(PVP_RAW.format(commit=previous_commit, path=UPSTREAM["gamemaster.json"])))
        except Exception:
            old_gm = None

    # Do not change the pinned source merely because upstream changed docs or UI.
    pins_match = all(
        ("'" + name + "': ('" + UPSTREAM[name] + "', '" + sha[name] + "')" in old_source)
        for name in ("gamemaster.json", "Pokemon.js")
    )
    new_source = old_source if pins_match else updated_snapshot(old_source, commit, sha, updated_at=commit_date)

    old_recommended_text = RECOMMENDATIONS.read_text(encoding="utf-8") if RECOMMENDATIONS.exists() else ""
    old_rec_obj = json.loads(old_recommended_text) if old_recommended_text else {}
    old_moves = old_rec_obj.get("moves") if isinstance(old_rec_obj, dict) else None
    gm_diff = diff_gamemaster(old_gm, gm)
    rec_diff = diff_recommendations(old_moves, recommended)
    updated_at = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    payload = {
        "schema": 1,
        "league": "great",
        "source_repo": PVP_REPO,
        "source_commit": commit,
        "source_commit_date": commit_date,
        "source_url": f"https://github.com/{PVP_REPO}/commit/{commit}",
        "source_sha256": hashlib.sha256(data["rankings"]).hexdigest(),
        "updated_at": updated_at,
        "previous_commit": previous_commit,
        "audit": audit,
        "diff_summary": {
            "gamemaster": gm_diff,
            "recommendations": rec_diff,
        },
        "moves": recommended,
    }
    raw_recommended = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    # Rankings may be re-generated without changing recommendations; avoid noisy proposals.
    if old_moves == recommended and old_recommended_text:
        raw_recommended = old_recommended_text

    quota_inputs = {
        "normal_gl": data["rankings"],
        "mega_gl": fetch(PVP_RAW.format(commit=commit, path=RANKING_FILES["mega_gl"])),
    }
    old_quota = QUOTA.read_bytes().decode("utf-8")
    quota_content, quota_changed = render_quota_candidate(commit, quota_inputs, old_quota)

    # Explicit verification targets for recent official updates.
    kingambit = next((p for p in gm["pokemon"] if p.get("speciesId") == "kingambit"), None)
    kingambit_has_kowtow = bool(kingambit and "KOWTOW_CLEAVE" in kingambit.get("chargedMoves", []))
    clefable = next((p for p in gm["pokemon"] if p.get("speciesId") == "clefable"), None)
    clefable_has_mystical = bool(clefable and "MYSTICAL_FIRE" in clefable.get("chargedMoves", []))

    return {
        "changed": new_source != old_source or raw_recommended != old_recommended_text or quota_changed,
        "quota_changed": quota_changed,
        "quota_content": quota_content,
        "quota_counts": {key: len(rows) for key, rows in json.loads(quota_content).items()
                         if key in RANKING_FILES},
        "game_changed": new_source != old_source,
        "recommendations_changed": raw_recommended != old_recommended_text,
        "source_repo": PVP_REPO,
        "source_url": f"https://github.com/{PVP_REPO}/commit/{commit}",
        "commit": commit,
        "commit_date": commit_date,
        "commit_message": commit_message,
        "previous_commit": previous_commit,
        "updated_at": updated_at,
        "recommended_count": len(recommended),
        "audit": audit,
        "diff_summary": {"gamemaster": gm_diff, "recommendations": rec_diff},
        "kingambit_has_kowtow_cleave": kingambit_has_kowtow,
        "kingambit_recommended": recommended.get("kingambit"),
        "clefable_has_mystical_fire": clefable_has_mystical,
        "clefable_recommended": recommended.get("clefable"),
        "snapshot_content": new_source,
        "recommendations_content": raw_recommended,
    }


def format_markdown_summary(report: dict) -> str:
    """Render human-readable sync result or visible failure diagnostics for CI summary."""
    status = report.get("status", "ok")
    lines = ["### PvPoke データ更新チェック", ""]
    lines.append(f"- 状態: **{status}**")
    lines.append(f"- 確認日時 (JST): `{report.get('time_jst', '')}`")
    if report.get("previous_commit"):
        lines.append(f"- 現行固定コミット: `{report['previous_commit'][:12]}`")
    if status == "failed":
        lines.append(f"- 失敗段階: `{report.get('failure_stage', 'unknown')}`")
        lines.append(f"- エラー: `{report.get('error', '')}`")
        lines.append(f"- 旧版維持: `{'yes' if report.get('previous_preserved', True) else 'no'}`（既存の固定データ・保存済みプリセットは変更なし）")
        return "\n".join(lines) + "\n"
    if not report.get("due"):
        lines.append("- 判定: イベント期間外・月次フォールバック対象外のため取得をスキップ")
        if report.get("calendar_errors"):
            lines.append(f"- カレンダー取得エラー: {len(report['calendar_errors'])}件")
        return "\n".join(lines) + "\n"
    lines.append(f"- 更新元: `{report.get('source_repo', PVP_REPO)}` @ `{str(report.get('commit', ''))[:12]}` ({report.get('commit_date', '')})")
    if report.get("source_url"):
        lines.append(f"- コミットURL: {report['source_url']}")
    lines.append(f"- 変更有無: `changed={report.get('changed')}` (game={report.get('game_changed')}, recommendations={report.get('recommendations_changed')}, quota={report.get('quota_changed')})")
    lines.append(f"- GL推奨構成数: `{report.get('recommended_count')}`")
    if "quota_counts" in report:
        counts = report["quota_counts"]
        lines.append(f"- Score rows (proposal only): GL {counts['normal_gl']} / Mega GL {counts['mega_gl']}")
    gm_diff = (report.get("diff_summary") or {}).get("gamemaster") or {}
    rec_diff = (report.get("diff_summary") or {}).get("recommendations") or {}
    if gm_diff.get("available"):
        lines.append(
            f"- GameMaster差分: 技追加 {len(gm_diff.get('added_moves', []))} / 技性能変更 {len(gm_diff.get('changed_move_defs', []))} / "
            f"習得技追加 {gm_diff.get('species_move_additions_count', 0)}種 / 習得技削除 {gm_diff.get('species_move_removals_count', 0)}種"
        )
        if gm_diff.get("unreleased_changes"):
            lines.append(f"- 注意（未解禁・暫定差分あり）: {len(gm_diff['unreleased_changes'])}件（公式告知と照合してから採否判断）")
        if gm_diff.get("duplicate_additions"):
            lines.append(f"- 注意（カップ重複種追加）: {', '.join(gm_diff['duplicate_additions'])}")
    if rec_diff:
        lines.append(
            f"- 推奨技差分: 追加 {rec_diff.get('added_count', 0)} / 削除 {rec_diff.get('removed_count', 0)} / 変更 {rec_diff.get('changed_count', 0)}"
        )
    audit = report.get("audit") or {}
    lines.append(
        f"- 除外件数（未解禁/重複/不正）: {len(audit.get('excluded_unreleased', []))} / "
        f"{len(audit.get('excluded_duplicates', []))} / {audit.get('excluded_illegal_count', 0)}"
    )
    return "\n".join(lines) + "\n"


def verify_staged_report(report, snapshot, recommendations, quota=None):
    """Check this job's generated bytes against the pre-write provenance report."""
    if report.get("status") != "ok":
        raise ValueError("Upstream report failed")
    if type(report.get("due")) is not bool or (report["due"] and type(report.get("changed")) is not bool):
        raise ValueError("Staged candidate report is missing eligibility or change status")
    if not report["due"] or not report["changed"]:
        return
    commit = report["commit"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or (
            report["source_repo"] != PVP_REPO
            or report["source_url"] != f"https://github.com/{PVP_REPO}/commit/{commit}"):
        raise ValueError("Candidate provenance mismatch")
    for key, payload in (("snapshot", snapshot), ("recommendations", recommendations)):
        if hashlib.sha256(payload).hexdigest() != report["staged_sha256"][key]:
            raise ValueError("Staged candidate digest mismatch: " + key)
    if report["game_changed"] and current_pinned_commit(snapshot.decode()) != commit:
        raise ValueError("Staged GameMaster pin does not match upstream commit")
    rec = json.loads(recommendations)
    if (rec.get("schema") != 1 or rec.get("league") != "great"
            or not isinstance(rec.get("moves"), dict)
            or len(rec["moves"]) != report["recommended_count"]):
        raise ValueError("Staged recommendation schema or count mismatch")
    if report["recommendations_changed"] and rec.get("source_commit") != commit:
        raise ValueError("Staged recommendations do not match upstream commit")
    if quota is None or hashlib.sha256(quota).hexdigest() != report["staged_sha256"].get("quota"):
        raise ValueError("Staged candidate digest mismatch: quota")
    if type(report.get("quota_changed")) is not bool:
        raise ValueError("Quota change status missing")
    if report["quota_changed"]:
        payload = json.loads(quota)
        if payload.get("source_commit") != commit or set(payload.get("sources", {})) != set(RANKING_FILES):
            raise ValueError("Staged quota provenance mismatch")
        for key, path in RANKING_FILES.items():
            info = payload["sources"][key]
            if (info.get("source") != PVP_RAW.format(commit=commit, path=path)
                    or not re.fullmatch(r"[0-9a-f]{64}", info.get("source_sha256", ""))
                    or not isinstance(payload.get(key), dict)):
                raise ValueError("Staged quota league metadata mismatch")
    game_delta = report["diff_summary"]["gamemaster"]
    if report["game_changed"] and game_delta.get("available") is not True:
        raise ValueError("Cannot compare candidate GameMaster to the previous revision")
    duplicates = game_delta.get("duplicate_additions", [])
    if duplicates:
        raise ValueError("New duplicate forms require review before proposal: " + ", ".join(duplicates))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true", help="Stage generated source files in the current checkout")
    p.add_argument("--force", action="store_true", help="Bypass the event/weekly eligibility check")
    p.add_argument("--commit", help="Specific 40-char upstream PvPoke commit SHA to verify/stage")
    p.add_argument("--now", help="ISO-8601 test time, defaults to current UTC time")
    p.add_argument("--summary-out", help="Optional path to write a Markdown summary report")
    p.add_argument("--verify-staged-report", type=Path, help="Verify staged artifacts before publishing a proposal")
    args = p.parse_args(argv)
    if args.verify_staged_report:
        report = json.loads(args.verify_staged_report.read_bytes())
        verify_staged_report(report, SNAPSHOT.read_bytes(), RECOMMENDATIONS.read_bytes(), QUOTA.read_bytes())
        return 0
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    if now.tzinfo is None:
        p.error("--now needs a timezone")

    previous_commit = ""
    if SNAPSHOT.exists():
        previous_commit = current_pinned_commit(SNAPSHOT.read_text(encoding="utf-8"))

    def emit(report: dict, code: int) -> int:
        if args.summary_out:
            Path(args.summary_out).write_text(format_markdown_summary(report), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return code

    calendars, errors = [], []
    if not args.force:
        for url in ICS:
            try:
                calendars.append(read_event_starts(download(url, 2_000_000)))
            except Exception as exc:
                errors.append({"calendar": url, "error": type(exc).__name__ + ": " + str(exc)[:200]})
    due, events = eligible(now, calendars, force=args.force)
    report = {
        "status": "ok",
        "time_jst": now.astimezone(JST).isoformat(),
        "weekly": now.astimezone(JST).weekday() == 0,
        "events": events,
        "calendar_errors": errors,
        "due": due,
        "previous_commit": previous_commit,
    }
    if not due:
        if not calendars:
            report.update({
                "status": "failed",
                "failure_stage": "calendar_fetch",
                "error": "No calendar feed could be retrieved",
                "previous_preserved": True,
            })
            return emit(report, 2)  # No calendar data means no reliable event detection.
        return emit(report, 0)

    try:
        result = candidate(now, target_commit=args.commit)
    except Exception as exc:
        report.update({
            "status": "failed",
            "failure_stage": "upstream_fetch_or_validate",
            "error": f"{type(exc).__name__}: {str(exc)[:300]}",
            "previous_preserved": True,
        })
        return emit(report, 1)

    report.update({k: result[k] for k in (
        "changed", "game_changed", "recommendations_changed", "quota_changed", "quota_counts",
        "source_repo", "source_url", "commit", "commit_date", "commit_message",
        "updated_at", "recommended_count", "audit", "diff_summary",
        "kingambit_has_kowtow_cleave", "kingambit_recommended",
        "clefable_has_mystical_fire", "clefable_recommended",
    )})
    report["staged_sha256"] = {
        name: hashlib.sha256(result[field].encode("utf-8")).hexdigest()
        for name, field in (("snapshot", "snapshot_content"), ("recommendations", "recommendations_content"), ("quota", "quota_content"))
    }
    if args.apply and result["changed"]:
        previous_preserved = True
        try:
            verify_staged_report(report, result["snapshot_content"].encode("utf-8"),
                                 result["recommendations_content"].encode("utf-8"),
                                 result["quota_content"].encode("utf-8"))
            changes = [(path, result[field]) for changed, path, field in (
                ("game_changed", SNAPSHOT, "snapshot_content"),
                ("recommendations_changed", RECOMMENDATIONS, "recommendations_content"),
                ("quota_changed", QUOTA, "quota_content"),
            ) if result[changed]]
            previous_preserved = False
            write_error = _apply_candidate_files(changes)
            if write_error is not None:
                previous_preserved = True
                raise write_error
        except Exception as exc:
            report.update({
                "status": "failed",
                "failure_stage": "apply_stage",
                "error": f"{type(exc).__name__}: {str(exc)[:300]}",
                "previous_preserved": previous_preserved,
            })
            return emit(report, 1)
    return emit(report, 0)


if __name__ == "__main__":
    sys.exit(main())
