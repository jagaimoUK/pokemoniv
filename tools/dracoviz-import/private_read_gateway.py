"""Private read transport candidate; no production route is registered here."""
from contextlib import closing, contextmanager
import json, re, sqlite3
from pathlib import Path
from pvpoke_tournament_ai import _owner, server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_gateway import BODY_LIMIT, decode
from snapshot_store import SnapshotStore, Invalid, MAX_JSON_BYTES
from snapshot_summary import summarize_view
from reviewed_preview import OP as PREVIEW_OP, preview_request, validate_preview_args

PATH='/app-api/dracoviz-preview'
LIST='list-dracoviz-saved'
READ='read-dracoviz-saved'
MAX_PAGE=8
MAX_SCAN=12*1024*1024
MAX_RESPONSE=8*1024*1024
SAFE_ID=2**53-1

def _owner_only(actor):
    owner=_owner(actor)
    if owner==_owner(server_actor(private_root_key=True)):
        raise Denied('admin_required',403)
    return owner

def _id(value):
    if type(value) is not int or not 1<=value<=SAFE_ID:
        raise Denied('invalid_input',400)
    return value

@contextmanager
def _read_db(registry):
    path=registry.history.path
    if not isinstance(path,Path) or not path.is_absolute() or path.is_symlink():
        raise Denied('snapshot_unavailable',503)
    if not path.is_file():
        yield None
        return
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=2)) as db,db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dracoviz_snapshots_v1'").fetchone():
            yield None
        else:yield db

def _list_args(args):
    if not {'operation'}<=set(args)<={'operation','page_size','before_snapshot_id'} or args.get('operation')!=LIST:
        raise Denied('invalid_input',400)
    limit=args.get('page_size',MAX_PAGE)
    if type(limit) is not int or not 1<=limit<=MAX_PAGE:
        raise Denied('invalid_input',400)
    before=args.get('before_snapshot_id')
    if before is not None:_id(before)
    return limit,before

def list_saved(registry,actor,args):
    owner=_owner_only(actor)
    limit,before=_list_args(args)
    entries=[]; scanned=0; more=False
    with _read_db(registry) as db:
        if db is None:return {'entries':[],'next_before':None}
        rows=db.execute('''SELECT id,length(CAST(payload AS BLOB)) FROM dracoviz_snapshots_v1
          WHERE owner=? AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT ?''',(owner,before,before,limit+1)).fetchall()
        for sid,size in rows:
            if len(entries)>=limit:more=True;break
            if type(size) is not int or not 1<=size<=MAX_JSON_BYTES or not 1<=sid<=SAFE_ID:
                raise Denied('snapshot_unavailable',503)
            if scanned+size>MAX_SCAN:more=True;break
            raw,imported=SnapshotStore._load(db,owner,sid)
            scanned+=size
            entries.append({'snapshot_id':sid,'title':raw['title'],'provider':'dracoviz',
                'nativeTournamentId':raw['nativeTournamentId'],'declaredPlayers':raw['declaredPlayers'],
                'completeRosters':sum(len(p['slots'])==6 for p in raw['players']),'imported_at':imported})
    return {'entries':entries,'next_before':entries[-1]['snapshot_id'] if more else None}

def _read_args(args):
    if set(args)!={'operation','snapshot_id'} or args.get('operation')!=READ:
        raise Denied('invalid_input',400)
    return _id(args['snapshot_id'])

def read_saved(registry,actor,args):
    owner=_owner_only(actor)
    sid=_read_args(args)
    with _read_db(registry) as db:
        if db is None:raise Denied('snapshot_not_found',404)
        from candidate_mutation import current_own_index
        view=SnapshotStore._read_snapshot_in_transaction(db,owner,sid)
        result=summarize_view(view)
        result['own_participant_index']=current_own_index(db,owner,view)
        return result

def request(registry_factory,actor,raw,*,catalog_factory,mutation_service=None):
    _owner_only(actor)
    args=decode(raw);op=args.get('operation')
    try:
        if op==LIST:
            _list_args(args)
            result=list_saved(registry_factory(),actor,args)
        elif op==READ:
            _read_args(args)
            result=read_saved(registry_factory(),actor,args)
        elif op==PREVIEW_OP:
            validate_preview_args(args)
            result=preview_request(registry_factory(),actor,raw,catalog=catalog_factory())
        elif mutation_service is not None and type(op) is str and op in mutation_service.operations:
            result=mutation_service.request(registry_factory,actor,raw)
        else:raise Denied('invalid_input',400)
        if len(json.dumps(result,ensure_ascii=False).encode('utf-8'))>MAX_RESPONSE:
            raise Denied('snapshot_response_too_large',413)
        return result
    except Invalid as exc:
        if str(exc)=='snapshot not found':raise Denied('snapshot_not_found',404) from None
        raise Denied('snapshot_unavailable',503) from None
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError,IndexError,AttributeError) as exc:
        if isinstance(exc,Denied):raise
        raise Denied('snapshot_unavailable',503) from None

def handle(handler,*,enabled=False,origin,oauth_enabled,allowed_subject,verify_oauth,is_root_bearer,slots,registry_factory,catalog_factory,mutations_enabled=False,mutation_service=None):
    """Exact handler boundary, disabled unless a caller explicitly enables it."""
    if enabled is not True or handler.path!=PATH or handler.command!='POST':
        return handler.respond(404,{'error':'Not found'})
    h=handler.headers
    if h.get_all('Transfer-Encoding',[]) or h.get_all('Content-Encoding',[]) or len(h.get_all('Content-Length',[]))!=1:
        return handler.respond(400,{'error':'invalid_input'})
    if h.get_all('Origin',[])!=[origin]:return handler.respond(403,{'error':'origin_not_allowed'})
    ct=h.get_all('Content-Type',[])
    if len(ct)!=1 or ct[0].split(';',1)[0].strip().lower()!='application/json':
        return handler.respond(415,{'error':'content_type'})
    length=h.get('Content-Length','')
    if not re.fullmatch(r'[0-9]{1,5}',length):return handler.respond(400,{'error':'invalid_input'})
    size=int(length)
    if not 0<size<=BODY_LIMIT:return handler.respond(413,{'error':'invalid_input'})
    auth=h.get_all('Authorization',[])
    if not handler.rate_allowed('dracoviz-preview-admission',180,60):return
    if (oauth_enabled is not True or type(allowed_subject) is not str or not allowed_subject or len(auth)!=1
        or not auth[0].startswith('Bearer ') or len(auth[0])>4096 or not auth[0].isascii() or is_root_bearer(auth[0])):
        return handler.unauthorized()
    try:outcome=verify_oauth(auth[0])
    except Exception:return handler.respond(503,{'error':'authentication_unavailable'})
    if outcome=='rate_limited':return handler.send_rate_limited()
    if outcome=='unavailable':return handler.respond(503,{'error':'authentication_unavailable'})
    if outcome!='ok':return handler.unauthorized()
    actor=server_actor(verified_subject=allowed_subject,authorized_admin_subject=allowed_subject)
    if actor is None:return handler.unauthorized()
    if not handler.rate_allowed('owner-entry',300,60) or not handler.rate_allowed('dracoviz-preview-entry',18,60):return
    if not slots.acquire(blocking=False):return handler.respond(503,{'error':'preview_busy'})
    try:
        raw=handler.read_body(size)
        if len(raw)!=size:return handler.respond(400,{'error':'invalid_input'})
        response=request(registry_factory,actor,raw,catalog_factory=catalog_factory,
            mutation_service=mutation_service if mutations_enabled is True else None)
        return handler.respond(200,response)
    except Denied as exc:return handler.respond(exc.status,{'error':exc.reason})
    except (ValueError,TimeoutError):return handler.respond(400,{'error':'invalid_input'})
    except Exception:return handler.respond(503,{'error':'preview_unavailable'})
    finally:slots.release()
