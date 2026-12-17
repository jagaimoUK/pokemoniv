"""Safety tests for the independent tactical quiz and evidence counters."""
import shutil
import subprocess
import unittest

from pvpoke_tactical_learning import PANEL, SCRIPT


JS = r"""
const assert=require('node:assert/strict');
const byId=new Map();
const ctrl=()=>({hidden:true,textContent:'',buttons:new Map(),
  addEventListener(k,f){this.buttons.set(k,f)}, click(){this.buttons.get('click')?.()},
  replaceChildren(...rows){this.rows=rows.map(row=>row.textContent)}});
const root={querySelector:key=>byId.get(key),ownerDocument:{createElement:()=>ctrl()}};
for(const id of ['learn-bank','learn-spend','learn-explain','learn-replay','learn-summary'])byId.set('#'+id,ctrl());
const q=id=>byId.get('#learn-'+id);
const rows=()=>q('summary').rows;
function status(outcome,options={}){
 return {mode:'quick_three',battle_id:'sample',revision:9,status:'terminated',result:{outcome},...options};
}
if(which==='quiz'){
 let launch=0;
 createTacticalLearning(root,()=>{launch++});
 assert.equal(q('replay').hidden,true);
 q('bank').click(); assert.match(q('explain').textContent,/ゲージを後で使え/);
 q('spend').click(); assert.match(q('explain').textContent,/どちらも候補/);
 assert.equal(launch,0);q('replay').click();assert.equal(launch,1);
 q('replay').hidden=true;
 createTacticalLearning(root,null);
 q('bank').buttons.get('click')();
 assert.equal(q('replay').hidden,true);
}else if(which==='records'){
 const panel=createTacticalLearning(root,null);
 panel.savedHistory([{kind:'legacy',battle_id:'1',source:'manual'},
                     {kind:'native',battle_id:'2'}, {kind:'native',battle_id:'2'}]);
 assert.match(rows()[2],/1件（対戦数ではありません）/);
 assert.equal(rows().length,3);
 panel.savedHistory([{kind:'native',battle_id:'2',results:{wins:2,losses:1,draws:0}},
                     {kind:'native',battle_id:'2',results:{wins:2,losses:1,draws:0}}]);
 assert.match(rows()[3],/保存局面からのCPU再戦：勝 2／敗 1／引分 0.*3試合/);
 panel.savedHistory([{kind:'native',battle_id:'2',results:{wins:-3,losses:1,draws:0}}]);
 assert.equal(rows().length,3);
 assert.match(rows()[0],/未集計/);
 assert.match(rows()[1],/記録なし/);
 panel.observedOutcomes({won:3,lost:4,tied:1,total:12});
 assert.match(rows()[0],/結果既知 8／12試合/);
 assert.match(rows()[1],/記録なし/);
 panel.observedOutcomes({won:3,lost:4,tied:7,total:12});
 assert.match(rows()[0],/未集計/);
}else if(which==='cpu'){
 const panel=createTacticalLearning(root,null);
 panel.practiceSnapshot(status('self_ko_win',{mode:'saved_tactical_replay'}));
 panel.practiceSnapshot(status('self_ko_win',{tactical_source:'synthetic_fixed'}));
 panel.practiceSnapshot(status('self_ko_win',{status:'battle'}));
 assert.match(rows()[1],/記録なし/);
 const own=status('self_ko_win');
 panel.practiceSnapshot(own);panel.practiceSnapshot(own);
 panel.practiceSnapshot(status('simultaneous_ko',{revision:39}));
 panel.practiceSnapshot(status('timeout',{status:'truncated',revision:59}));
 assert.match(rows()[1],/勝 1／敗 0／引分 1.*確定 2／3試合.*未対応 1/);
 assert.match(rows()[0],/未集計/);
 panel.savedHistory([{kind:'native',battle_id:'first-owner'}]);
 panel.reset();
 assert.match(rows()[1],/記録なし/);assert.match(rows()[2],/履歴を開く/);
}
"""


class TacticalLearningTests(unittest.TestCase):
    def test_static_panel_and_fair_quiz(self):
        self.assertIn('合成問題', PANEL)
        self.assertNotIn('onClick', PANEL)
        self.run_script('quiz')

    def test_saved_positions_and_observed_records_have_distinct_denominators(self):
        self.run_script('records')

    def test_cpu_count_deduplicates_only_terminal_standard_attempts_and_resets(self):
        self.run_script('cpu')

    def run_script(self, which):
        if not shutil.which('node'):
            self.skipTest('Node required')
        result = subprocess.run(['node', '-'], input=f'const which={which!r};\n' + SCRIPT + JS,
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
