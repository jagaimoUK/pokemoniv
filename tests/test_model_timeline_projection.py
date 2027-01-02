"""Public synthetic model timeline and Japanese label contract."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import unittest

from pvpoke_model_timeline_projection import ModelTimelineCapture

ROOT = Path(__file__).resolve().parents[1]

def evt(seq, turn, actor, kind, move=None, shielded=False):
    return dict(seq=seq, turn=turn, actor=actor, kind=kind, move_id=move, shielded=shielded, private="secret")

def view(turn, events, hp=100, energy=0, timing=()):
    return dict(turn=turn, elapsed_ms=(turn - 1)*500,
                own=dict(active_slot=0, team=[dict(species="dewgong", hp=hp, max_hp=100, energy_points=energy, combatant_id="private-id", charged_moves=["hidden"])]),
                opponent=dict(active_species="sableye", private_team=["hidden"], energy_points=99),
                recent_events=events, fast_timing=list(timing), seed=77, randomness=[1])

def raw(events):
    return [{**x, "actor": 0 if x["actor"] == "self" else 1} for x in events]

class ModelTimelineProjectionTests(unittest.TestCase):
    def fixture(self):
        c = ModelTimelineCapture()
        e1 = evt(1, 2, "self", "fast", "MUD_SHOT")
        e2 = evt(2, 3, "opponent", "charged", "FOUL_PLAY")
        e3 = evt(3, 4, "self", "charged", "ICY_WIND", True)
        timing = [dict(actor="self", started_turn=1, turns=2)]
        c.observe(view(1, [], timing=timing))
        c.observe(view(2, [], timing=timing))
        c.observe(view(3, [e1], energy=9))
        c.observe(view(4, [e1,e2], hp=65, energy=9))
        return c, [e1,e2,e3]

    def test_terminal_none_and_native_boundary_keep_original_ids(self):
        c,events=self.fixture()
        # Terminal public observation is absent; only accepted full event prefix+tail.
        events.append(evt(4,5,"self","faint"))
        p=c.finish({"turns":4},raw(events))
        self.assertIsNotNone(p)
        self.assertEqual([x["turn"] for x in p["turns"]],[1,2,3,4])
        self.assertEqual(p["terminalBoundary"],[dict(eventId=4,rawTurn=5,side="self",kind="faint")])
        self.assertFalse(any(x["eventId"]==4 for x in p["actions"]))
        self.assertEqual({x["eventId"] for x in p["actions"]},{1,2,3})
        self.assertTrue(all(x["sourceUs"] is None for x in p["turns"]))
        action=next(x for x in p["actions"] if x["kind"]=="fast")
        self.assertEqual((action["startTurn"],action["endTurn"],action["points"][0]["energy"]),(1,2,9))
        self.assertTrue(any(x["eventId"]==2 and x["side"]=="self" and any(y.get("hpPercent")==65 for y in x["points"]) for x in p["actions"]))
        self.assertTrue(any(x["eventId"]==3 and x["kind"]=="shield" for x in p["actions"]))
        self.assertTrue(all(not x["points"] for x in p["actions"] if x["side"]=="opponent"))
        text=json.dumps(p);self.assertNotRegex(text,"secret|hidden|seed|private|randomness|combatant")
        self.assertFalse(any(y.get("energy")==0 for x in p["actions"] for y in x["points"])) # terminal E unknown
    def test_exact_zero_own_energy_only_when_observed(self):
        c,events=self.fixture();c.observe(view(5,events,hp=65,energy=0))
        p=c.finish({"turns":4},raw(events))
        self.assertTrue(any(x["eventId"]==3 and any(y.get("energy")==0 for y in x["points"]) for x in p["actions"]))
    def test_replay_prefix_mismatch_rejected(self):
        c,events=self.fixture();e=raw(events);e[0]["move_id"]="LICK"
        self.assertIsNone(c.finish({"turns":4},e))
    def test_missing_intermediate_turn_rejected(self):
        c=ModelTimelineCapture();e=evt(1,1,"self","fast","LICK")
        c.observe(view(1,[]));c.observe(view(3,[e]))
        self.assertIsNone(c.finish({"turns":3},raw([e])))
    def test_missing_event_seq_rejected(self):
        c=ModelTimelineCapture();e=evt(2,1,"self","fast","LICK")
        c.observe(view(1,[]));c.observe(view(2,[e]))
        self.assertIsNone(c.finish({"turns":1},raw([e])))
    def test_terminal_out_of_range_attack_rejected(self):
        c,events=self.fixture();events.append(evt(4,5,"opponent","fast","LICK"))
        self.assertIsNone(c.finish({"turns":4},raw(events)))
    def test_missing_fast_start_and_ambiguous_multi_effect_metrics(self):
        c=ModelTimelineCapture();e1=evt(1,1,"self","fast","LICK");e2=evt(2,1,"opponent","fast","BUBBLE")
        c.observe(view(1,[]));c.observe(view(2,[e1,e2],hp=65,energy=3))
        p=c.finish({"turns":1},raw([e1,e2]))
        self.assertEqual(len(p["actions"]),2)
        self.assertTrue(all(x["note"]=="開始時刻不明" and not x["points"] for x in p["actions"]))

    def test_exact_japanese_labels_and_original_duration_contract(self):
        js=r"""
const a=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const catalog=JSON.parse(fs.readFileSync('data/flashcard_catalog.json')).moves;
const names=Object.fromEntries(Object.entries(catalog).map(([k,v])=>[k,{name:v.name,name_ja:v.ja}]));
names.ENGLISH_ONLY={name:'raw English'};
const proj=fs.readFileSync('pvpoke_battle_video_projection.js','utf8');
const calc=new Function('partyMoveNames','videoSourceUs',proj+'\nreturn battleReviewRows;')(names,(doc,i)=>doc.clock[3]+doc.points[i][2]);
for(const [fast,d,charge,f,c] of [['LICK',1,'AQUA_TAIL','したでなめる','アクアテール'],['MUD_SHOT',2,'BODY_SLAM','マッドショット','のしかかり'],['BUBBLE',3,'ICY_WIND','あわ','こごえるかぜ'],['MISSING',4,'ENGLISH_ONLY','技名不明','技名不明'],['__proto__',1,'THUNDERBOLT','技名不明','１０まんボルト']]){
 const doc={clock:[1,1000,0,0],points:Array.from({length:7},(_,i)=>[i,i*500,i*500000,900-i,900-i,null,null,'ok']),events:[],windows:[],reconstruction:{anchors:Array.from({length:7},(_,i)=>[i,i+1]),spans:[{a:0,b:6,result:{status:'ok',turns:6,self:{fast:[fast,d],startTurns:[1],hitTurns:[d],cancelTurns:[],count:[1,1],energy:[3,3]},opponent:{fast:null,startTurns:[],hitTurns:[],cancelTurns:[],count:[0,0],energy:[0,0]}},actions:[{type:'charge',turn:5,side:'self',move:charge}]}]}};
 const before=JSON.stringify(doc),g=calc(doc,[],{marks:[],edits:[]}),x=g.actions.find(a=>a.kind==='fast'),y=g.actions.filter(a=>a.kind==='charge').at(-1);a.equal(x.label,f);a.equal(y.label,c);a.equal(x.endTurn-x.startTurn+1,d);a.equal(JSON.stringify(doc),before);
}
const ui=fs.readFileSync('pvpoke_team_battle_ui.py','utf8'),start=ui.indexOf('function modelTimelineDisplay('),end=ui.indexOf('\n}',start)+2;const display=new Function(ui.slice(start,end)+'\nreturn modelTimelineDisplay;')();
const g=display({schema:'battle-model-public-timeline-v1',turns:[{turn:1,sourceUs:null,modelUs:0,matchupId:1}],matchups:[{id:1,self:'dewgong',opponent:'unknown'}],terminalBoundary:[],actions:[{id:'e1',eventId:1,side:'self',kind:'fast',moveId:'LICK',startTurn:1,endTurn:1,note:'',points:[]},{id:'e2',eventId:2,side:'opponent',kind:'charge',moveId:'UNKNOWN',startTurn:1,endTurn:1,note:'',points:[]}]},{dewgong:{name_ja:'ジュゴン'}},names);
a.deepEqual(g.actions.map(x=>x.label),['したでなめる','技名不明']);a.equal(g.matchups[0].self,'ジュゴン');a.equal(g.matchups[0].opponent,'ポケモン不明');
"""
        result=subprocess.run(["node","-e",js],cwd=ROOT,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

if __name__=="__main__":
    unittest.main()
