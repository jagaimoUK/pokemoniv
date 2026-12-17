"""Static practice panel: known synthetic lessons, never video reconstruction."""

PANEL = """<details id="tactical-learning" class="subbox">
<summary>局面クイズ・練習の記録</summary>
<h3>ゲージを残す交代</h3>
<p><strong>先に改善策：</strong> 後でゲージ技を使いたいなら、今は交代してゲージを温存する手もあります。</p>
<p><small>アプリの固定合成問題。大会映像・実戦勝率の再現ではありません。</small></p>
<p>今の一手で優先したいのは？</p>
<button id="learn-bank" type="button">次に備えて交代</button>
<button id="learn-spend" type="button">今ゲージ技を撃つ</button>
<p id="learn-explain" role="status"></p>
<button id="learn-replay" type="button" hidden>この固定局面を練習</button>
<h3>成績の内訳</h3>
<ul id="learn-summary"></ul>
<p><small>同じCPUでの結果は実戦の実力を示しません。暫定記録の自動保存はありません。</small></p>
</details>"""

SCRIPT = """
function createTacticalLearning(root, start){
  const query=id=>root.querySelector('#'+id);
  let scores=new Map(), saved=null, replayResults=null, observed=null;
  const counted=new Set(['self_ko_win','opponent_ko_win','simultaneous_ko']);
  const other=new Set(['timeout','unsupported']);
  const presets={
    bank:'交代すると、控えに戻ったポケモンのゲージを後で使えます。再登場して撃つ練習に向いています。',
    spend:'今の相手にゲージ技を撃つ手も選べます。後に残るゲージとの違いを見比べましょう。'
  };
  function draw(){
    const count=key=>Array.from(scores.values()).filter(outcome=>outcome===key).length;
    const won=count('self_ko_win'), lost=count('opponent_ko_win'), tied=count('simultaneous_ko');
    const uncertain=count('timeout')+count('unsupported');
    const strings=[
      observed===null?'対人・大会の観測：この画面では未集計':
        '対人・大会の観測：勝 '+observed.won+'／敗 '+observed.lost+'／引分 '+observed.tied+
        '（結果既知 '+(observed.won+observed.lost+observed.tied)+'／'+observed.total+'試合）',
      scores.size===0?'CPU練習（このタブ）：記録なし':
        'CPU練習（このタブ）：勝 '+won+'／敗 '+lost+'／引分 '+tied+
        '（勝敗が確定 '+(won+lost+tied)+'／'+scores.size+'試合、時間切れ・未対応 '+uncertain+'）',
      saved===null?'保存した局面：自分の履歴を開くと表示':
        '保存した局面：表示中 '+saved+'件（対戦数ではありません）',
      ...(replayResults===null?[]:[
        '保存局面からのCPU再戦：勝 '+replayResults.wins+'／敗 '+replayResults.losses+'／引分 '+replayResults.draws+
        '（表示中の局面で結果確認 '+(replayResults.wins+replayResults.losses+replayResults.draws)+'試合）'
      ]),
    ];
    query('learn-summary').replaceChildren(...strings.map(text=>{
      const li=root.ownerDocument.createElement('li');li.textContent=text;return li;
    }));
  }
  for(const choice of ['bank','spend'])query('learn-'+choice).addEventListener('click',()=>{
    query('learn-explain').textContent=presets[choice]+' この問題では、目的が違うためどちらも候補です。';
    query('learn-replay').hidden=typeof start!=='function';
  });
  query('learn-replay').addEventListener('click',()=>{if(typeof start==='function')start()});
  draw();
  return {
    // Call only on the successful result of the existing owner-scoped list.
    savedHistory(items){
      const native=Array.isArray(items)?new Map(items.filter(row=>row?.kind==='native'&&
        typeof row.battle_id==='string').map(row=>[row.battle_id,row.results])):null;
      saved=native?.size??null;
      // Read only exact downstream #244 result counters if supplied. A missing
      // result column cannot imply 0 wins or turn one checkpoint into a trial.
      const candidates=native?[...native.values()]:[], keys=['wins','losses','draws'];
      replayResults=candidates.length&&candidates.every(result=>result&&keys.every(k=>
        Number.isSafeInteger(result[k])&&result[k]>=0&&result[k]<=1000000))?
        Object.fromEntries(keys.map(k=>[k,candidates.reduce((sum,row)=>sum+row[k],0)])):null;
      draw();
    },
    // Call only with aggregate validated observed-match data. Never use simulator results.
    observedOutcomes(result){
      const fields=['won','lost','tied','total'];
      observed=result&&fields.every(k=>Number.isSafeInteger(result[k])&&result[k]>=0)&&
        result.won+result.lost+result.tied<=result.total?Object.fromEntries(fields.map(k=>[k,result[k]])):null;
      draw();
    },
    // Only standard #86 Quick play; fixed lessons, partial evidence and replay are excluded.
    practiceSnapshot(snapshot){
      if(snapshot?.mode!=='quick_three'||snapshot.tactical_source||typeof snapshot.battle_id!=='string'||
          !Number.isSafeInteger(snapshot.revision)||snapshot.revision<0)return;
      const result=snapshot.result?.outcome;
      if(!((snapshot.status==='terminated'&&counted.has(result))||
           (snapshot.status==='truncated'&&other.has(result))))return;
      const attempt=JSON.stringify([snapshot.battle_id,snapshot.revision]);
      if(!scores.has(attempt)){scores.set(attempt,result);draw()}
    },
    // Owner/scope or auth changes must clear in-memory observations and counters.
    reset(){scores=new Map();saved=replayResults=observed=null;draw()}
  };
}
"""
