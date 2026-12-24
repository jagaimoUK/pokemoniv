"""Stage/save commands for the private gateway; no route or worker launch here."""
import json,re,threading
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_gateway import decode
from private_read_gateway import _owner_only
from candidate_mutation import SAVE_OP,save_request
from snapshot_store import Invalid,MAX_JSON_BYTES

STAGE_OP='stage-dracoviz-public'
PUBLIC_URL=re.compile(r'https://www\.dracoviz\.gg/en/tournament/([0-9a-f]{12})\Z')

def _unique(pairs):
    value={}
    for k,v in pairs:
        if k in value:raise ValueError('duplicate key')
        value[k]=v
    return value

def _nonfinite(_):raise ValueError('non-finite')

def _worker_snapshot(output,native):
    # Worker IPC is separately bounded; never accept these bytes in an HTTP body.
    if type(output) is not bytes or not 0<len(output)<=MAX_JSON_BYTES:
        raise Denied('acquisition_invalid',502)
    try:value=json.loads(output.decode('utf-8'),object_pairs_hook=_unique,parse_constant=_nonfinite)
    except (ValueError,UnicodeError,RecursionError):raise Denied('acquisition_invalid',502) from None
    if type(value) is not dict or value.get('provider')!='dracoviz' or value.get('nativeTournamentId')!=native:
        raise Denied('acquisition_invalid',502)
    return value

class CandidateCommands:
    operations=(STAGE_OP,SAVE_OP)
    def __init__(self,pool,*,trusted_acquire):
        if not callable(trusted_acquire):raise TypeError('trusted worker callback required')
        self.pool=pool
        self._acquire=trusted_acquire
        self._slot=threading.BoundedSemaphore(1)
    def request(self,registry_factory,actor,raw):
        _owner_only(actor)
        args=decode(raw);op=args.get('operation')
        if op==SAVE_OP:
            return save_request(registry_factory(),self.pool,actor,raw)
        if op!=STAGE_OP or set(args)!={'operation','url'} or type(args['url']) is not str:
            raise Denied('invalid_input',400)
        match=PUBLIC_URL.fullmatch(args['url'])
        if match is None:raise Denied('invalid_input',400)
        if not self._slot.acquire(blocking=False):raise Denied('acquisition_busy',503)
        try:
            # Callback obtains only the validated URL; never the owner/actor/JWT/cookie.
            try:output=self._acquire(args['url'])
            except Exception:raise Denied('acquisition_unavailable',503) from None
            value=_worker_snapshot(output,match.group(1))
            try:return self.pool.stage(actor,value)
            except Invalid:raise Denied('acquisition_invalid',502) from None
        finally:self._slot.release()
