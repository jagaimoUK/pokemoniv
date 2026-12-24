"""Owner-scoped, explicit candidate save. No HTTP route or provider fetch."""
from contextlib import closing
from dataclasses import dataclass
import hashlib,json,re,secrets,sqlite3,threading,time
from pvpoke_tournament_budget import Denied
from private_read_gateway import _owner_only,_read_db,MAX_RESPONSE,SAFE_ID
from registry_binding import _RegistryStore
from snapshot_store import SnapshotStore,Invalid,canonical_snapshot,MAX_PLAYERS
from snapshot_summary import summarize_view
REF=re.compile(r'[0-9a-f]{64}\Z')
MAX_CANDIDATES=8
MAX_BYTES=24*1024*1024
TTL=300
MAX_RECEIPTS_PER_OWNER=4096
RECEIPTS='dracoviz_candidate_receipts_v1'
OWN='dracoviz_own_selections_v1'

@dataclass(frozen=True)
class _Candidate:
    owner:str
    payload:bytes
    digest:str
    deadline:float

class CandidatePool:
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self._rows={}
        self._lock=threading.Lock()
    def _purge(self,now):
        for ref,entry in list(self._rows.items()):
            if entry.deadline<=now:del self._rows[ref]
    @staticmethod
    def _key(ref):
        if type(ref) is not str or not REF.fullmatch(ref):raise Denied('invalid_input',400)
        return hashlib.sha256(ref.encode('ascii')).hexdigest()
    def stage(self,actor,worker_snapshot):
        owner=_owner_only(actor)
        raw,payload=canonical_snapshot(worker_snapshot)
        players=[dict(p,participantToken=None,reviewedRosterToken=None) for p in raw['players']]
        view=summarize_view(dict(snapshot_id=None,raw=raw,participants=players,imported_at=None,observed_at=None))
        ref=secrets.token_hex(32);key=self._key(ref)
        result=dict(view,candidate_ref=ref,own_participant_index=None)
        _bounded(result)
        with self._lock:
            now=self.clock();self._purge(now)
            if (len(self._rows)>=MAX_CANDIDATES or sum(len(e.payload) for e in self._rows.values())+len(payload)>MAX_BYTES or key in self._rows):
                raise Denied('candidate_pool_busy',503)
            self._rows[key]=_Candidate(owner,payload,hashlib.sha256(payload).hexdigest(),now+TTL)
        return result
    def lookup(self,owner,key):
        with self._lock:
            self._purge(self.clock())
            e=self._rows.get(key)
            return e if e is not None and e.owner==owner else None
    def discard(self,owner,key):
        with self._lock:
            e=self._rows.get(key)
            if e is not None and e.owner==owner:del self._rows[key]

def _bounded(result):
    if len(json.dumps(result,ensure_ascii=False).encode('utf-8'))>MAX_RESPONSE:
        raise Denied('snapshot_response_too_large',413)
    return result

def _table(db,name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None

def current_own_index(db,owner,view):
    """Only a user-confirmed participant of this exact reviewed saved version."""
    if not _table(db,OWN):return None
    row=db.execute('SELECT participant_index,participant_token,reviewed_token FROM '+OWN+' WHERE owner=? AND snapshot_id=?',(owner,view['snapshot_id'])).fetchone()
    if row is None:return None
    i,pt,rt=row;ps=view['participants']
    if type(i) is not int or not 0<=i<len(ps):return None
    p=ps[i]
    if len(p['slots'])!=6 or pt!=p['participantToken'] or rt!=p['reviewedRosterToken']:return None
    return i

def _result(db,owner,sid,duplicate,replay):
    if type(sid) is not int or not 1<=sid<=SAFE_ID:raise Denied('snapshot_unavailable',503)
    view=SnapshotStore._read_snapshot_in_transaction(db,owner,sid)
    return _bounded(dict(summarize_view(view),own_participant_index=current_own_index(db,owner,view),duplicate=duplicate,replay=replay))

def _receipt(db,owner,key,own):
    if not _table(db,RECEIPTS):return None
    row=db.execute('SELECT snapshot_id,native_event,snapshot_digest,requested_own,duplicate_source FROM '+RECEIPTS+' WHERE owner=? AND ref_hash=?',(owner,key)).fetchone()
    if row is None:return None
    sid,event,digest,requested,dup=row
    if requested!=own:raise Denied('candidate_replay_conflict',409)
    raw,_=SnapshotStore._load(db,owner,sid)
    _,encoded=canonical_snapshot(raw)
    if raw['nativeTournamentId']!=event or hashlib.sha256(encoded).hexdigest()!=digest or type(dup) is not int or dup not in (0,1):
        raise Denied('snapshot_unavailable',503)
    return _result(db,owner,sid,bool(dup),True)

def _confirm_own(db,owner,raw,view,i):
    if i is None:return
    source=raw['players'];ps=view['participants']
    if not 0<=i<len(source) or len(source[i]['slots'])!=6:
        raise Denied('candidate_own_unavailable',422)
    if sum(p['name']==source[i]['name'] and p['slots']==source[i]['slots'] for p in source)!=1:
        raise Denied('candidate_own_ambiguous',422)
    p=ps[i]
    if p['name']!=source[i]['name'] or p['slots']!=source[i]['slots'] or p.get('rosterSourceIndex',i)!=i:
        raise Denied('candidate_own_stale',409)
    key=(owner,view['snapshot_id'])
    confirmed=(i,p['participantToken'],p['reviewedRosterToken'])
    prior=db.execute('SELECT participant_index,participant_token,reviewed_token FROM '+OWN+' WHERE owner=? AND snapshot_id=?',key).fetchone()
    if prior is not None:
        if prior!=confirmed:raise Denied('candidate_own_conflict',409)
        return
    db.execute('INSERT INTO '+OWN+' VALUES(?,?,?,?,?)',(*key,*confirmed))

def save_candidate(registry,pool,actor,ref,*,own_participant_index):
    owner=_owner_only(actor)
    key=pool._key(ref)
    own=own_participant_index
    if own is not None and (type(own) is not int or not 0<=own<MAX_PLAYERS):
        raise Denied('invalid_input',400)
    entry=pool.lookup(owner,key)
    try:
        if entry is None:
            with _read_db(registry) as db:
                result=_receipt(db,owner,key,own) if db is not None else None
            if result is None:raise Denied('candidate_not_found',404)
            return result
        store=_RegistryStore(registry)
        with closing(store._db()) as db,db:
            db.executescript('''CREATE TABLE IF NOT EXISTS dracoviz_candidate_receipts_v1(
                owner TEXT NOT NULL,ref_hash TEXT NOT NULL,snapshot_id INTEGER NOT NULL,
                native_event TEXT NOT NULL,snapshot_digest TEXT NOT NULL,requested_own INTEGER,
                duplicate_source INTEGER NOT NULL CHECK(duplicate_source IN (0,1)),PRIMARY KEY(owner,ref_hash),
                FOREIGN KEY(owner,snapshot_id) REFERENCES dracoviz_snapshots_v1(owner,id));
              CREATE TABLE IF NOT EXISTS dracoviz_own_selections_v1(
                owner TEXT NOT NULL,snapshot_id INTEGER NOT NULL,participant_index INTEGER NOT NULL,
                participant_token TEXT NOT NULL,reviewed_token TEXT NOT NULL,PRIMARY KEY(owner,snapshot_id),
                FOREIGN KEY(owner,snapshot_id) REFERENCES dracoviz_snapshots_v1(owner,id));''')
            db.execute('BEGIN IMMEDIATE')
            result=_receipt(db,owner,key,own)
            if result is None:
                if entry.deadline<=pool.clock():raise Denied('candidate_not_found',404)
                if db.execute('SELECT count(*) FROM '+RECEIPTS+' WHERE owner=?',(owner,)).fetchone()[0]>=MAX_RECEIPTS_PER_OWNER:
                    raise Denied('candidate_receipts_full',503)
                raw,encoded=canonical_snapshot(json.loads(entry.payload))
                if encoded!=entry.payload or hashlib.sha256(encoded).hexdigest()!=entry.digest:
                    raise Denied('candidate_invalid',503)
                saved=SnapshotStore._insert_canonical_in_transaction(db,owner,raw,encoded)
                sid=saved['snapshot_id']
                view=SnapshotStore._read_snapshot_in_transaction(db,owner,sid)
                _confirm_own(db,owner,raw,view,own)
                db.execute('INSERT INTO '+RECEIPTS+' VALUES(?,?,?,?,?,?,?)',(owner,key,sid,raw['nativeTournamentId'],entry.digest,own,int(saved['duplicate'])))
                result=_result(db,owner,sid,saved['duplicate'],False)
        pool.discard(owner,key)
        return result
    except (Invalid,sqlite3.Error,OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        if isinstance(exc,Denied):raise
        raise Denied('snapshot_unavailable',503) from None

SAVE_OP='save-dracoviz-candidate'
def save_request(registry,pool,actor,raw):
    from pvpoke_tournament_gateway import decode
    _owner_only(actor)
    args=decode(raw)
    if set(args)!={'operation','candidate_ref','own_participant_index'} or args.get('operation')!=SAVE_OP:
        raise Denied('invalid_input',400)
    return save_candidate(registry,pool,actor,args['candidate_ref'],own_participant_index=args['own_participant_index'])
