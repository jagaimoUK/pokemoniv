"use strict";
function mountTournamentManager(root, call) {
  if (!root || typeof call !== "function" || root.dataset.tournamentManagerMounted) return;
  root.dataset.tournamentManagerMounted="1";
  const el=(n,s="")=>{const a=document.createElement(n);a.textContent=s;return a;};
  const button=s=>{const a=el("button",s);a.type="button";return a;};
  const label=(s,a)=>{const l=el("label",s+" ");l.append(a);return l;};
  const panel=el("details"), title=el("summary","Geminiで考察・仮説検証（管理者のみ）");
  const intro=el("p","上の手動出力と既存分析は、Geminiが使えなくても利用できます。ここからは匿名の観測だけを送信し、ブラウザの未検証計算値は送りません。");
  const load=button("管理者設定を確認"), save=button("モデル・思考量を保存");
  const model=el("select"), thinking=el("select"), mode=el("select"), cases=el("p","「同じ相手でA/Bの対戦を比較」で3組の順番を選び、「この選出を仮説検証に使う」を押してください。");
  const caseLabel=cases;
  caseLabel.hidden=true;
  mode.append(new Option("② 観測から考察", "commentary"),new Option("③ 固定条件の仮説検証", "hypotheses"));
  const consent=el("input");consent.type="checkbox";
  const consentLabel=label("匿名データをGeminiへ送信することに同意",consent);
  const run=button("この条件でGemini分析"), cancel=button("分析を中止"), stop=button("APIを停止");
  const status=el("p","未接続。手動出力では外部へ送信しません。");status.setAttribute("role","status");
  const result=el("div");result.setAttribute("aria-live","polite");
  const ctrls=el("div");ctrls.hidden=true;
  ctrls.append(label("モデル",model),label("思考量",thinking),save,label("分析モード",mode),caseLabel,consentLabel,run,cancel,stop);
  panel.append(title,intro,load,status,ctrls,result);root.replaceChildren(panel);
  const models={"gemini-4-hydrogen":"Gemini 4 Hydrogen","gemini-4-neon":"Gemini 4 Neon"};
  const levels={low:"Low",medium:"Medium",high:"High"};
  const costs={"gemini-4-hydrogen":"標準：入力1.50／出力7.50 USD/100万トークン",
               "gemini-4-neon":"標準：入力3／出力15 USD/100万トークン。無料枠なし"};
  const price=el("p");ctrls.prepend(price);
  let packet=null, rev=0, requestId=null, choices=null, saved=null, picked=null;
  function locks(){
    run.disabled=!!requestId||!packet||!consent.checked||!choices||!saved||
      saved.model!==model.value||saved.thinking!==thinking.value;
    mode.disabled=!!requestId;model.disabled=!!requestId;thinking.disabled=!!requestId;load.disabled=!!requestId;
    cancel.disabled=!requestId;
    save.disabled=!!requestId||!choices;
  }
  function opts(){
    const current=thinking.value, next=choices?.[model.value];
    thinking.replaceChildren(...(Array.isArray(next)?next:[]).filter(s=>Object.hasOwn(levels,s)).map(s=>new Option(levels[s],s)));
    if (Array.from(thinking.options).some(o=>o.value===current))thinking.value=current;
    price.textContent=costs[model.value]||"";
    locks();
  }
  const printable=(root,items)=>{for (const x of items||[]) root.append(el("li",String(x)));};
  function render(reply){
    result.replaceChildren();
    if (!reply || typeof reply!=="object") {status.textContent="考察を確認できませんでした。手動出力を利用できます。";return;}
    const a=reply.analysis;
    if (Array.isArray(reply.calculations)&&reply.calculations.length){
      const d=el("details"),ul=el("ul");d.append(el("summary","追加計算の根拠と結果"),ul);
      printable(ul,reply.calculations.map(x=>(x.result?.id||"試算")+": "+(x.result?.rows||[]).map(y=>y.candidate_id+" "+(y.status==="completed"?
        (({self_ko_win:"勝ち",opponent_ko_win:"負け",simultaneous_ko:"同時KO"})[y.outcome]||"不明"):"未計算")).join(" / ")));
      result.append(d);
      if(picked?.current()&&reply.calculations.some(x=>x.result?.rows?.some(y=>y.status==="completed")))
        picked.practice?.(result);
    }
    if (!a || typeof a!=="object"){status.textContent="完了していない試算です。表示された計算結果か手動出力を使えます。";return;}
    const terms={lead_pressure:"先発の圧力",shield_draw:"シールドの誘い",switch_timing:"交代のタイミング",limited_evidence:"根拠不足"};
    const ul=el("ul");
    printable(ul,(a.hypotheses||[]).map(x=>(terms[x.kind]||"仮説")+"（未確定） 根拠 "+x.evidence.join("、")+
      (x.counterexamples?.length?" / 反例 "+x.counterexamples.join("、"):"")));
    const d=el("details");d.append(el("summary","観測と計算の参照ID"),
      el("p","観測 "+(a.observations||[]).join("、")),el("p","計算 "+(a.calculation_facts||[]).join("、")));
    result.append(el("h3","考察の概要"),ul,d);
    status.textContent="考察を表示しました。仮説は実戦勝率や確定結果ではありません。";
  }
  const fallback="Geminiを利用できません。管理者認証、許可モデル、利用上限を確認するか、手動出力を利用してください。";
  load.onclick=async()=>{
    try{
      const got=await call({operation:"get-settings"});
      if(!got || typeof got.choices!=="object" || !got.choices)throw Error();
      choices=got.choices;saved={model:got.model,thinking:got.thinking};
      model.replaceChildren(...Object.keys(models).filter(m=>Array.isArray(choices[m])).map(m=>new Option(models[m],m)));
      model.value=got.model;if(!model.value&&model.options.length)model.selectedIndex=0;
      opts();if(Array.from(thinking.options).some(o=>o.value===got.thinking))thinking.value=got.thinking;
      ctrls.hidden=false;status.textContent="管理者設定を確認しました。送信前にモデルと内容を確認してください。";locks();
    }catch(_){choices=null;ctrls.hidden=true;status.textContent=fallback;}
  };
  model.onchange=opts;thinking.onchange=locks;consent.onchange=locks;
  mode.onchange=()=>{caseLabel.hidden=mode.value!=="hypotheses";consent.checked=false;rev++;result.replaceChildren();locks();};
  save.onclick=async()=>{
    try{const got=await call({operation:"save-settings",model:model.value,thinking:thinking.value});
      saved={model:got.model,thinking:got.thinking};status.textContent="モデルと思考量を保存しました。APIはまだ呼んでいません。";locks();}
    catch(_){status.textContent=fallback;}
  };
  stop.onclick=async()=>{
    if(!confirm("このアプリでのGemini APIを停止しますか？手動出力は使えます。"))return;
    try{await call({operation:"stop"});rev++;result.replaceChildren();choices=null;ctrls.hidden=true;
      status.textContent="APIを停止しました。アプリからは再開できません。";}
    catch(_){status.textContent=fallback;}
  };
  cancel.onclick=async()=>{
    if(!requestId)return;
    try{await call({operation:"cancel",request_id:requestId});rev++;result.replaceChildren();
      status.textContent="中止を要求しました。すでに開始した呼び出しの使用量は発生する場合があります。";}
    catch(_){status.textContent="中止を確認できませんでした。";}
  };
  run.onclick=async()=>{
    if(run.disabled||!packet||!consent.checked)return;
    let fixed_case=null;
    if(mode.value==="hypotheses"){
      if(!picked?.current()){status.textContent="比較条件が未選択か変わっています。選出し直してください。";return;}
      fixed_case=picked.value;
    }
    if(!window.crypto?.randomUUID){status.textContent="安全な接続が必要です。手動出力を利用してください。";return;}
    const gen=rev, action=mode.value, source=picked, report=JSON.parse(JSON.stringify(packet));
    report.analysis={static:null,dynamic:null};
    requestId=crypto.randomUUID().replaceAll("-","");
    result.replaceChildren();status.textContent="分析中。";locks();
    try{
      const reply=await call({operation:"run",action,request_id:requestId,consent:true,report,fixed_case});
      if(gen===rev){
        if(action==="hypotheses"&&!source?.current())status.textContent="比較条件が変わったため、以前の応答は表示しません。";
        else render(reply);
      }
    }catch(_){if(gen===rev)status.textContent=fallback;}
    finally{requestId=null;consent.checked=false;locks();}
  };
  for(const name of ["input","change"])root.addEventListener(name,ev=>ev.stopPropagation());
  document.addEventListener("pvpoke:tournament-report",ev=>{packet=ev.detail?.schema==="pokemoniv-tournament-analysis-v1"?ev.detail:null;
    rev++;consent.checked=false;result.replaceChildren();if(requestId)status.textContent="入力が変わったため、以前の応答は表示しません。";locks();});
  locks();
  return (value,current,practice)=>{
    picked={value:JSON.parse(JSON.stringify(value)),current,practice};
    panel.open=true;mode.value="hypotheses";mode.onchange();
    cases.textContent="標準CPU同士で現在のA/Bと相手Xを比較します。PLが未指定の場合は既存対戦ルールに従います。条件変更後は選び直してください。";
    panel.scrollIntoView({block:"nearest"});
  };
}
if(typeof module!=="undefined")module.exports={mountTournamentManager};
