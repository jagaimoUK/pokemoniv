"""Local browser fixture: real app gateway + worker + bundled engine, no external API."""
import json
import hashlib
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
NATIVE = os.environ.get("PARTY_TEST_NATIVE_BATTLE") == "1"
SPECTATOR_E2E = os.environ.get("PARTY_TEST_SPECTATOR_E2E") == "1"
sys.path.insert(0, str(ROOT))
os.environ['PVP_ENGINE'] = 'direct'
os.environ['PVP_API_KEY'] = 'fixture-' + 'x'*32
import pvpoke_batch_v2 as engine
import pvpoke_tactical_history as history
import pvpoke_mcp_remote as gateway
from pvpoke_party_backend import PartyBuilder, owned_candidates_for_party
from pvpoke_battle_store import BattleStore
from pvpoke_app_access import BrowserLogin
from pvpoke_auth_store import CredentialStore
from pvpoke_ownership import Ownership
import pvpoke_meta_live as meta_live
import pvpoke_meta_presets as meta_presets

if os.name == "nt" and os.environ.get("PARTY_TEST_WINDOWS_WORK"):
    # Use a fresh subdirectory of the browser harness's temporary profile.
    workspace = None
    work = Path(os.environ["PARTY_TEST_WINDOWS_WORK"])
    work.mkdir()
else:
    workspace = tempfile.TemporaryDirectory()
    work = Path(workspace.name)
# Keep test login cookies in a writable, disposable fixture database.
gateway.BROWSER_LOGIN = BrowserLogin(gateway.API_KEY, store=CredentialStore(work / "auth.sqlite3"))
approved = os.environ.get("TASK34_APPROVED_DATA_DIR") if NATIVE else None
if SPECTATOR_E2E and approved and (Path(approved)/"portraits").is_dir():
    gateway.PARTY_PORTRAITS = Path(approved)/"portraits"
approved_bytes = (Path(approved)/"gamemaster.json").read_bytes() if approved else None
if SPECTATOR_E2E and not approved_bytes:
    raise ValueError("Spectator E2E requires pinned approved data and Native worker")
if approved_bytes is not None:
    from pvpoke_data_snapshot import FILES
    if hashlib.sha256(approved_bytes).hexdigest()!=FILES["gamemaster.json"][1]:
        raise ValueError("Fixture requires exact approved GameMaster")
gm = json.loads(approved_bytes) if approved_bytes is not None else json.loads((ROOT/'tests/fixtures/strategy_gamemaster.json').read_text())
from copy import deepcopy
if not approved and os.environ.get("PARTY_TEST_CP_EVIDENCE") == "1":
    gm["pokemon"].extend(json.loads((ROOT/"tests/fixtures/cramorant_snapshot.json").read_bytes())["pokemon"])
single_charge = os.environ.get('PARTY_TEST_SINGLE_CHARGED') == '1'
if single_charge:
    mono = json.loads((ROOT / 'tests/fixtures/strategy_pyukumuku.json').read_bytes())
    if approved:
        assert next(p for p in gm['pokemon'] if p['speciesId'] == 'pyukumuku') == mono['pokemon']
    else:
        gm['pokemon'].append(mono['pokemon'])
        gm["moves"].append(mono["extra_move"])
if NATIVE and not approved:
    shadow = deepcopy(next(row for row in gm['pokemon'] if row['speciesId']=='quagsire'))
    shadow.update(speciesId='quagsire_shadow',speciesName='Synthetic Shadow Quagsire',tags=['shadow'])
    gm['pokemon'].append(shadow)
if os.environ.get('PARTY_TEST_QUALITY_LOW_CP') == '1':
    prototype = deepcopy(next(p for p in gm['pokemon'] if p['speciesId']=='quagsire'))
    prototype.update(speciesId='wooper',speciesName='Synthetic Wooper',dex=194,
                     family={'id':'FAMILY_WOOPER','evolutions':['quagsire']})
    gm['pokemon'].append(prototype)
# Opt-in synthetic form used only by the isolated 6-member browser contract test.
# Never modify the on-disk bundled GameMaster or production catalog.
if os.environ.get('PARTY_TEST_SYNTHETIC_MEGA') == '1':
    from copy import deepcopy
    prototype = next(p for p in gm['pokemon'] if p['speciesId'] == 'quagsire')
    mega = deepcopy(prototype)
    mega.update(speciesId='quagsire_mega', speciesName='Synthetic Mega Quagsire',
                tags=['mega'])
    gm['pokemon'].append(mega)
(work/'gamemaster.json').write_bytes(approved_bytes if approved_bytes is not None else json.dumps(gm).encode('utf-8'))
js_path = (Path(approved)/"Pokemon.js") if approved else (ROOT/'vendor/pvpoke/src/js/pokemon/Pokemon.js')
if approved and hashlib.sha256(js_path.read_bytes()).hexdigest()!=FILES["Pokemon.js"][1]:
    raise ValueError("Fixture requires exact approved CPM")
js = js_path.read_text()
(work/'Pokemon.js').write_text(js)
if NATIVE and not approved and os.environ.get("PARTY_TEST_B05_SELECTED") == "1":
    # This fixture can add a synthetic Shadow variant. Pin only its disposable data here.
    import pvpoke_tactical_b05 as b05
    fixture_checksum = hashlib.sha256((work / "gamemaster.json").read_bytes()).hexdigest()
    b05.snapshot_metadata = lambda: {"files": {"gamemaster.json": {"sha256": fixture_checksum}}}

engine.DATA = work
cpms = [float(x) for x in re.search(r'var\s+cpms\s*=\s*\[([^\]]+)\]',js,re.S)[1].split(',') if x.strip()]
species = {p['speciesId']:p for p in gm['pokemon']}
catalog = {sid:{'dex':p.get('dex'),'name':p['speciesName'],'fastMoves':p['fastMoves'],'chargedMoves':p['chargedMoves'],'tags':p.get('tags',[]),'types':p.get('types',[]),'extraChargedMoves':p.get('extraChargedMoves',[])} for sid,p in species.items()}
from pvpoke_app_catalog import enrich_catalog
from pvpoke_flashcards import public_catalog
enrich_catalog(catalog, species)
party = PartyBuilder(work)
OWNED_BUILD = os.environ.get('PARTY_TEST_OWNED_BUILD') == '1'
if OWNED_BUILD:
    os.environ['PVP_ARCHIVE_DIR'] = str(work)
battle_store = BattleStore.from_volume() if OWNED_BUILD else BattleStore(work / 'battle_analysis.sqlite3')
ownership = Ownership(battle_store, species_ids=species)
if os.environ.get('PARTY_TEST_INSTANCE_BINDING') == '1':
    for ident in ('copy-a','copy-b','defer','prior'):
        ownership.confirm('event-'+ident,ident,expected_revision=0,state='confirmed_owned',register_if_missing=True,
            observation={'species_id':'azumarill','ivs':{'attack':0,'defense':15,'hp':15},'current_cp':1499,
            'current_moves':{'fast':'BUBBLE','charged':['ICE_BEAM','PLAY_ROUGH']}})
if os.environ.get('PARTY_TEST_OWNED_SYNC') == '1':
    ownership.confirm(
        'ev-fix-1', 'inst-fix-azu', expected_revision=0, state='confirmed_owned',
        observation={'species_id': 'azumarill', 'ivs': {'attack': 0, 'defense': 15, 'hp': 15},
                     'current_cp': 1499, 'current_level': 45.5,
                     'current_moves': {'fast': 'BUBBLE', 'charged': ['ICE_BEAM', 'PLAY_ROUGH']}},
        register_if_missing=True,
    )
    ownership.confirm(
        'ev-fix-2', 'inst-fix-sabmega', expected_revision=0, state='confirmed_owned',
        observation={'species_id': 'sableye_mega', 'ivs': {'attack': 15, 'defense': 15, 'hp': 15},
                     'current_cp': 1498, 'current_level': 27.0,
                     'current_moves': {'fast': 'SHADOW_CLAW', 'charged': ['FOUL_PLAY', 'POWER_GEM']},
                     'mega_level': 3},
        register_if_missing=True,
    )
fixture_rows = json.loads((ROOT/'tests/fixtures/strategy_rows.json').read_text())
if single_charge:
    fixture_rows[1] = mono['member']
if OWNED_BUILD:
    from pvpoke_mega import compute_cp
    for i,row in enumerate(fixture_rows[:6]):
        ivs={'attack':row['atk'],'defense':row['def'],'hp':row['hp']}
        level=row['level']
        cp=compute_cp(species[row['species']]['baseStats'],ivs,level,cpms)
        ownership.confirm('fixture-build-event-'+str(i),'fixture-build-instance-'+str(i),
             expected_revision=0,state='confirmed_owned',register_if_missing=True,
             observation={'species_id':row['species'],'ivs':ivs,'current_level':level,'current_cp':cp,
                          'current_moves':{'fast':row['fast'],'charged':list(filter(None, [row['charged1'],row['charged2']]))}})
    if os.environ.get('PARTY_TEST_QUALITY_LOW_CP') == '1':
        stats={"attack":1,"defense":14,"hp":13}
        lv=10
        cp=compute_cp(species['wooper']['baseStats'],stats,lv,cpms)
        ownership.confirm('quality-low-event','quality-low-instance',expected_revision=0,
            state='confirmed_owned',register_if_missing=True,observation={
            'species_id':'wooper','ivs':stats,'current_level':lv,'current_cp':cp,
            'current_moves':{'fast':'MUD_SHOT','charged':['STONE_EDGE','MUD_BOMB']}})
    if os.environ.get("PARTY_TEST_QUALITY_VARIANTS") == "1":
        for i, hp in [(1, 2), (4, 1)]:
            row = fixture_rows[i]
            target, = party._normalize([dict(row, hp=hp)], catalog, species, cpms, engine, "fixture")
            ownership.confirm("quality-test-event-"+str(i), "quality-test-instance-"+str(i),
                expected_revision=0, state="confirmed_owned", register_if_missing=True,
                observation={"species_id": row["species"],
                    "ivs": {"attack": row["atk"], "defense": row["def"], "hp": hp},
                    "current_level": target["level"], "current_cp": target["cp"],
                    "current_moves": {"fast": row["fast"], "charged": list(filter(None, [row["charged1"], row["charged2"]]))}})
own_fixture = fixture_rows
if NATIVE:
    own_fixture = deepcopy(fixture_rows)
    own_fixture[0]['species']='quagsire_shadow'
    own_fixture[2]['level_override']=44.5
spectator_fixture = None
if SPECTATOR_E2E:
    # Registry stores only observed CP / moves; IVs below are used solely to
    # generate legal synthetic CP values (never exposed to the spectator).
    from pvpoke_tournament_ai import server_actor
    from pvpoke_tournament_registry import TournamentRegistry
    def legal_rows(ids):
        return [dict(species=sid,fast=catalog[sid]["fastMoves"][0],
                     charged1=engine.charged_move_pool(species[sid])[0],
                     charged2=engine.charged_move_pool(species[sid])[1],
                     atk=0,hp=15,**{"def":15}) for sid in ids]
    own_fixture = legal_rows(["azumarill","lanturn","umbreon","skarmory","machamp","altaria"])
    registered = legal_rows(["quagsire","clodsire","fearow","wigglytuff","lapras","noctowl"])
    exact = party._normalize(registered,catalog,species,cpms,engine,"fixture")
    slots = [{**{k:raw[k] for k in ("species","fast","charged1","charged2")},"cp":card["cp"]}
             for raw,card in zip(registered,exact)]
    registry = TournamentRegistry(Path(os.environ["PVP_TOURNAMENT_AI_STORAGE_DIR"]),
                                  lambda:{"ready":True,"species":catalog})
    saved_roster = registry.request(server_actor(private_root_key=True),
                                   {"operation":"save-roster","name":"合成観戦相手","slots":slots})
    assert not saved_roster.get("errors"), saved_roster
    spectator_fixture = {"opponent_id":saved_roster["opponent_id"],"slots":slots}
party.save_party({'name':'Browser fixture','members':own_fixture})
meta_rows = fixture_rows + [{'species':'primeape','fast':'COUNTER',
    'charged1':'ICE_PUNCH','charged2':'CLOSE_COMBAT'}]
meta_csv = ''.join(','.join(row[k] for k in
    ('species','fast','charged1','charged2')) + '\n' for row in meta_rows)
meta_live.sync(work, meta_csv, species)
_, alternate_csv, _ = meta_live._validated_upload(work, meta_csv, species)
# The restart smoke reuses its synthetic archive across two processes.
if not any(item['name'] == 'Alternate fixture' for item in meta_presets.listing(work)['items']):
    meta_presets.save(work, {'action':'create', 'revision':meta_presets.listing(work)['revision'],
        'name':'Alternate fixture', 'csv':alternate_csv,
        'expected_sha256':hashlib.sha256(alternate_csv.encode()).hexdigest()}, species)
saved_info = {}
if NATIVE and os.environ.get('PARTY_TEST_SAVED_PAIR') == '1':
    listing = meta_presets.listing(work)
    default = next(row for row in listing['items'] if row['id']==listing['default_id'])
    match = dict(ruleset='cp1500-lv50',meta_preset_id=default['id'],meta_sha256=default['sha256'])
    alt = deepcopy(fixture_rows)
    alt[0]['level_override']=27.5
    alt[0]['atk']=1
    alt[2]['level_override']=43.5
    saved_info['B']=party.save_party(dict(name='Stored B',members=alt,**match))['id']
    saved_info['stale']=party.save_party(dict(name='Wrong meta',members=alt,**(match|{'meta_sha256':'a'*64})))['id']
    saved_info['cup']=party.save_party(dict(name='Different cup',members=alt,**(match|{'ruleset':'mega_edition'})))['id']
    saved_info['foreign']=party.save_party(dict(name='Foreign owner',members=alt,**match))['id']
    with party._db() as db:
        db.execute("ALTER TABLE parties ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'owner'")
        db.execute("UPDATE parties SET owner_scope='fixture_other_owner' WHERE id=?", (saved_info['foreign'],))
lock = threading.RLock()
state = {'state':'idle'}
genuine = None
if NATIVE:
    import pvpoke_web as real_worker
    real_worker.CATALOG={'ready':True,'species':catalog,'presets':[]}
    if not approved:
        # The browser smoke is intentionally network-free and synthetic. The
        # dedicated worker test verifies the production pinned-data guard.
        real_worker.SNAPSHOT_FILES={n: (src,hashlib.sha256((work/n).read_bytes()).hexdigest())
                                    for n,(src,_) in real_worker.SNAPSHOT_FILES.items()}

    real_worker.PARTY=party
    if SPECTATOR_E2E:
        real_worker.WORK=work
    real_worker.engine.game_data=lambda: (gm, cpms, species)
    genuine=ThreadingHTTPServer(('127.0.0.1',0),real_worker.Handler)
    threading.Thread(target=genuine.serve_forever,daemon=True).start()
    gateway.backend.BASE = f'http://127.0.0.1:{genuine.server_port}'
    network_request=gateway.backend._request

def request(path, payload=None, **kwargs):
    if NATIVE and (path.startswith('/api/team-battle/') or path in ('/api/tournament/cp-matchups','/api/tournament/calculation-version') or
                   (SPECTATOR_E2E and path in ('/api/party/start','/api/party/pattern-favorites','/api/party/status','/api/party/cancel'))):
        return network_request(path,payload,**kwargs)
    args = payload or {}
    if path == '/api/catalog':return {'ready':True,'species':catalog,'moves':{
        m['moveId']:{'name':m['name'],'name_ja':public_catalog()['moves'].get(m['moveId'],{}).get('ja')}
        for m in gm['moves']}}
    action = path.rsplit('/',1)[-1]
    owner = (kwargs.get('headers') or {}).get(history.OWNER_HEADER)
    if action in ('start','status','cancel') and not history.OWNER.fullmatch(owner or ''):
        raise ValueError('Missing synthetic job owner')
    if action == 'meta-weights':return party.meta_weights(args.get('changes'))
    if action == 'owned-candidates':
        if 'identity_lookup' in args:
            from pvpoke_party_instance_binding import identity_page
            return identity_page(ownership,args['identity_lookup'])
        return owned_candidates_for_party(ownership, catalog)
    if action == 'list':return party.list_parties()
    if action == 'get':
        result=party.get_party(args['id'])
        if args.get('include_owned_bindings') is True:
            result['owned_binding_status']=party.party_instance_status(args['id'],inventory=ownership)
        return result
    if action == 'save':return party.save_party(args,inventory=ownership)
    if action == 'start':return party.start(args,catalog=catalog,species=species,cpms=cpms,
        engine=engine,work=work,global_lock=lock,global_status=state,run_owner=owner)
    if action == 'status' and 'selection_comparison' in args:
        return party.compare_selection(args['job_id'], args['selection_comparison'], run_owner=owner)
    if action == 'status':return party.run_status(args['job_id'],run_owner=owner)
    if action == 'cancel':return party.cancel(args['job_id'],run_owner=owner)
    if action == 'compare-swap':return party.compare_swap(args,catalog=catalog,species=species,cpms=cpms,engine=engine,work=work)
    if action == 'mega-importance':return party.mega_importance(args,catalog=catalog,species=species,cpms=cpms,engine=engine,work=work)
    raise ValueError(path)
gateway.backend._request = request
gateway.backend._token = lambda:real_worker.TOKEN if NATIVE else 'fixture-token'
gateway.backend.meta_presets = lambda: meta_presets.listing(work)
gateway.backend.export_meta_preset = lambda id, sha: meta_presets.export_preset(work, id, sha)
server=ThreadingHTTPServer(('127.0.0.1',0),gateway.Handler)
gateway.PORT=server.server_port
gateway.APP_ORIGIN=f'http://127.0.0.1:{server.server_port}'
print(json.dumps({'url':gateway.APP_ORIGIN,'key':gateway.API_KEY,'saved':saved_info,**({'spectator':spectator_fixture} if SPECTATOR_E2E else {})}),flush=True)
try:server.serve_forever()
finally:
    server.server_close()
    if genuine is not None:
        genuine.shutdown()
        genuine.server_close()
    if workspace:
        workspace.cleanup()
