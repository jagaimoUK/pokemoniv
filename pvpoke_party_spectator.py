"""Bounded owner-scoped hypothetical AI vs AI replay; not live battle state."""
import hashlib
import json
import subprocess
import time
from pathlib import Path

import pvpoke_party_core as core
import pvpoke_iv_modes as iv_modes
import pvpoke_team_battle as battle
from pvpoke_child_env import child_environment
from pvpoke_calculation_version import calculation_version
from pvpoke_cp_candidates import matches, representative
from pvpoke_mega import is_mega_form

ROOT = Path(__file__).resolve().parent
WORKER = ROOT / "pvpoke_party_spectator.js"
SEED = 1225
WALL_SECONDS = 15
MAX_BYTES = 4 * 1024 * 1024
KEYS = {"mode", "spectator", "members", "opponents", "ruleset"}
CARD_KEYS = {"species", "fast", "charged1", "charged2", "atk", "def", "hp", "level_override", "cp"}
PRACTICE_KEYS = ("species", "fast", "charged1", "charged2", "atk", "def", "hp")


def validate(args, engine):
    if (type(args) is not dict or set(args) not in (KEYS, KEYS | {"fixed_slots"}) or args["spectator"] is not True
            or args["mode"] != "select" or args["ruleset"] != "cp1500-lv50"
            or engine.CP_CAP != 1500 or engine.MAX_LEVEL != 50):
        raise ValueError("観戦はCP1500・PL50の6対6選出専用です。他の計算条件と組み合わせられません")
    if "fixed_slots" in args:
        slots = args["fixed_slots"]
        if (type(slots) is not list or len(slots) != 2
                or any(type(team) is not list or len(team) != 3
                       or any(type(i) is not int or not 0 <= i < 6 for i in team)
                       or len(set(team)) != 3 for team in slots)):
            raise ValueError("双方の先発1体と後続2体を重複なく選択してください")
    for roster in (args["members"], args["opponents"]):
        if type(roster) is not list or len(roster) != 6:
            raise ValueError("観戦には両者の6体ずつが必要です")
        for row in roster:
            if (type(row) is not dict or not {"species", "fast", "charged1", "charged2"} <= row.keys()
                    or not row.keys() <= CARD_KEYS):
                raise ValueError("観戦のポケモン設定が不正です")
            if any(type(row[k]) is not str for k in ("species", "fast", "charged1", "charged2")):
                raise ValueError("観戦のポケモン・技は文字列で指定してください")
            ivs = [row.get(k) for k in ("atk", "def", "hp")]
            if not all(v is None for v in ivs) and any(type(v) is not int or not 0 <= v <= 15 for v in ivs):
                raise ValueError("個体値は0〜15の整数を3つ指定してください")
            if "cp" in row and (type(row["cp"]) is not int or not 10 <= row["cp"] <= 1500):
                raise ValueError("CPは10〜1500の整数で指定してください")
            if "level_override" in row:
                level = row["level_override"]
                if type(level) not in (int, float) or not 1 <= level <= 50 or level * 2 % 1:
                    raise ValueError("指定レベルは1〜50の0.5刻みです")


def _cancelled(builder, jid):
    with builder._lock:
        if jid and builder._cancel:
            raise ValueError("cancelled")


def _cp_representative(raw, species, cpms, label):
    sid = raw["species"].strip().lower()
    if sid.endswith("_shadow-shadow"):
        sid = sid.removesuffix("-shadow")
    p = species.get(sid)
    if (p is None or is_mega_form(sid) or sid.startswith("cramorant_")
            or not battle._is_legal_cpu_species(sid, p, allow_cramorant=True)):
        raise ValueError(f"{label}: 観戦では未対応のポケモンです {sid}")
    levels = iv_modes._levels(p, cpms, 50)
    if "level_override" in raw:
        levels = [(lv,cpm) for lv,cpm in levels if lv == raw["level_override"]]
    exact = tuple(raw.get(k) for k in ("atk", "def", "hp"))
    known = all(v is not None for v in exact)
    candidates = list(matches(p["baseStats"], levels, raw["cp"], exact if known else None))
    best = representative(candidates, p["baseStats"], cpms)
    if best is None:
        raise ValueError(f"{label}: {sid} の指定CPに一致する個体値・レベルがありません")
    return {**raw, "atk":best.attack, "def":best.defense, "hp":best.stamina,
            "level_override":best.level}, len(candidates)


def _normalize(builder, rows, catalog, species, cpms, engine, label, moves):
    resolved = []
    assumptions = []
    for raw in rows:
        known = all(raw.get(k) is not None for k in ("atk", "def", "hp"))
        if "cp" in raw and (not known or "level_override" not in raw):
            prepared, count = _cp_representative(raw, species, cpms, label)
            resolved.append(prepared)
            assumptions.append({"iv_assumption":"supplied_iv_cp_matching_level" if known else "cp_compatible_representative",
                                "cp_candidate_count":count})
        else:
            resolved.append(raw)
            assumptions.append({"iv_assumption":"supplied" if known else "default"})
    cards = builder._normalize(resolved, catalog, species, cpms, engine, label)
    for raw, card, assumptions_for_card in zip(rows, cards, assumptions):
        sid = card["species"]
        if (is_mega_form(sid) or sid.startswith("cramorant_")
                or not battle._is_legal_cpu_species(sid, species.get(sid), allow_cramorant=True)
                or battle._unsupported_move(card, moves)):
            raise ValueError("観戦では未対応のポケモン・技です: " + sid)
        battle.prepared(battle.prepared_card(card))
        if "cp" in raw and raw["cp"] != card["cp"]:
            raise ValueError(f"{label}: {sid} の指定CPと計算CPが一致しません。個体値・レベルを確認してください")
        card.update(assumptions_for_card)
    battle.six([battle.prepared_card(card) for card in cards], battle.prepared, True)
    return cards


def _select(own, enemy, matrix):
    result = core.choose_three([p["id"] for p in own], [p["id"] for p in enemy], matrix,
        clause={p["id"]: p["roster_clause_id"] for p in own},
        enemy_clause={p["id"]: p["roster_clause_id"] for p in enemy})
    if result.get("status") != "計算済み" or not result.get("recommendations"):
        raise ValueError("全9シールド条件が揃わないため観戦を開始できません")
    choice = result["recommendations"][0]
    lookup = {p["id"]: p for p in own}
    opposing_lookup = {p["id"]: p["species"] for p in enemy}
    return [lookup[ident] for ident in choice["selection"]], {
        "worst": choice["worst"], "optimistic_matching_worst": choice["optimistic_matching_worst"],
        "own_variants": result["own_variants"], "opponent_variants": result["opponent_variants"],
        "candidates": result["own_variants"], "worst_opponent": [opposing_lookup[i] for i in choice["worst_opponent"]],
        "interpretation": result["interpretation"]}


def _run_worker(builder, jid, path, digest, own, enemy, *, fixed=False):
    message = json.dumps({"gamemasterPath": str(path), "expectedSha256": digest, "seed": SEED, "fixed": fixed,
        "handoff": {"schema": "rl-private-3v3-handoff-v1", "ruleset_id": battle.RULESET,
            "own_team": [battle.prepared_card(p) for p in own],
            "opponent_team": [battle.prepared_card(p) for p in enemy]}},
        ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    deadline = time.monotonic() + WALL_SECONDS
    _cancelled(builder, jid)
    try:
        with subprocess.Popen(["node", "--max-old-space-size=256", str(WORKER)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=ROOT,
                env=child_environment({"PVP_PVPOKE_SOURCE": str(ROOT / "vendor" / "pvpoke")})) as child:
            try:
                pending = message
                while True:
                    _cancelled(builder, jid)
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return {"outcome": "worker_timeout", "frames": [], "policy": None}
                    try:
                        raw, _ = child.communicate(input=pending, timeout=min(0.25, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        pending = None
                _cancelled(builder, jid)
                if child.returncode or len(raw) > MAX_BYTES:
                    return {"outcome": "worker_unavailable", "frames": [], "policy": None}
                try:
                    result = json.loads(raw)
                except (ValueError, UnicodeError):
                    return {"outcome": "worker_unavailable", "frames": [], "policy": None}
                fields = {"outcome", "frames", "policy"}
                if fixed:
                    fields.add("comparison")
                if (type(result) is not dict or set(result) != fields
                        or result["outcome"] not in ("self_ko_win", "opponent_ko_win", "simultaneous_ko",
                            "timeout", "turn_limit", "unsupported", "decision_limit", "output_limit")
                        or type(result["frames"]) is not list or len(result["frames"]) > 2001
                        or not isinstance(result["policy"], str)):
                    return {"outcome": "worker_unavailable", "frames": [], "policy": None}
                return result
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    except OSError:
        return {"outcome": "worker_unavailable", "frames": [], "policy": None}


def _practice(rows):
    return [{**{key: p[key] for key in PRACTICE_KEYS}, "level_override": p["level"]} for p in rows]


def compute(builder, jid, args, catalog, species, cpms, engine, work):
    validate(args, engine)
    _cancelled(builder, jid)
    # Existing matrix worker uses the same local GM. No fetching, training or external AI.
    path = engine.DATA / "gamemaster.json"
    if path.stat().st_size > battle.MAX_QUICK_GAMEMASTER_BYTES:
        raise ValueError("観戦のゲームデータが上限を超えています")
    content = path.read_bytes()
    if len(content) > battle.MAX_QUICK_GAMEMASTER_BYTES:
        raise ValueError("観戦のゲームデータが上限を超えています")
    master = json.loads(content)
    digest = hashlib.sha256(content).hexdigest()
    moves = {row["moveId"]: row for row in master["moves"]}
    rosters = [_normalize(builder, args[k], catalog, species, cpms, engine, label, moves)
               for k, label in (("members", "自分"), ("opponents", "相手"))]
    own, enemy = rosters
    version = calculation_version(engine.DATA)
    if not version or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("計算に使用するゲームデータを確認できません")
    chosen, reasons = [], {}
    deadline = time.monotonic() + 45
    with battle.stage_fixed_gamemaster(content, prefix="pokemoniv-spectator-") as pinned:
        if "fixed_slots" in args:
            # Validate all twelve as above. A lead is special, reserve order is not.
            for team, slots in zip(rosters, args["fixed_slots"]):
                chosen.append([team[i] for i in [slots[0], *sorted(slots[1:])]])
            builder._record(jid, "running", {"progress": 15, "message": "選んだ3体で相手の応手を比較中"})
            result = _run_worker(builder, jid, pinned, digest, *chosen, fixed=True)
        else:
            for label, a, b in (("own", own, enemy), ("opponent", enemy, own)):
                _cancelled(builder, jid)
                matrix, _ = builder._matrix(jid, a, b, version, engine, pinned.parent,
                                             enemy_ids={p["id"] for p in b}, full_conditions=True,
                                             pinned_gamemaster=(pinned, digest), matrix_deadline=deadline,
                                             matrix_progress=(2,47) if label=="own" else (47,95))
                selection, reason = _select(a, b, matrix)
                chosen.append(selection)
                reasons[label] = reason
            builder._record(jid, "running", {"progress": 97, "message": "AI同士の仮想対戦を計算中"})
            result = _run_worker(builder, jid, pinned, digest, *chosen)
    if "fixed_slots" in args and (version != calculation_version(engine.DATA)
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
        raise ValueError("ゲームデータが更新されました。再計算してください")
    if not result["frames"]:
        raise ValueError("観戦の対戦計算を完了できませんでした: " + result["outcome"])
    _cancelled(builder, jid)
    all_cards = [[{**battle.prepared_card(card), "iv_assumption":card["iv_assumption"],
                   **({"cp_candidate_count":card["cp_candidate_count"]} if "cp_candidate_count" in card else {})}
                  for card in roster] for roster in rosters]
    selected_cards = [[next(card for card in all_cards[i] if card["combatant_id"] == p["id"]) for p in team]
                      for i, team in enumerate(chosen)]
    response = {"kind": "ai_spectator", "seed": SEED, **result,
        "selection": {"own": selected_cards[0], "opponent": selected_cards[1], "reason": reasons},
        "assumptions": ["登録した6体、技と仮定個体値から各AIが独立して静的選出します。",
            "登録CPがあれば一致する個体値・レベルの候補数を計算し、不明個体値は能力値積最大の代表1件を選びます。実個体値の特定ではありません。CPなしの場合は既存デフォルト、未指定レベルはCP上限内の最大レベルです。",
            "対戦AIは各自の観測と合法手だけを使用します。実際の相手の意図や勝率を示すものではありません。"],
        "game_data_sha256": digest, "calculation_version": version,
        "practice": None}
    if "fixed_slots" in args:
        response["assumptions"][0] = "指定した両チームの先発と後続を固定。全快・ゲージ0・盾各2枚、同じ乱数で比較します。"
    if result["outcome"] in ("self_ko_win", "opponent_ko_win", "simultaneous_ko"):
        response["practice"] = {"quick_three": True, "own_members": _practice(chosen[0]),
                                "opponent_members": _practice(chosen[1])}
    return response
