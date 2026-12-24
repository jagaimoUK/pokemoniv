"""Private identity evidence, separate from combatant data; never cleanup authority."""
from pvpoke_ownership import _id, _int, _iv_index, _unpack, OwnershipUnavailable
from pvpoke_battle_store import SINGLE_OWNER

PRIVATE_FIELDS = frozenset(("instance_id", "instance_revision", "owned_binding", "owned_bindings",
                            "owned_binding_status", "physical_instance_id"))


def without_private_fields(value):
    """Old party data may contain raw, untrusted IDs anywhere in nested rows."""
    if isinstance(value, dict):
        return {k: without_private_fields(v) for k, v in value.items() if k not in PRIVATE_FIELDS}
    if isinstance(value, list):
        return [without_private_fields(v) for v in value]
    return value


def member_matches(member, observed, cp):
    if not isinstance(member, dict) or not observed or observed.get("state") != "confirmed_owned":
        return False
    ivs = observed.get("ivs") or {}
    return (type(cp) is int and cp == observed.get("current_cp")
            and member.get("species") == observed.get("species_id")
            and all(type(member.get(k)) is int and member[k] == ivs.get(v)
                    for k, v in (("atk", "attack"), ("def", "defense"), ("hp", "hp"))))


def assert_owner(inventory):
    if inventory.owner != SINGLE_OWNER:
        raise ValueError("保有個体の所有者を確認できません")


IDENTITY_PAGE_LIMIT = 32
DEFER = "defer"


def identity_page(inventory, request):
    """Indexed exact-form/IV owner lookup, bounded pages and revision cursor."""
    assert_owner(inventory)
    if (type(request) is not dict or not {"species","atk","def","hp"} <= request.keys()
            or request.keys()-{"species","atk","def","hp","after","ledger_revision"}):
        raise ValueError("保有個体の検索条件が不正です")
    sid=inventory._species(request["species"])
    ivs={k:_int(request[v],0,15) for k,v in (("attack","atk"),("defense","def"),("hp","hp"))}
    after=request.get("after","")
    if after!="":
        _id(after)
        if "ledger_revision" not in request:
            raise ValueError("検索のrevisionが必要です")
    expected=request.get("ledger_revision")
    if "ledger_revision" in request:
        _int(expected,0,(1<<63)-1)

    def empty(ledger=0):
        if expected is not None and expected!=ledger:
            raise RuntimeError("保有個体が更新されました。読み込み直してください")
        return {"ledger_revision":ledger,"items":[],"has_more":False,"next_after":None}

    if not inventory.store.path.exists():
        return empty()
    with inventory.store._reader() as db:
        if not inventory._exists(db):
            return empty()
        ledger=inventory._revision(db)
        response=empty(ledger)
        rows=db.execute("""SELECT instance_id,body,digest FROM owned_instances_v1
          WHERE owner_scope=? AND species_id=? AND iv_index=? AND instance_id>?
          ORDER BY instance_id LIMIT ?""",(inventory.owner,sid,_iv_index(ivs),after,IDENTITY_PAGE_LIMIT+1)).fetchall()
        for ident,body,digest in rows[:IDENTITY_PAGE_LIMIT]:
            observed=_unpack((body,digest))
            if observed.get("instance_id")!=ident or observed.get("species_id")!=sid or observed.get("ivs")!=ivs:
                raise OwnershipUnavailable("Inventory record identity mismatch")
            state=observed.get("state")
            if state not in ("confirmed_owned","confirmed_absent","unknown"):
                raise OwnershipUnavailable("Invalid inventory state")
            cp=observed.get("current_cp")
            eligible=state=="confirmed_owned" and type(cp) is int
            # Moveset availability is separate from physical identity validity.
            # In particular a single charged move may be a confirmed owned copy.
            moves=observed.get("current_moves") or {}
            charged=moves.get("charged") or []
            response["items"].append({"instance_id":ident,"instance_revision":_int(observed["revision"],1,(1<<63)-1),
                "state":state,"current_cp":cp,"bindable":eligible,
                "moves_status":("unobserved" if not moves.get("fast") or not charged else
                                "single_charged" if len(charged)==1 else "observed")})
        response["has_more"]=len(rows)>IDENTITY_PAGE_LIMIT
        response["next_after"]=rows[IDENTITY_PAGE_LIMIT-1][0] if response["has_more"] else None
        return response


def verify_bindings(inventory, members, request):
    """Explicit unlink also checks ledger revision; never infer ID from same IV."""
    assert_owner(inventory)
    if (type(request) is not dict or set(request) != {"ledger_revision", "slots"}
            or type(request["ledger_revision"]) is not int or request["ledger_revision"] < 0
            or type(request["slots"]) is not list or len(request["slots"]) != len(members)):
        raise ValueError("保有個体の紐付け形式が不正です")
    slots = request["slots"]
    if not inventory.store.path.exists():
        if request["ledger_revision"] == 0 and all(x is None or x==DEFER for x in slots):
            return list(slots)
        raise RuntimeError("保有個体が更新されました。読み込み直してください")
    with inventory.store._reader() as db:
        exists = inventory._exists(db)
        revision = inventory._revision(db) if exists else 0
        if revision != request["ledger_revision"]:
            raise RuntimeError("保有個体が更新されました。読み込み直してください")
        result, seen = [], set()
        for member, link in zip(members, slots):
            if link is None or link==DEFER:
                result.append(link)
                continue
            if (type(link) is not dict or set(link) != {"instance_id", "revision", "current_cp"}
                    or type(link["revision"]) is not int or not exists):
                raise ValueError("保有個体の指定が不正です")
            ident = _id(link["instance_id"])
            observed = inventory._instance(db, ident)
            if ident in seen or not member_matches(member, observed, link["current_cp"]) or observed["revision"] != link["revision"]:
                raise ValueError("保有個体の姿・IV・CP・確認状態が一致しません")
            seen.add(ident)
            result.append({**link, "observed": {"species": member["species"], "atk":member["atk"],
                                                "def":member["def"], "hp":member["hp"]}})
        return result


def resolve_bindings(inventory, members, links):
    """A projection is versioned evidence. It can become stale immediately."""
    assert_owner(inventory)
    if not inventory.store.path.exists():
        if any(link is not None for link in links):
            raise RuntimeError("保有個体を確認できません")
        return 0, [{"status": "unknown"} for _ in members]
    with inventory.store._reader() as db:
        exists = inventory._exists(db)
        ledger = inventory._revision(db) if exists else 0
        result = []
        for i, member in enumerate(members):
            link = links[i] if i < len(links) else None
            if link is None:
                result.append({"status": "unknown"})
                continue
            observed = inventory._instance(db, link["instance_id"]) if exists else None
            if member_matches(member, observed, link["current_cp"]) and observed["revision"] == link["revision"]:
                result.append({"status": "verified", **{k:link[k] for k in ("instance_id","revision","current_cp")}})
            else:
                result.append({"status": "stale"})
        return ledger, result
