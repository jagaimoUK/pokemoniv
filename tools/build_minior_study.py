#!/usr/bin/env python3
"""Emit a standalone, scripted local Minior study. No web route is added."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pvpoke_team_battle_ui import HTML  # noqa: E402

PANEL = """
<main id="local-study">
<h1>メテノ対面の練習（ローカル試験）</h1>
<p>固定した合成局面を順に確認します。GO実戦の処理順・ダメージや最善手を検証するものではありません。</p>
<button id="study-start">試験局面を開始</button>
<section id="study-scene" hidden>
<h2 id="study-status" aria-live="polite"></h2>
<div id="study-now"></div>
<button id="study-next">次の局面</button>
<label for="study-review">振り返る局面</label>
<select id="study-review"></select>
<div id="study-then" aria-live="polite"></div>
</section>
</main>
"""

LOCAL_SCRIPT = """
(() => {
  const rows=payload.observations;
  const now=$('study-now'), then=$('study-then'), next=$('study-next'), select=$('study-review');
  let index=-1;
  language='ja';
  moves=payload.moves;
  catalog=payload.pokemon;
  function viewReview() {
    const at=Number(select.value), observation=rows[at].observation;
    // Use the same historical-card lookup as the normal scenario report, but
    // display only that card: this is a recording, not a counterfactual run.
    const result=document.createElement('div');
    renderScenarioReport({decision:{index:at,turn:observation.turn,phase:observation.phase},
      patterns:[{id:'current',evaluated:0}]},result);
    const card=result.querySelector('.matchup-card');
    then.replaceChildren(...(card?[card]:[]));
  }
  function show(i) {
    index=i;
    const {label,observation,info}=rows[i];
    $('study-status').textContent=(i+1)+' / '+rows.length+' · '+label+'（'+observation.turn+'ターン目）';
    recordPracticeObservation({mode:'quick_three',status:'battle',revision:i,observation,info},moves,recall);
    updateHint(observation,observation.own.team[observation.own.active_slot]);
    const heading=document.createElement('h3');
    heading.textContent='この場面の技カウント';
    now.replaceChildren(heading,$('hint-steps').cloneNode(true),$('hint-matchup').cloneNode(true));
    for(const child of now.children) child.removeAttribute('id');
    select.add(new Option((i+1)+'：'+label, String(i)));
    select.value=String(i);
    viewReview();
    next.disabled=i===rows.length-1;
  }
  $('study-start').addEventListener('click',()=>{
    resetRecall(0);
    select.replaceChildren();
    $('study-scene').hidden=false;
    $('study-start').textContent='最初からやり直す';
    show(0);
  });
  next.addEventListener('click',()=>{if(index>=0&&index+1<rows.length) show(index+1);});
  select.addEventListener('change',viewReview);
})();
"""


def build(gamemaster):
    raw = subprocess.check_output(
        ["node", str(ROOT / "tools/minior_study_observations.cjs"), str(gamemaster)],
        cwd=ROOT, text=True,
    )
    payload = json.dumps(json.loads(raw), ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    ending = "\nperform(loadParties);\n</script>"
    entry = "<body><main>"
    if HTML.count(entry) != 1 or HTML.count(ending) != 1:
        raise ValueError("Practice UI anchors changed; local study stopped")
    return (HTML.replace(entry, "<body>" + PANEL + "<main hidden>", 1)
            .replace("<title>練習対戦</title>", "<title>メテノ・ローカル試験</title>", 1)
            .replace(ending, "\nconst payload=" + payload + ";\n" + LOCAL_SCRIPT + "</script>", 1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gamemaster", type=Path)
    args = parser.parse_args()
    sys.stdout.write(build(args.gamemaster))
