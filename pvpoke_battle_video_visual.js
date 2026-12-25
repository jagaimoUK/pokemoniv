(function () {
  'use strict';
  const mounted = new WeakMap();
  const maxVisual = 160;
  const results = ['win','loss','draw','interrupt','unknown'];
  const names = {switch:'交代',shield:'盾',win:'勝ち',loss:'負け',draw:'引分',interrupt:'中断',unknown:'不明'};
  const label = (who,k) => (who === 'result' ? '' : who === 'self' ? '自分の' : '相手の') + names[k];
  const seconds = us => (us/1e6).toFixed(6).replace(/(\.\d{3}\d*?)0+$/, '$1') + '秒';
  function validRow(row,lo,hi) {
    if (!Array.isArray(row) || row.length !== 3) return false;
    const [t,who,k] = row;
    if (!Number.isSafeInteger(t) || t < lo || t >= hi) return false;
    return who === 'result' ? results.includes(k) :
      ['self','opponent'].includes(who) && ['switch','shield'].includes(k);
  }
  function validate(rows,lo,hi) {
    if (!Array.isArray(rows) || ![lo,hi].every(Number.isSafeInteger) || lo < 0 || lo >= hi) return false;
    const seen = new Set(), shields = {self:0,opponent:0};
    let prev = lo, result = null;
    for (const row of rows) {
      if (!validRow(row,lo,hi)) return false;
      const [t,who,k] = row, key = row.join('/');
      if (t < prev || seen.has(key) || (result !== null && t > result)) return false;
      if (who === 'result') {
        if (result !== null) return false;
        result = t;
      } else if (k === 'shield' && ++shields[who] > 2) return false;
      seen.add(key);
      prev = t;
    }
    return true;
  }
  function edit(rows,lo,hi,row,remove=false) {
    if (!validate(rows,lo,hi) || !validRow(row,lo,hi) || typeof remove !== 'boolean') throw new TypeError();
    const same = r => r.every((v,i) => v === row[i]);
    if (remove) return rows.filter(r => !same(r));
    if (rows.some(same)) return rows;
    const next = rows.filter(r => row[1] !== 'result' || r[1] !== 'result');
    next.push(row.slice());
    if (next.length > Math.max(maxVisual, rows.length)) throw new RangeError();
    next.sort((a,b) => a[0]-b[0]);
    if (!validate(next,lo,hi)) throw new RangeError();
    return next;
  }
  function nearest(ts,t) {
    let best = -1, distance = Infinity;
    ts.forEach((v,i) => {
      const d = Math.abs(v-t);
      if (d < distance || (d === distance && v < ts[best])) {
        best = i;
        distance = d;
      }
    });
    return best;
  }
  // Only manual rows use stream time. The player and sample times are file-relative.
  function timeline({originUs,startUs,endUs,observationsUs}) {
    const lo = originUs + startUs, hi = originUs + endUs;
    if (![originUs,startUs,endUs].every(v => Number.isSafeInteger(v) && v >= 0) ||
        !validate([],lo,hi) || !Array.isArray(observationsUs)) throw new RangeError();
    const ts = observationsUs.slice();
    for (const [i,t] of ts.entries()) {
      if (!Number.isSafeInteger(t) || t < startUs || t >= endUs || (i && t <= ts[i-1])) throw new RangeError();
    }
    function at(streamUs) {
      if (!Number.isSafeInteger(streamUs) || streamUs < lo || streamUs >= hi) throw new RangeError();
      const fileUs = streamUs-originUs, index = nearest(ts,fileUs);
      return {streamUs,fileUs,gameUs:streamUs-lo,index,observationDeltaUs:index < 0 ? null : ts[index]-fileUs};
    }
    function record(rows,fileUs,who,k) {
      if (!Number.isSafeInteger(fileUs)) throw new RangeError();
      return edit(rows,lo,hi,[fileUs+originUs,who,k]);
    }
    function evidence(rows,events=[]) {
      if (!validate(rows,lo,hi)) throw new RangeError();
      return rows.map(([t,who,kind]) => {
        const p = at(t);
        const same = events.filter(([i,a,k]) => Number.isInteger(i) && i >= 0 && i < ts.length &&
          a === who && (who === 'result' || k === kind));
        const j = nearest(same.map(([i]) => ts[i]),p.fileUs);
        const time = j < 0 ? null : ts[same[j][0]];
        const reference = j < 0 ? null : {streamUs:originUs+time,kind:same[j][2],deltaUs:time-p.fileUs};
        return {...p,who,kind,reference};
      });
    }
    return {at,record,evidence,remove:(rows,row) => edit(rows,lo,hi,row,true)};
  }
  function mount(host,options) {
    mounted.get(host)?.();
    const axis = timeline(options);
    const {originUs,startUs,endUs,position,seek,change,events=[],rows:initial=[]} = options;
    const copy = rows => rows.map(r => r.slice());
    let rows = copy(initial), live = true;
    function node(tag,text='') {
      const el = host.ownerDocument.createElement(tag);
      el.textContent = text;
      return el;
    }
    function button(text,action) {
      const b = node('button',text);
      b.type = 'button';
      Object.assign(b.style,{minHeight:'44px',maxWidth:'100%',whiteSpace:'normal'});
      b.onclick = () => { if (live) action(); };
      return b;
    }
    const box = node('section'), status = node('p'), list = node('ol');
    status.setAttribute('role','status');
    box.style.overflowWrap = 'anywhere';
    list.style.paddingInlineStart = '1.5em';
    box.append(node('strong','映像を見て記録'),node('p','今の位置に目視注記を付けます。大会の勝敗や計算条件は変わりません。'));
    function update(next,message) {
      if (rows === next) {
        status.textContent = '同じ時刻に記録済みです。';
        return;
      }
      rows = next;
      render();
      status.textContent = message;
      change(copy(rows));
    }
    function add(who,k) {
      const t = position();
      if (!Number.isSafeInteger(t) || t < startUs || t >= endUs) {
        status.textContent = '選んだ試合の中で記録したい場面を表示してください。';
        return;
      }
      let next;
      if (rows.length >= maxVisual && !rows.some(([us,side,kind])=>
         (us === originUs+t && side === who && kind === k) || (side === 'result' && who === 'result'))) {
        status.textContent = '目視注記をこれ以上追加できません。';
        return;
      }
      try { next = axis.record(rows,t,who,k); }
      catch {
        status.textContent = k === 'shield' && rows.filter(r => r[1] === who && r[2] === k).length >= 2
          ? label(who,k)+'は2回記録済みです。間違えた注記は一覧で取り消せます。'
          : '勝敗の後に交代や盾があります。時刻か勝敗の注記を見直してください。';
        return;
      }
      update(next,seconds(originUs+t)+'に'+label(who,k)+'を追加しました。');
    }
    for (const k of ['switch','shield']) {
      const pair = node('div');
      for (const who of ['self','opponent']) pair.append(button(label(who,k),() => add(who,k)));
      box.append(pair);
    }
    const result = node('details');
    result.append(node('summary','勝敗を記録・訂正'));
    for (const k of results) result.append(button(names[k],() => add('result',k)));
    box.append(result,status,list);
    function render() {
      const current = rows;
      const items = axis.evidence(rows,events).map((p,i) => {
        const item = node('li'), title = seconds(p.streamUs)+' '+label(p.who,p.kind);
        const go = button(title,() => { if (rows === current) seek(axis.at(p.streamUs)); });
        const undo = button('取り消す',() => {
          if (rows === current) update(axis.remove(rows,current[i]),title+'を取り消しました。');
        });
        undo.setAttribute('aria-label',title+'を取り消す');
        item.append(go,undo,node('div',(originUs ? '配信 ' : '動画 ')+seconds(p.streamUs)+' ／ 試合内 '+seconds(p.gameUs)));
        const ref = p.reference;
        if (ref) {
          const delta = ref.deltaUs ? seconds(Math.abs(ref.deltaUs))+(ref.deltaUs < 0 ? '前' : '後') : '同時刻';
          item.append(node('small','最寄りの解析注記は'+label(p.who,ref.kind)+'（'+delta+'）'));
        }
        return item;
      });
      list.replaceChildren(...items);
    }
    function destroy() {
      if (!live) return;
      live = false;
      rows = [];
      mounted.delete(host);
      host.replaceChildren();
    }
    render();
    host.replaceChildren(box);
    mounted.set(host,destroy);
    return {snapshot:() => copy(rows),destroy};
  }
  return {validate,edit,nearest,timeline,mount,seconds};
})()
