"""Opt-in markup for the fixed, server-owned farm-down comparisons."""

CARD = r"""
<style>
#farm-down-card .farm-comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.5rem}
#farm-down-card .farm-branch{min-width:0;padding:.45rem;border:1px solid currentColor;border-radius:.5rem}
#farm-down-card .farm-branch h3{font-size:.95rem;margin:.15rem 0 .5rem}
#farm-down-card .farm-branch p{font-size:.84rem;margin:.2rem 0}
#farm-down-card meter{display:block;width:100%;height:.65rem;margin-bottom:.3rem}
#farm-down-card select,#farm-down-card button{max-width:100%;min-height:44px}
</style>
<details id="farm-down-card" class="subbox">
<summary>技1で倒すか、今ゲージ技を使うか（試験）</summary>
<p>12/3通常スーパーリーグのデータと既存CPUを使った合成局面です。
実戦での勝率や、全ゲージ技の最善手は示しません。</p>
<label for="farm-down-case">プクリンの固定問題</label>
<select id="farm-down-case">
<option value="wigglytuff-pangoro-v1">ゴロンダが交代で出たあと</option>
<option value="wigglytuff-scrafty-v1">ズルズキンが交代で出たあと</option>
</select>
<button id="farm-down-run" type="button">2つの行動を比較する</button>
<!--FARM_DOWN_REPLAY-->
<p id="farm-down-status" role="status" aria-live="polite"></p>
<div id="farm-down-result" hidden>
<p><strong>固定シミュレーションの参考値（対象のKO時点）</strong></p>
<p id="farm-down-summary"></p>
<div class="farm-comparison">
<div class="farm-branch" id="farm-down-fast"><h3>技1のみ</h3></div>
<div class="farm-branch" id="farm-down-charge"><h3>即ゲージ技</h3></div>
</div>
<p>時間は演出込みのシミュレーター内の時計です。「即ゲージ技」は
最初に使えるゲージ技1つとの比較です。</p>
</div>
</details>
"""

REPLAY_BUTTON = (
    '<button id="farm-down-replay" type="button">この局面から操作する（試験）</button>'
)


SCRIPT = r"""
<script>
(() => {
  const byId = id => document.getElementById('farm-down-'+id);
  const select = byId('case'), button = byId('run'), status = byId('status'), result = byId('result');
  const replay = byId('replay');
  replay?.addEventListener('click', () => perform(async () => {
    current = await api(route+'start', {farm_down_problem:select.value});
  }));
  const seconds = ms => (ms/1000).toLocaleString('ja-JP',{maximumFractionDigits:3});
  function addLine(node,text) {
    const row=document.createElement('p');
    row.textContent=text;
    node.append(row);
  }
  function renderBranch(id,branch,initial) {
    const node=byId(id);
    node.replaceChildren(node.firstElementChild);
    addLine(node,'残りHP '+branch.hp);
    addLine(node,'残りゲージ '+branch.energy+' / 100');
    const meter=document.createElement('meter');
    meter.min=0;meter.max=100;meter.value=branch.energy;
    meter.setAttribute('aria-label','残りゲージ');
    node.append(meter);
    addLine(node,'次に操作できるまで：'+seconds(branch.elapsed_ms-initial.elapsed_ms)+'秒');
  }
  select.addEventListener('change',()=>{
    result.hidden=true;status.textContent='';
  });
  button.addEventListener('click',async()=>{
    if(button.disabled) return;
    button.disabled=true;select.disabled=true;result.hidden=true;
    if(replay) replay.disabled=true;
    status.textContent='同じ局面で2つの行動を確認中…';
    try {
      const outcome=await api('team-battle/farm-down-compare',{problem_id:select.value});
      if(outcome.schema!=='farm-down-comparison-v1'||outcome.problem_id!==select.value) throw Error();
      const {initial,fast_only:fast,immediate_charge:charge}=outcome;
      renderBranch('fast',fast,initial);
      renderBranch('charge',charge,initial);
      const extra=outcome.extra_charge_executed==='ICY_WIND'?'こごえるかぜ':outcome.extra_charge_executed;
      byId('summary').textContent='技1のみはHPを'+outcome.cost_hp+'多く使い、倒すまでに'
        +outcome.cost_ko_turns+'ターン多くかかります。ゲージは'
        +(fast.energy-charge.energy)+'多く残り、次の相手に「'+extra+'」を撃てました。';
      result.hidden=false;
      status.textContent='比較結果を表示しました。';
    } catch (error) {
      status.textContent=error.status===401?'接続キーを確認してください。':
        error.status===409||error.status===429?'別の計算中か、操作が集中しています。後でもう一度お試しください。':
        'この固定局面は確認できませんでした。別のデータには切り替えていません。';
    } finally {
      select.disabled=false;button.disabled=false;
      if(replay) replay.disabled=false;
    }
  });
})();
</script>
"""
