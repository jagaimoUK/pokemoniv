"""Shared private flashcards protocol; the enclosing HTTP handler authenticates Web."""
import hashlib
import hmac

from pvpoke_flashcards_sync_pairing import FlashcardsPairing, OWNER, matches
from pvpoke_flashcards_sync_store import FlashcardsSyncStore, FlashcardsSyncError

WEB_PATH = "/app-api/flashcards-progress-web"
DEVICE_PATH = "/app-api/flashcards-progress-device"
ROUTES = (WEB_PATH, DEVICE_PATH)


def scope_for(owner, key):
    return hmac.new(key.encode("utf-8"), ("flashcard-study-scope-v1:" + owner).encode("utf-8"),
                    hashlib.sha256).hexdigest()


def handle(path, body, *, storage, scope_key, web_owner=None, bearer=None):
    if type(body) is not dict:
        raise FlashcardsSyncError("invalid_flashcards_sync", 400)
    op = body.get("op")
    store = FlashcardsSyncStore(storage)
    links = FlashcardsPairing(store)
    if path == WEB_PATH:
        if not matches(OWNER, web_owner):
            raise FlashcardsSyncError("flashcards_sync_owner_required", 401)
        owner = web_owner
        if body == {"op": "pair"}:
            return links.issue(owner)
        if body == {"op": "list"}:
            return {"scope":scope_for(owner,scope_key),"connections":links.links(owner)}
        if set(body) == {"op","id"} and op == "revoke":
            return {"revoked":links.revoke(owner,body["id"])}
    elif path == DEVICE_PATH:
        if set(body) == {"op","code"} and op == "redeem":
            link = links.redeem(body["code"])
            if link:
                linked_owner, response = link
                return {**response,"scope":scope_for(linked_owner,scope_key)}
            raise FlashcardsSyncError("flashcards_sync_pairing_required", 401)
        owner = links.owner(bearer)
        if not owner:
            raise FlashcardsSyncError("flashcards_sync_pairing_required", 401)
    else:
        raise FlashcardsSyncError("flashcards_sync_unknown_route", 404)
    if set(body) == {"op","scope","since","changes"} and op == "sync":
        scope = body["scope"]
        if (not isinstance(scope,str) or len(scope)!=64 or not scope.isascii()
                or not hmac.compare_digest(scope,scope_for(owner,scope_key))):
            raise FlashcardsSyncError("flashcards_sync_scope_mismatch",409)
        return store.sync(owner,{"since":body["since"],"changes":body["changes"]})
    raise FlashcardsSyncError("invalid_flashcards_sync", 400)
