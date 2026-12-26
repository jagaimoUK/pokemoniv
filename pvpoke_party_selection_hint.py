"""Read-only overlap hints for one explicitly saved, current GL selection.

This module does not optimize, calculate battles, or perform any Party/GO action.
Inputs come from the authenticated server's trusted stores and active catalog,
never from an imported candidate list or client-provided owner/preset hashes.
"""
from contextlib import contextmanager
import json
import re
import sqlite3

from pvpoke_battle_store import APPLICATION_ID, SCHEMA_VERSION, SINGLE_OWNER
from pvpoke_mega import evaluate_selection_freshness, is_mega_form
from pvpoke_ownership import Ownership, OwnershipUnavailable, _id
from pvpoke_party_backend import MAX_PARTIES, PartyBuilder
from pvpoke_party_owned_build import _prepare
from pvpoke_selection_history import _latest_row

MAX_LINKS = 64


@contextmanager
def _read_without_recovery(path):
    # Allow neither implicit schema initialization nor fallback to writable
    # crash-journal recovery. A blocked or damaged store yields no hint.
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=0.25)
    try:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        yield db
    finally:
        db.close()


def _digest(text):
    return type(text) is str and re.fullmatch('[0-9a-f]{64}', text) is not None


def _current_snapshot(snapshot, sid, context):
    if (type(snapshot) is not dict or snapshot.get('species_id') != sid
            or snapshot.get('league') != 'great' or snapshot.get('cp_cap') != 1500
            or snapshot.get('owned_species_id', sid) != sid):
        return False
    for key in ('calculation_version', 'meta_sha256', 'rules_digest'):
        if not _digest(context.get(key)) or snapshot.get(key) != context[key]:
            return False
    for key in ('ranking_source_date', 'policy_version'):
        if not context.get(key) or snapshot.get(key) != context[key]:
            return False
    return evaluate_selection_freshness(snapshot, context)['fresh']


def _count_confirmed_links(db, inventory, snapshot, sid, catalog, species, cpms, engine):
    # Do not look at protected_candidates from prior evaluations. Use only
    # explicitly attached instance IDs in the fresh saved result.
    links = {}
    for row in snapshot.get('candidates', ()):
        if (type(row) is not dict or row.get('instance_id') is None
                or row.get('owned_species_id', sid) != sid
                or row.get('role') not in ('important', 'alternative')):
            continue
        instance_id = _id(row['instance_id'])
        if instance_id in links or len(links) >= MAX_LINKS:
            return None
        links[instance_id] = row
    confirmed = {}
    for instance_id, row in links.items():
        observed = inventory._instance(db, instance_id)
        if (not observed or observed.get('state') != 'confirmed_owned'
                or observed.get('species_id') != sid):
            continue
        candidate, _ = _prepare(observed, catalog, species, cpms, engine)
        if candidate is None:
            continue
        card, _, _ = candidate
        if row.get('ivs') != '/'.join(str(card[x]) for x in ('atk', 'def', 'hp')):
            continue
        moves = row.get('moves')
        # A recorded hypothetical/evolved moveset is not evidence for the
        # actual present set. The order of charged moves isn't identity.
        if (type(moves) is not list or len(moves) != 3
                or not all(type(move) is str for move in moves)
                or moves[0] != card['fast']
                or sorted(moves[1:]) != sorted([card['charged1'], card['charged2']])):
            continue
        confirmed[instance_id] = observed
    return confirmed


def _party_slots(party_path, sid, meta_sha, current_presets, confirmed=None):
    hits = []
    with _read_without_recovery(party_path) as db:
        # Match the existing owner-only legacy Party storage model. No client
        # selector for a different owner, nor a new read/write migration.
        scope = PartyBuilder._legacy_scope(db, 'parties')
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='practice_party_owners' AND type='table'").fetchone():
            scope += " AND id NOT IN (SELECT party_id FROM practice_party_owners)"
        rows = db.execute(
            f"""SELECT id, revision, CASE WHEN length(content)<=100000 THEN content END
                FROM parties WHERE {scope} ORDER BY updated DESC,id LIMIT ?""",
            (MAX_PARTIES+1,)).fetchall()
        if len(rows) > MAX_PARTIES:
            return None
        for party_id, revision, content in rows:
            if type(party_id) is not str or type(revision) is not int or revision <= 0 or not content:
                continue
            try:
                party = json.loads(content)
            except (ValueError, TypeError):
                continue
            if (type(party) is not dict or party.get('ruleset') != 'cp1500-lv50'
                    or party.get('mega_rules') is not None):
                continue
            preset = party.get('meta_preset_id')
            if (type(preset) is not str or party.get('meta_sha256') != meta_sha
                    or current_presets.get(preset) != meta_sha):
                continue
            members = party.get('members')
            if type(members) is not list or not 1 <= len(members) <= 6:
                continue
            slots = [i for i, member in enumerate(members)
                     if type(member) is dict and member.get('species') == sid]
            if slots:
                hit={'party_id': party_id, 'party_revision': revision, 'slots': slots}
                if confirmed and db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='party_instance_bindings_v1'").fetchone():
                    binding=db.execute("SELECT links FROM party_instance_bindings_v1 WHERE party_id=? AND party_revision=?",(party_id,revision)).fetchone()
                    if binding:
                        from pvpoke_party_instance_binding import member_matches
                        evidence=json.loads(binding[0])
                        links=evidence if isinstance(evidence,list) else evidence['slots']
                        exact=[]
                        for idx in slots:
                            link=links[idx] if idx<len(links) else None
                            if not link:
                                continue
                            observed=confirmed.get(link['instance_id'])
                            if member_matches(members[idx],observed,link['current_cp']) and observed['revision']==link['revision']:
                                exact.append(idx)
                        if exact:
                            hit['same_verified_slots']=exact
                hits.append(hit)
    return hits


def latest_selection_hints(*, store, party_path, species_id, selection_revision,
                           current_context, current_presets, catalog, species, cpms, engine):
    """Return bounded overlap facts, not proof of slot identity or improvement.

    Recompute (don't apply) on version/ledger/Party revision change. The two
    databases have distinct snapshots; holding both does not cross-lock them.
    No actual instance ID, IV, move, party name, saved evidence or raw record
    goes in the result. A valid hint only identifies where comparing may help.
    """
    def result(status, **values):
        return {'status': status, 'affected_parties': [], **values}
    if (store.owner_scope != SINGLE_OWNER or type(selection_revision) is not int
            or selection_revision <= 0 or type(species_id) is not str
            or species_id not in species or species_id not in catalog
            or is_mega_form(species_id) or species_id.startswith('minior')):
        return result('unsupported_context')
    try:
        with _read_without_recovery(store.path) as db:
            if store._version(db) != (APPLICATION_ID, SCHEMA_VERSION):
                return result('evidence_unavailable')
            latest = _latest_row(db, store.owner_scope, species_id)
            if latest is None or latest[0] != selection_revision:
                return result('not_latest')
            snapshot = json.loads(latest[2])
            if not _current_snapshot(snapshot, species_id, current_context):
                return result('unverified_or_stale')
            inventory = Ownership(store, species_ids=catalog)
            if not inventory._exists(db):
                return result('no_confirmed_links')
            confirmed = _count_confirmed_links(db, inventory, snapshot, species_id, catalog, species, cpms, engine)
            if confirmed is None:
                return result('link_scope_unverified')
            if not confirmed:
                return result('no_confirmed_links')
            ledger_revision = inventory._revision(db)
            meta_sha = snapshot['meta_sha256']
        hits = _party_slots(party_path, species_id, meta_sha, current_presets, confirmed)
        if hits is None:
            return result('party_scope_unverified')
        if not hits:
            return result('no_matching_current_parties')
        return result('overlap_only', affected_parties=hits, confirmed_candidates=len(confirmed),
                      selection_revision=selection_revision, ledger_revision=ledger_revision)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, OwnershipUnavailable):
        return result('evidence_unavailable')
