"""Budgeted, anonymous second opinion for a locally extracted tournament roster.

This boundary deliberately cannot carry document pixels or free text. The model
can flag a recognized slot for human review but cannot register or edit it.
"""
import re

from pvpoke_tournament_ai import REQUEST_ID, _atom, _owner, _usage, digest
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_doc_intake import (
    DocumentIntakeError, LocalOpponent, MAX_GROUPS, vendor_candidates,
)
from pvpoke_tournament_gemini_sdk import LEVELS, MODELS, ProviderFailure, _strict_json, _usage as sdk_usage, _wire

OPERATION = "review-document-candidates"
SCHEMA = "pokemoniv-tournament-document-candidates-v1"
REPLY = "pokemoniv-tournament-document-review-v1"
MAX_SLOTS = 6 * MAX_GROUPS
_SYSTEM = (
    "Review a tentative Pokémon GO tournament roster extracted locally. "
    "Use only structured canonical game data. Review each opponent independently. "
    "Flag occupied slots if their species repeats in that opponent or a recognized move looks inconsistent. "
    "Do not fill missing moves or slots, change form, infer names, or invent data. "
    "An unflagged slot is not proof that the local extraction was correct. "
    "A review index is (opponent - 1) times six plus the one-based slot. "
    "Return only the JSON field review_slots, an array of unique occupied review indices."
)
_RESPONSE = {"type":"OBJECT","properties":{
    "review_slots":{"type":"ARRAY","maxItems":MAX_SLOTS,"items":{
        "type":"INTEGER","minimum":1,"maximum":MAX_SLOTS}},
},"required":["review_slots"]}
_ID = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
_MOVE = re.compile(r"[A-Z][A-Z0-9_]{0,63}\Z")


def _exact(value, fields):
    return type(value) is dict and set(value) == set(fields)


def _occupied(payload):
    if (not _exact(payload, ("schema","opponents")) or payload["schema"]!=SCHEMA
            or type(payload["opponents"]) is not list or not 1<=len(payload["opponents"])<=MAX_GROUPS):
        raise Denied("invalid_input",400)
    result=set()
    for i, row in enumerate(payload["opponents"],1):
        if (not _exact(row,("opponent","slots")) or type(row["opponent"]) is not int or row["opponent"]!=i
                or type(row["slots"]) is not list or len(row["slots"])!=6):
            raise Denied("invalid_input",400)
        for j, slot in enumerate(row["slots"],1):
            if slot is None:
                continue
            if (type(slot) is not list or len(slot)!=4 or type(slot[0]) is not str or not _ID.fullmatch(slot[0])
                    or any(v is not None and (type(v) is not str or not _MOVE.fullmatch(v)) for v in slot[1:])):
                raise Denied("invalid_input",400)
            result.add((i-1)*6+j)
    if not result:
        raise Denied("invalid_input",400)
    return result


def canonical_payload(payload, catalog):
    occupied=_occupied(payload)
    drafts=[LocalOpponent("", tuple(None if item is None else tuple(item) for item in group["slots"]),(),())
            for group in payload["opponents"]]
    def legal(species, move, fast):
        record=catalog.get(species)
        if type(record) is not dict:
            return False
        moves=record.get("fastMoves" if fast else "chargedMoves")
        return type(moves) is list and move in moves
    try:
        return vendor_candidates(drafts, known_species=catalog, legal_move=legal),occupied
    except DocumentIntakeError:
        raise Denied("document_candidate_unverified",422) from None


def sdk_document_review(client, types, *, model, thinking, output_tokens, timeout_seconds, payload):
    # Defense in depth. Gateway supplies a fresh server-rebuilt catalog projection.
    _occupied(payload)
    if (model not in MODELS or thinking not in LEVELS
            or type(output_tokens) is not int or not 256<=output_tokens<=8192
            or type(timeout_seconds) not in (float,int) or not .1<=timeout_seconds<=60):
        raise ProviderFailure("provider_invalid_parameters")
    t=types
    part=t.Part.from_text(text=_wire(payload, 24000))
    config=t.GenerateContentConfig(
        system_instruction=_SYSTEM,candidate_count=1,
        automatic_function_calling=t.AutomaticFunctionCallingConfig(disable=True),
        automatic_continuation=False,max_output_tokens=output_tokens,
        thinking_config=t.ThinkingConfig(thinking_level=thinking.upper(),include_thoughts=False),
        http_options=t.HttpOptions(timeout=int(min(timeout_seconds,25)*1000),
                                   retry_options=t.HttpRetryOptions(attempts=1)),
        response_mime_type="application/json",response_schema=_RESPONSE,
    )
    res=client.models.generate_content(model=model,contents=[t.Content(role="user",parts=[part])],config=config)
    usage=sdk_usage(getattr(res,"usage_metadata",None))
    answer=None
    candidates=getattr(res,"candidates",None) or []
    if len(candidates)==1:
        cand=candidates[0]
        reason=getattr(cand,"finish_reason",None)
        content=getattr(cand,"content",None)
        parts=getattr(content,"parts",None) or []
        if (getattr(reason,"value",reason)=="STOP" and not getattr(cand,"continuation_token",None)
                and getattr(content,"role",None)=="model" and 0<len(parts)<=8
                and all(type(getattr(p,"text",None)) is str and not getattr(p,"thought",False)
                        and not getattr(p,"function_call",None) and not getattr(p,"inline_data",None)
                        and not getattr(p,"file_data",None) and not getattr(p,"executable_code",None)
                        and not getattr(p,"code_execution_result",None) for p in parts)):
            try:
                answer=_strict_json("".join(p.text for p in parts))
            except (ValueError, ProviderFailure, RecursionError):
                pass
    return {"usage":usage,"review":answer}


def run_document_review(service, actor, args, catalog, *, model, thinking):
    owner=_owner(actor)
    if (not _exact(args,("operation","request_id","consent","candidates"))
            or args["operation"]!=OPERATION or args["consent"] is not True
            or not _atom(args["request_id"],REQUEST_ID)):
        raise Denied("invalid_input",400)
    payload,occupied=canonical_payload(args["candidates"],catalog)
    request_id=args["request_id"]
    now=int(service.wall())
    policy=service.policy()
    rate=policy.allowed(model,thinking,now)
    ledger=service.ledger
    if ledger is None or not callable(service.vendor_factory):
        raise Denied("disabled",503)
    deadline=service.monotonic()+policy.seconds
    def active():
        updated=service.policy()
        next_rate=updated.allowed(model,thinking,int(service.wall()))
        if updated!=policy or next_rate!=rate:
            raise Denied("policy_changed",503)
        if service.monotonic()>=deadline:
            raise Denied("time_budget",408)
    def result(status, reason=None, flags=()):
        return {"schema":REPLY,"status":status,"reason":reason,"flags":[
            {"opponent":(n-1)//6+1,"slot":(n-1)%6+1} for n in flags],
            "manual_available":True}
    active()
    ledger.start(owner,request_id,digest([OPERATION,model,thinking,payload]),now,
                 owner_slots=policy.owner_slots,global_slots=policy.global_slots,minute=policy.minute)
    try:
        active()
        ledger.reserve(owner,request_id,0,int(service.wall()),rate.reservation,policy.caps,lifetime_cap=policy.lifetime_cap)
        ledger.ensure_active(owner,request_id)
        try:
            method=getattr(service.vendor_factory(),"review_document")
            active()
            ledger.ensure_active(owner,request_id)
            reply=method(model=model,thinking=thinking,output_tokens=rate.output_tokens,
                         timeout_seconds=deadline-service.monotonic(),payload=payload)
        except Denied:
            raise
        except Exception:
            return result("partial","vendor_unavailable")
        charge=_usage(reply.get("usage") if type(reply) is dict else None,rate)
        if charge is None:
            return result("partial","usage_unavailable")
        actual,in_bounds=charge
        if not ledger.settle(owner,request_id,0,actual,in_policy=in_bounds):
            return result("partial","usage_limit")
        active()
        ledger.ensure_active(owner,request_id)
        review=reply.get("review")
        if not _exact(review,("review_slots",)):
            return result("partial","document_review_unverified")
        flags=review["review_slots"]
        if (type(flags) is not list or len(flags)>len(occupied)
                or any(type(n) is not int or n not in occupied for n in flags)
                or len(set(flags))!=len(flags)):
            return result("partial","document_review_unverified")
        return result("complete",flags=sorted(flags))
    except Denied as exc:
        return result("partial",exc.reason)
    finally:
        ledger.close(owner,request_id)
