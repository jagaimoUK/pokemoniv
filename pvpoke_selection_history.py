"""Owner-scoped, append-only Great League selection snapshots."""
import json
import re

from pvpoke_app_catalog import legal_moves
from pvpoke_battle_service import _canonical_json, _integer, _items, _object
from pvpoke_ownership import Ownership, OwnershipConflict, _id, _now

ACTIONS = ('selection_save', 'selection_latest', 'selection_history', 'selection_pool', 'selection_versions')
FORM = r'[a-z0-9_\-]{1,100}'
IV = r'(?:[0-9]|1[0-5])/(?:[0-9]|1[0-5])/(?:[0-9]|1[0-5])'
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS selection_snapshots_v1 (
        revision INTEGER PRIMARY KEY,
        owner_scope TEXT NOT NULL, species_id TEXT NOT NULL,
        request_id TEXT NOT NULL, saved_at TEXT NOT NULL, body BLOB NOT NULL,
        UNIQUE (owner_scope, request_id)
    )""",
    """CREATE INDEX IF NOT EXISTS selection_latest_v1
       ON selection_snapshots_v1(owner_scope, species_id, revision DESC)""",
    """CREATE TABLE IF NOT EXISTS selection_instances_v1 (
        revision INTEGER NOT NULL, instance_id TEXT NOT NULL,
        PRIMARY KEY (revision, instance_id)
    ) WITHOUT ROWID""",
    """CREATE INDEX IF NOT EXISTS selection_history_v1
       ON selection_instances_v1(instance_id, revision DESC)""",
)


def _text(value, limit):
    if type(value) is not str or len(value) > limit:
        raise ValueError('Invalid selection text')
    return value


def _hash(value):
    if value is not None:
        _id(value, r'[0-9a-f]{64}')
    return value


def _species(value):
    return _id(value, FORM)


def _candidate(value):
    _object(value, 'selection candidate', ('ivs', 'role', 'moves', 'evidence'),
            ('instance_id', 'goal', 'owned_species_id', 'grade', 'nickname', 'nickname_options'))
    ivs = _id(value['ivs'], IV)
    if value['role'] not in ('important', 'alternative'):
        raise ValueError('Invalid selection role')
    raw_moves = _items(value['moves'], 'moves', 3, 3)
    moves = [_id(m, r'[A-Z0-9_]{1,100}') for m in raw_moves[:2]]
    # Empty third slot is a valid representation of a single charged move.
    # Catalog validation for *new* writes happens after exact replay detection.
    moves.append('' if raw_moves[2] == '' else _id(raw_moves[2], r'[A-Z0-9_]{1,100}'))
    evidence = [_text(item, 240) for item in _items(value['evidence'], 'evidence', 0, 3)]
    instance_id = value.get('instance_id')
    goal = _text(value.get('goal', ''), 400)
    if instance_id is not None:
        _id(instance_id)
    elif goal:
        raise ValueError('A goal requires a confirmed individual')
    row = dict(ivs=ivs, role=value['role'], moves=moves, evidence=evidence,
               instance_id=instance_id, goal=goal)
    if value.get('owned_species_id') is not None:
        row['owned_species_id'] = _species(value['owned_species_id'])
    if 'grade' in value:
        if value['grade'] not in ('', 'S', 'A'):
            raise ValueError('Invalid selection grade')
        row['grade'] = value['grade']
    if 'nickname' in value or 'nickname_options' in value:
        nick = value.get('nickname')
        flags = value.get('nickname_options')
        if type(nick) is not str or re.fullmatch(r'[A-Za-z0-9><=]{1,12}', nick) is None:
            raise ValueError('Invalid selection nickname')
        if re.search(r'anal|ass|bitch|cunt|dick|fuck|nazi|porn|sex|shit|slut',
                     re.sub(r'[^A-Za-z]', '', nick), re.I):
            raise ValueError('Invalid selection nickname')
        _object(flags, 'nickname options', ('grade', 'opponent'))
        if any(type(flag) is not bool for flag in flags.values()):
            raise ValueError('Invalid nickname options')
        row.update(nickname=nick, nickname_options=flags)
    return row


def _validate_new_moves(rows, species, species_catalog):
    if not rows:
        return
    entry = species_catalog.get(species) if isinstance(species_catalog, dict) else None
    fast_pool = entry.get('fastMoves') if isinstance(entry, dict) else None
    charged_pool = entry.get('chargedMoves') if isinstance(entry, dict) else None
    verified_pool = (isinstance(fast_pool, list) and isinstance(charged_pool, list)
                     and all(type(m) is str and re.fullmatch(r'[A-Z0-9_]{1,100}', m)
                             for m in fast_pool + charged_pool))
    for row in rows:
        moves = row['moves']
        _, charged, second = moves
        if charged == second:
            raise ValueError('Invalid duplicate selection moves')
        if second == '' and (not verified_pool or charged_pool != [charged]):
            raise ValueError('Invalid single charged selection moves')
        if species_catalog is not None and (not verified_pool or not legal_moves(moves, entry)):
            raise ValueError('Invalid selection moves for the evaluated form')


def _save(store, payload, species_ids, *, species_catalog=None):
    _object(payload, 'selection save',
            ('action', 'species_id', 'request_id', 'meta_sha256', 'calculation_version',
             'policy_version', 'candidates'),
            ('ranking_source_date', 'ranking_sha256', 'rules_digest', 'owned_species_id',
             'disguise_model', 'preserve_existing'))
    preserve = payload.get('preserve_existing', False)
    if type(preserve) is not bool:
        raise ValueError('Invalid existing selection preservation flag')
    species = _species(payload['species_id'])
    if species not in species_ids:
        raise ValueError('Unknown selection form')
    request_id = _id(payload['request_id'])
    rows = [_candidate(row) for row in _items(payload['candidates'], 'candidates', 0, 4096)]
    linked = [row for row in rows if row['instance_id'] is not None]
    if len({row['instance_id'] for row in linked}) != len(linked):
        raise ValueError('The same individual occurs more than once')
    raw_body = dict(
        species_id=species, league='great', cp_cap=1500,
        meta_sha256=_hash(payload['meta_sha256']),
        calculation_version=_hash(payload['calculation_version']),
        policy_version=_text(payload['policy_version'], 80), candidates=rows)
    if payload.get('ranking_source_date') is not None:
        raw_body['ranking_source_date'] = _text(payload['ranking_source_date'], 40)
    if payload.get('ranking_sha256') is not None:
        raw_body['ranking_sha256'] = _hash(payload['ranking_sha256'])
    if payload.get('rules_digest') is not None:
        raw_body['rules_digest'] = _hash(payload['rules_digest'])
    if payload.get('owned_species_id') is not None:
        owned_sid = _species(payload['owned_species_id'])
        if species_ids and owned_sid not in species_ids:
            raise ValueError('Unknown owned selection form')
        raw_body['owned_species_id'] = owned_sid
    if payload.get('disguise_model') is not None:
        raw_body['disguise_model'] = _text(payload['disguise_model'], 64)
    if preserve:
        raw_body['preserve_existing'] = True
    body = _canonical_json(raw_body)
    inventory = Ownership(store)
    with store._writer(critical=True) as db:
        for statement in SCHEMA:
            db.execute(statement)
        existing = db.execute(
            'SELECT revision, body FROM selection_snapshots_v1 WHERE owner_scope=? AND request_id=?',
            (store.owner_scope, request_id)).fetchone()
        if existing is not None:
            saved_body = json.loads(existing[1])
            saved_body.pop('protected_candidates', None)
            if _canonical_json(saved_body) != body:
                raise OwnershipConflict('Selection request ID already used')
            return {'revision': existing[0]}
        # Exact retries are reads of an already accepted snapshot, not new
        # approvals. A later catalog update must not break those retries.
        # Validate against the evaluated form, not the owned base form.
        _validate_new_moves(rows, species, species_catalog)
        for row in linked:
            record = inventory._instance(db, row['instance_id']) if inventory._exists(db) else None
            if record is None or record['state'] != 'confirmed_owned':
                raise ValueError('Select a confirmed individual from inventory')
            ivs = '/'.join(str(record['ivs'][name]) for name in ('attack', 'defense', 'hp'))
            if ivs != row['ivs']:
                raise ValueError('Selected individual IVs do not match the evaluation')
        if preserve:
            prior = _latest_row(db, store.owner_scope, species)
            older = json.loads(prior[2]) if prior is not None else {}
            def identity(row):
                return (('instance', row['instance_id']) if row['instance_id'] else
                        ('build', row['ivs'], row.get('owned_species_id'), tuple(row['moves'])))
            # Older not-current recommendations remain protected outside today's
            # recommendations. Do not add a new history evaluation for them.
            known = {identity(row) for row in rows}
            protected = []
            for row in (*older.get('candidates', ()), *older.get('protected_candidates', ())):
                key = identity(row)
                if key not in known:
                    known.add(key)
                    protected.append(row)
            if len(protected) > 4096:
                raise ValueError('Existing saved candidates exceed safe preservation capacity')
            raw_body['protected_candidates'] = protected
            body = _canonical_json(raw_body)
        cursor = db.execute(
            'INSERT INTO selection_snapshots_v1(owner_scope,species_id,request_id,saved_at,body) VALUES (?,?,?,?,?)',
            (store.owner_scope, species, request_id, _now(), body))
        revision = cursor.lastrowid
        db.executemany('INSERT INTO selection_instances_v1 VALUES (?,?)',
                       ((revision, row['instance_id']) for row in linked))
        return {'revision': revision}


def _latest_row(db, owner, species):
    return db.execute(
        """SELECT revision,saved_at,body FROM selection_snapshots_v1
           WHERE owner_scope=? AND species_id=? ORDER BY revision DESC LIMIT 1""",
        (owner, species)).fetchone()


def _annotate_freshness(entry, current_context):
    if current_context is None or entry is None:
        return entry
    from pvpoke_mega import evaluate_selection_freshness

    freshness = evaluate_selection_freshness(entry, current_context)
    entry['freshness'] = freshness
    entry['needs_reevaluation'] = freshness['needs_reevaluation']
    return entry


def _pool(db, owner, species_ids, current_context=None):
    snapshots = {}
    for species in species_ids:
        row = _latest_row(db, owner, species)
        if row is None:
            continue
        snapshot = json.loads(row[2])
        if (snapshot['species_id'], snapshot['league'], snapshot['cp_cap']) != (species, 'great', 1500):
            raise ValueError('Saved selection form or league differs')
        protected = snapshot.get('protected_candidates', ())
        candidates = [*snapshot['candidates'], *protected]
        entry = {
            'revision': row[0],
            'ivs': list(dict.fromkeys(candidate['ivs'] for candidate in candidates)),
            'links': [{key: candidate[key] for key in
                       ('ivs', 'instance_id', 'goal', 'nickname', 'nickname_options') if key in candidate}
                      for candidate in candidates if candidate['instance_id'] is not None],
        }
        if current_context is not None:
            from pvpoke_mega import evaluate_selection_freshness

            freshness = evaluate_selection_freshness(snapshot, current_context)
            if protected:
                freshness['needs_reevaluation'] = True
                freshness['reasons'] = [*freshness['reasons'], 'prior_protected_candidates']
            entry['freshness'] = freshness
            entry['needs_reevaluation'] = freshness['needs_reevaluation']
        snapshots[species] = entry
    return {'snapshots': snapshots}


def app_operation(store, payload, species_ids=(), *, current_context=None, species_catalog=None):
    action = payload['action']
    if action == 'selection_save':
        return _save(store, payload, species_ids, species_catalog=species_catalog)
    if action == 'selection_latest':
        _object(payload, 'latest selection', ('action', 'species_id'), ('revision',))
        key = _species(payload['species_id'])
        revision = _integer(payload['revision'], 'revision', 1, (1 << 63) - 1) if 'revision' in payload else None
    elif action == 'selection_versions':
        _object(payload, 'selection versions', ('action', 'species_id'), ('before',))
        key = _species(payload['species_id'])
        before = _integer(payload.get('before', (1 << 63) - 1), 'before', 1, (1 << 63) - 1)
    elif action == 'selection_pool':
        _object(payload, 'selection pool', ('action', 'species_ids'))
        keys = dict.fromkeys(_species(value) for value in _items(payload['species_ids'], 'forms', 1, 128))
    elif action == 'selection_history':
        _object(payload, 'individual evaluation history', ('action', 'instance_id'), ('before',))
        key = _id(payload['instance_id'])
        before = _integer(payload.get('before', (1 << 63) - 1), 'before', 1, (1 << 63) - 1)
    else:
        raise ValueError('Unknown selection operation')
    empty = {'selection_latest': {'snapshot': None}, 'selection_pool': {'snapshots': {}},
             'selection_history': {'items': [], 'next_before': None},
             'selection_versions': {'items': [], 'next_before': None}}[action]
    if not store.path.exists():
        return empty
    with store._reader() as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='selection_snapshots_v1'").fetchone():
            return empty
        if action == 'selection_pool':
            return _pool(db, store.owner_scope, keys, current_context=current_context)
        if action == 'selection_versions':
            rows = db.execute(
                """SELECT revision,saved_at FROM selection_snapshots_v1
                   WHERE owner_scope=? AND species_id=? AND revision<?
                   ORDER BY revision DESC LIMIT 11""", (store.owner_scope, key, before)).fetchall()
            items = [dict(revision=row[0], saved_at=row[1]) for row in rows[:10]]
            return {'items': items, 'next_before': items[-1]['revision'] if len(rows) > 10 else None}
        if action == 'selection_latest':
            row = (_latest_row(db, store.owner_scope, key) if revision is None else db.execute(
                """SELECT revision,saved_at,body FROM selection_snapshots_v1
                   WHERE owner_scope=? AND species_id=? AND revision=?""", (store.owner_scope, key, revision)).fetchone())
            snapshot = dict(revision=row[0], saved_at=row[1], **json.loads(row[2])) if row else None
            if snapshot is not None:
                _annotate_freshness(snapshot, current_context)
                if species_catalog is not None:
                    from pvpoke_mega import discover_reachable_forms

                    owned_sid = snapshot.get('owned_species_id') or snapshot['species_id']
                    snapshot['reachable_forms'] = discover_reachable_forms(
                        owned_sid,
                        species_catalog,
                        species_ids or list(species_catalog),
                        evaluated_species_id=snapshot['species_id'],
                    )
            return {'snapshot': snapshot}
        rows = db.execute(
            """SELECT s.revision,s.saved_at,s.body FROM selection_instances_v1 AS i
               JOIN selection_snapshots_v1 AS s USING(revision)
               WHERE i.instance_id=? AND s.owner_scope=? AND s.revision<?
               ORDER BY s.revision DESC LIMIT 21""", (key, store.owner_scope, before)).fetchall()
        items = []
        for revision, saved_at, body in rows[:20]:
            snapshot = json.loads(body)
            evaluation = next(c for c in snapshot.pop('candidates') if c['instance_id'] == key)
            snapshot.pop('protected_candidates', None)
            item = dict(revision=revision, saved_at=saved_at, **snapshot, evaluation=evaluation)
            _annotate_freshness(item, current_context)
            items.append(item)
        return {'items': items, 'next_before': items[-1]['revision'] if len(rows) > 20 else None}
