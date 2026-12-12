"""Minimal browser form for an owner-authored match observation."""

MATCH_RECORD_PAGE = '/app/match-record'

HTML = """<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>対戦記録</title>
<style>
body { margin: 0; background: #f2f6f5; color: #203833; font: 16px/1.5 system-ui,sans-serif; }
main { max-width: 34rem; margin: auto; padding: 1rem; }
form { display: grid; gap: .75rem; background: white; padding: 1rem; border-radius: .8rem; }
label { display: grid; gap: .25rem; }
input, select, textarea, button { box-sizing: border-box; width: 100%; min-height: 44px; padding: .5rem; font: inherit; }
button { cursor: pointer; }
.actions { display: flex; flex-wrap: wrap; gap: .5rem; }
.actions button { flex: 1 1 8rem; }
dd { margin: 0 0 .5rem; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
</head>
<body><main>
<a href="/app/party">← パーティ作成</a>
<h1>対戦を1戦記録</h1>
<form id="record-form">
  <label>接続キーまたは認証トークン<input id="record-key" type="password" autocomplete="off"></label>
  <label>記録ID<input id="record-id" maxlength="80" required></label>
  <label>対戦日<input id="played-at" type="date"></label>
  <div><label for="outcome">結果</label><select id="outcome"><option value="">未入力</option><option value="win">勝ち</option>
    <option value="loss">負け</option><option value="draw">引き分け</option><option value="interrupted">中断</option></select></div>
  <label>メモ<textarea id="notes" maxlength="4000" rows="3"></textarea></label>
  <div class="actions"><button id="save" type="submit">保存</button>
    <button id="load" type="button">このIDの記録を確認</button></div>
</form>
<p id="result" role="status"></p>
<dl id="stored-record" hidden>
  <dt>記録ID</dt><dd id="stored-id"></dd>
  <dt>対戦日</dt><dd id="stored-date"></dd>
  <dt>結果</dt><dd id="stored-outcome"></dd>
  <dt>メモ</dt><dd id="stored-notes"></dd>
</dl>
</main><script>
const field = id => document.getElementById(id);
const form = field('record-form');
const key = field('record-key');
const id = field('record-id');
const result = field('result');
const stored = field('stored-record');
let credential = '';
let busy = false;
if (globalThis.crypto?.randomUUID) id.value = crypto.randomUUID();

async function recordRequest(payload) {
  if (busy) return;
  const nextKey = key.value.trim();
  if (nextKey) credential = nextKey;
  key.value = '';
  stored.hidden = true;
  if (!credential) {
    result.textContent = '接続キーまたは認証トークンを入力してください。';
    key.focus();
    return;
  }
  busy = true;
  field('save').disabled = field('load').disabled = true;
  result.textContent = '';
  try {
    const response = await fetch('/app-api/match-record', {
      method: 'POST', credentials: 'omit',
      headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + credential},
      body: JSON.stringify(payload),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (response.status === 401) credential = '';
      throw new Error(data.error || (response.status === 401 ? '認証を確認してください。' : '対戦記録を利用できません。'));
    }
    if (data.record) {
      result.textContent = '記録を取得しました。';
      field('stored-id').textContent = data.record.battle_id;
      field('stored-date').textContent = data.record.played_at || '未入力';
      const outcomes = {win: '勝ち', loss: '負け', draw: '引き分け', interrupted: '中断'};
      field('stored-outcome').textContent = outcomes[data.record.outcome] || '未入力';
      field('stored-notes').textContent = data.record.notes || '未入力';
      stored.hidden = false;
    } else {
      result.textContent = data.created ? '保存しました。' : '同じ内容が保存済みです。';
    }
  } catch (error) {
    result.textContent = error.message;
  } finally {
    busy = false;
    field('save').disabled = field('load').disabled = false;
  }
}
form.addEventListener('submit', event => {
  event.preventDefault();
  recordRequest({record: {
    battle_id: id.value, source: 'manual',
    played_at: field('played-at').value || null,
    outcome: field('outcome').value || null,
    notes: field('notes').value.trim() || null,
  }});
});
field('load').addEventListener('click', () => {
  if (id.reportValidity()) recordRequest({battle_id: id.value});
});
</script></body></html>"""
