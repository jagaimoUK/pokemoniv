"""Local app fixture with real authenticated HTTP and fake approved provider."""
import os
import time
from pathlib import Path
fixture=Path(__file__).with_name("party_strategy_fixture_server.py")
s=fixture.read_text()
mode=os.environ.get("TOURNAMENT_SYNTH_TEST_MODE")
hook="""
import time
import pvpoke_tournament_gateway as tg
from unittest.mock import patch
from test_tournament_ai import TournamentTests
from pvpoke_tournament_snapshots import TournamentSnapshots
fx=TournamentTests(); fx.setUp()
synthetic={"report":fx.observation_packet(),"action":"commentary","fixed_case":None}
test_mode=os.environ.get("TOURNAMENT_SYNTH_TEST_MODE")
if test_mode!="disabled":
    claim={"mode":"synthetic-hydrogen-v1","project_id":"synthetic-project",
           "confirmed_until":int(time.time())+120,
           "payload_sha256":hashlib.sha256(json.dumps(synthetic,sort_keys=True,ensure_ascii=True,
                                        separators=(",",":")).encode()).hexdigest()}
    os.environ.update(PVP_TOURNAMENT_AI_ENABLED="1",PVP_TOURNAMENT_AI_PROVIDER_ENABLED="1",
        PVP_TOURNAMENT_GEMINI_KEY="not-a-real-key",PVP_TOURNAMENT_AI_FREE_SMOKE=json.dumps(claim),
        PVP_TOURNAMENT_AI_SYNTHETIC_PAYLOAD=json.dumps(synthetic))
    tg.release_sdk_available=lambda:test_mode=="mock"
    if test_mode=="mock":
        prefs=tg.Preferences(work/"synthetic-preferences.sqlite3")
        gateway._TOURNAMENT_GATEWAY=tg.Gateway(prefs=prefs,snapshots=TournamentSnapshots(),
            service=fx.service(),catalog=lambda:{"ready":True,"species":dict.fromkeys(synthetic["report"]["rosters"]["own"],{})},
            before_run=lambda args:prefs.claim_smoke(claim["project_id"],claim["payload_sha256"]))
"""
marker="server=ThreadingHTTPServer"
assert s.count(marker)==1
exec(compile(s.replace(marker,hook+"\n"+marker),str(fixture),"exec"),{"__file__":str(fixture),"__name__":"__main__"})
