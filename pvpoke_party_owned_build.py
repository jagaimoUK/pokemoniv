"""Strict read-only pool for filling empty party slots from existing ownership."""
from collections import Counter, defaultdict
import sqlite3
from pvpoke_mega import compute_cp, is_mega_form
from pvpoke_ownership import Ownership, OwnershipUnavailable
from pvpoke_battle_store import BattleStore, BattleStoreError

OWNED = "confirmed_inventory"
IDEAL = "theory"
SUPPORTED_CAP = 1500


def _prepare(record, catalog, species, cpms, engine):
    sid = record.get("species_id")
    row = species.get(sid)
    entry = catalog.get(sid)
    if (not row or not entry or sid.startswith("minior") or is_mega_form(sid)
            or "mega" in row.get("tags", ())):
        return None, "unsupported_form"
    ivs, cp = record.get("ivs"), record.get("current_cp")
    if (type(ivs) is not dict or set(ivs) != {"attack","defense","hp"}
            or any(type(v) is not int or not 0 <= v <= 15 for v in ivs.values())
            or type(cp) is not int or cp < 10):
        return None, "unknown_current_cp_or_iv"
    if cp > SUPPORTED_CAP:
        return None, "cp_over_limit"
    if not isinstance(cpms,(tuple,list)) or len(cpms) < 101:
        return None, "level_unconfirmed"
    known = record.get("current_level")
    floor, top = float(row.get("levelFloor",1)), min(float(row.get("levelCap",50)),50)
    if known is not None:
        if (type(known) not in (int,float) or not floor <= known <= top or known * 2 % 1
                or compute_cp(row["baseStats"],ivs,known,cpms) != cp):
            return None, "level_or_cp_conflict"
        level, inferred = known, False
    else:
        # Include Lv50.5 and Lv51 when checking ambiguity; do not silently
        # lower an already boosted or over-level individual into normal GL.
        matches = [half/2 for half in range(2,103) if half/2 >= floor and
                   compute_cp(row["baseStats"],ivs,half/2,cpms) == cp]
        if len(matches) != 1 or matches[0] > top:
            return None, "level_unconfirmed"
        level,inferred = matches[0],True
    moves = record.get("current_moves")
    if (type(moves) is not dict or moves.get("fast") not in entry.get("fastMoves", ())
            or not isinstance(moves.get("charged"),list) or len(moves["charged"]) not in (1,2)):
        return None, "moves_unconfirmed"
    fast, charged = moves["fast"], moves["charged"]
    first,second = charged[0],charged[1] if len(charged)==2 else ""
    if not engine.valid_charged_pair(first,second,entry.get("chargedMoves",())):
        return None, "moves_unconfirmed"
    raw = {"species":sid,"fast":fast,"charged1":first,"charged2":second,
           "atk":ivs["attack"],"def":ivs["defense"],"hp":ivs["hp"],"level_override":level}
    return (raw, cp, inferred), None


def load_candidates(*, catalog, species, cpms, engine, fixed, capacity, normalize, inventory=None, pages=1,
                    only_species=None, diversify_forms=False):
    """Use one bounded existing SQLite snapshot. Never return instance IDs."""
    evidence = dict(source=OWNED, status="ok", ledger_revision=None, observed_records=0,
                    eligible_records=0, compared_configurations=0, unique_additional_species=0,
                    inferred_levels=0, skipped={}, has_more=False, compared_subset=False)
    try:
        inventory = inventory if inventory is not None else Ownership(BattleStore.from_volume(), species_ids=catalog)
        snapshot = inventory.list_snapshot(state="confirmed_owned", limit=128, include_scopes=False)
        items = list(snapshot["items"])
        for _ in range(1, min(pages, 4)):
            if not snapshot["has_more"] or not snapshot.get("next_after"):
                break
            page = inventory.list_snapshot(state="confirmed_owned", limit=128, include_scopes=False,
                                           after=snapshot["next_after"])
            if page["ledger_revision"] != snapshot["ledger_revision"]:
                return [], {**evidence, "status": "inventory_unavailable"}
            items.extend(page["items"])
            snapshot = page
    except (BattleStoreError, OwnershipUnavailable, OSError, sqlite3.Error):
        return [], {**evidence, "status":"inventory_unavailable"}
    evidence.update(ledger_revision=snapshot["ledger_revision"],has_more=snapshot["has_more"])
    groups = defaultdict(list)
    skips = Counter()
    fixed_species = {x["roster_clause_id"] for x in fixed}
    seen = set()
    for record in items:
        evidence["observed_records"] += 1
        if record.get("state") != "confirmed_owned":
            skips["not_confirmed_owned"] += 1
            continue
        candidate, reason = _prepare(record,catalog,species,cpms,engine)
        if candidate is None:
            skips[reason] += 1
            continue
        raw,cp,inferred = candidate
        try:
            item, = normalize([raw])
        except (ValueError,KeyError,TypeError):
            skips["unsupported_rules"] += 1
            continue
        if item["cp"] != cp or item["level"] != raw["level_override"]:
            skips["level_or_cp_conflict"] += 1
            continue
        clause = item["roster_clause_id"]
        if only_species is not None and item["species"] not in only_species:
            skips["other_species"] += 1
            continue
        if clause in fixed_species:
            skips["fixed_species_excluded"] += 1
            continue
        evidence["eligible_records"] += 1
        evidence["inferred_levels"] += int(inferred)
        # Exact same calculation card may be reused. Neither identifying the
        # real individual nor editing/deduping its stored records is needed.
        if item["id"] in seen:
            skips["equal_combat_configuration"] += 1
            continue
        seen.add(item["id"])
        groups[clause].append(item)
    if pages > 1:
        # Keep species breadth, but avoid taking the first ledger row for
        # every species. Diversify moves and effective stats at the observed
        # level. A candidate below its potential CP stays at its actual level.
        for clause,rows in groups.items():
            if len(rows)<2:
                continue
            def stats(p):
                s=species[p["species"]]["baseStats"]
                m=cpms[int(2*p["level"])-2]
                return ((s["atk"]+p["atk"])*m, (s["def"]+p["def"])*m, int((s["hp"]+p["hp"])*m))
            extremes = [max(rows,key=lambda p:(p["cp"],p["id"]))]
            for index in range(3):
                extremes.append(max(rows,key=lambda p:(stats(p)[index],p["cp"],p["id"])))
            moves = {}
            for row in sorted(rows,key=lambda p:(-p["cp"],p["id"])):
                moves.setdefault((row["fast"],*sorted((row["charged1"],row["charged2"]))),row)
            # Keep one observed exemplar of every form before spending the
            # remaining same-dex slots on alternate IVs of the leading form.
            forms = {}
            if diversify_forms:
                for p in sorted(rows,key=lambda x:(-x["cp"],x["id"])):
                    forms.setdefault(p["species"],p)
            ordered = [*forms.values(),*extremes,*moves.values(),*rows]
            groups[clause]=list({p["id"]:p for p in ordered}.values())
    if diversify_forms:
        evidence["eligible_shadows"] = sum(p["species"].endswith("_shadow")
                                          for rows in groups.values() for p in rows)
    admitted=[]
    while len(admitted)<capacity and any(groups.values()):
        # A large number of same-species alternatives must not crowd out
        # different legal species under the existing 48-calculation limit.
        for rows in groups.values():
            if rows:
                admitted.append(rows.pop(0))
                if len(admitted)>=capacity:
                    break
    if diversify_forms:
        evidence["compared_shadows"] = sum(p["species"].endswith("_shadow") for p in admitted)
    evidence.update(compared_configurations=len(admitted), unique_additional_species=len(groups),
                    compared_subset=len(admitted)<len(seen), skipped=dict(skips))
    return admitted,evidence
