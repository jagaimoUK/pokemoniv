// Read visible Dracoviz registration/bracket HTML only, without login, network,
// storage mutations, or hidden data. The result is raw observation, not a game
// history, catalog validation result, or an authenticated identity binding.
function captureDracovizVisible(root = document, href = location.href) {
  const url = new URL(href);
  const route = url.pathname.match(/^\/en\/tournament\/([0-9a-f]{12})\/?$/);
  if (url.origin !== 'https://www.dracoviz.gg' || !route)
    throw Error('unexpected Dracoviz route');
  const visible = e => e && e.getClientRects().length > 0 &&
    getComputedStyle(e).visibility === 'visible' && !e.closest('[hidden],[aria-hidden=true]');
  const q = (e, s) => [...e.querySelectorAll(s)].filter(visible);
  const txt = e => e?.innerText?.trim() || '';
  const parts = e => {
    const rows = [{raw:'', type:null}];
    for (const n of e.childNodes) {
      if (n.nodeName === 'BR') rows.push({raw:'', type:null});
      else if (n.nodeName === 'IMG' && visible(n)) {
        if (rows.at(-1).type !== null) throw Error('move type conflict');
        rows.at(-1).type = n.alt;
      } else if (n.nodeType === 3) rows.at(-1).raw += n.textContent;
      else if (n.nodeType === 1 && visible(n)) throw Error('unrecognized move node');
    }
    return rows.map(x => {
      const raw = x.raw.trim();
      return {raw, type:x.type, label:raw === 'None' || !raw ? null : raw};
    });
  };
  const title = q(root, 'h1');
  const count = q(root, 'p').map(txt).filter(x=>/^\d+ Players?$/.test(x));
  if (title.length !== 1 || !txt(title[0]) || count.length !== 1)
    throw Error('tournament identity or player count unavailable');
  const declaredPlayers = Number(count[0].split(' ')[0]);
  if (!Number.isSafeInteger(declaredPlayers) || declaredPlayers > 2048)
    throw Error('invalid player count');
  const players = q(root,'h4').map((heading, index) => {
    const block = heading.parentElement?.parentElement?.parentElement;
    if (!block || q(block,'h4').length !== 1 ||
      q(block,'button').filter(b=>txt(b).toLowerCase()==='view profile').length !== 1)
      throw Error('participant boundary');
    const name = txt(heading);
    if (!name) throw Error('participant label unavailable');
    const slots = q(block,'h5');
    if (slots.length !== 0 && slots.length !== 6) throw Error('roster boundary');
    return {snapshotParticipantIndex:index, name, slots:slots.map(slot=>{
      const detail = slot.parentElement, card = detail?.parentElement;
      const moveContainers = detail ? q(detail, ':scope > p') : [];
      if (!detail || !card || q(detail,'h5').length !== 1 || q(card,'h5').length !== 1 || moveContainers.length !== 1)
        throw Error('slot boundary');
      const p = moveContainers[0];
      const divs = q(p, ':scope > div');
      const cpRows = divs.filter(n => /^CP:\s*\d+$/.test(txt(n)));
      if (cpRows.length > 1) throw Error('cp conflict');
      const groups = divs.filter(n => !cpRows.includes(n));
      if (groups.length !== 2) throw Error('move groups');
      const fast = parts(groups[0]), charged = parts(groups[1]);
      if (fast.length !== 1 || charged.length !== 2) throw Error('move groups');
      const species = txt(slot);
      if (!species) throw Error('species label unavailable');
      const cp = cpRows.length === 1 ? Number(txt(cpRows[0]).split(':')[1]) : null;
      if (cp !== null && (!Number.isSafeInteger(cp) || cp<0 || cp>99999))
        throw Error('cp observation invalid');
      const marks = q(slot.parentElement.parentElement,'img[alt]').map(i=>i.alt)
        .filter(x=>x==='shadow'||x==='purified');
      return {species, cp, moves:[...fast,...charged], marks};
    })};
  });
  if (players.length !== declaredPlayers ||
      players.flatMap(p=>p.slots).length !== q(root,'h5').length)
    throw Error('participant or slot count incomplete');
  // Preserve each rendered score row as a raw observation. No inference of
  // game order, selected Pokémon, result confirmation or bye-as-played.
  const rounds = q(root,'section')
    .filter(s=>/^Round \d+$/.test(txt(s.querySelector('h3'))))
    .map(s=>({round:Number(txt(s.querySelector('h3')).split(' ')[1]),
      rows:[...s.children].filter(e=>visible(e)&&e.tagName!=='H3')
        .map(e=>txt(e).split('\n').map(x=>x.trim()).filter(Boolean))}));
  return {provider:'dracoviz',nativeTournamentId:route[1],title:txt(title[0]),
    declaredPlayers,players,rounds,bracketCoverage:rounds.some(r=>r.rows.length)?'visible_rows':'not_observed'};
}
if (typeof module !== 'undefined') module.exports={captureDracovizVisible};
