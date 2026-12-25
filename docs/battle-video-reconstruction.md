# 録画の前後の観測から通常技の命中回数を調べる

[オフライン計測](battle-video-offline.md)の観測ファイルと、同じ動画を見て作成したシナリオを使う。以下は合成テスト用の例。自分の手元にある録画にもこの個体が出たという意味はない。

## 入力

次の例を `scenario.json` として用意する。`gamemaster_sha256` に試合当時のローカル技データのSHA-256を指定する。未指定なら復元結果は `unverified`、内容不一致なら計算を停止する。録画との対応を確かめるにはシナリオの `source_identity` に計測結果と同じ識別情報を入れる。

```json
{
  "schema": "battle_video_inference_scenario_v1",
  "cp_cap": 1500,
  "roster": {
    "self": {
      "a": {"species":"quagsire","fast":"WATER_GUN","charged":["AQUA_TAIL","STONE_EDGE"],
            "ivs":{"attack":0,"defense":15,"hp":15},"level":28.5,"cp":1476,"initial_energy":0}
    },
    "opponent": {"b":{"species":"azumarill","cp_candidates":[1499]}}
  },
  "windows": [
    {"from_ms":0,"to_ms":1500,"kind":"steady","turn_budget":3,"self":"a","opponent":"b",
     "stages":{"self":[0,0],"opponent":[0,0]},"phase":{"self":"ready","opponent":"ready"}}
  ],
  "hp_tolerance": 0,
  "charge_tolerance": 0,
  "radial_energy_calibrated": true,
  "reconstruction": {"rules":"current","start_turn":0,"hp_calibrated":true,"actions":[]}
}
```

- 誤差0は合成試験用。録画では端末別の校正に基づく誤差を0〜1の割合で指定する。校正していないHPは `hp_calibrated`、可視ゲージは `radial_energy_calibrated` を false にする。円の塗りの深さをそのままエネルギーに置き換えない。満表示はその技のコスト以上とする。
- 選出した両側各3体までを登録する。相手の通常技が分からなければ `fast` を省略する。候補を絞れる場合だけ `cp` または `cp_candidates` の片方を指定する。スタート時の残HPとEは省略すると不明。初手の満タンを確認できた場合に限り `initial_hp_points` を `"full"` にする。
- 各窓の始点と終点には、実際に観測した安定時の時刻をミリ秒で指定する。対戦中の経過ターン数が明確な窓だけを連続して指定し、合計1〜60Tにする。開始時の能力段階は両側とも必須。通常技の途中か不明なら `phase` を省略する。最初に発動待ちのゲージ技がない箇所から始める。
- `start_turn` は最初の観測の試合内T。`actions` の `turn` はその直後を1とする区間内T。区間内のゲージ技入力、交代、ひんし補充をすべて指定する。通常技の入力と待機が不明な箇所では両方を検討する。例えば `{"turn":9,"side":"self","type":"charge","move":"AQUA_TAIL","shielded":true}` はT9入力、T10発動。盾と演出でTを増やさない。達成度は `chargeFraction:[下限,上限]`、追加効果の有無は `effectApplied` で制約できる。盾の残数は `shields`、開始時の交代制限は `switch_lock` に両者の値を指定する。省略時は各2枚まで、開始時の交代制限なしと仮定する。
- T0を観測に対応させた場合、開始時のHPと元時刻をT0に表示する。最初の行動はT1。同時にゲージ技を入力した場合も、成立の条件に指定された盾を受け手の発動Tに表示し、消費と発動順は保留する。
- 通常交代は `switch`、ひんし補充は `replace`、ゲージ技終了直後の交代は `post_switch`。ゲージ技の効果を処理し、直後の交代を反映してから、保留中の通常技を交代先に当てる。使った技と獲得Eは交代前の攻撃者に残す。交代先は `slot` に開始時の場を0、残りを名簿順で1、2とする。任意交代には `cooldown` も指定する。交代制限は区間内の進行Tで数えるため、演出中の実時間が必要な場面では別区間から再開する。窓の名簿IDは始点の場、交代を含む終点の測定値は交代先に対応させる。
- 長い試合は `reconstruction` を `{"segments":[{"rules":"current","first_window":0,"last_window":0,"start_turn":0},{"rules":"current","first_window":2,"last_window":3,"start_turn":153,"initial":{"self":{"a":{"energy":20}}}}]}` のように分ける。窓番号は0始まりで終端を含む。各区間の条件は独立して指定する。窓0以外から始める場合は最初のHP/Eを引き継がない。間の未解析区間や経過T数に幅がある窓には推定Tを置かない。

## 出力と判定

```sh
python tools/battle_video_infer.py observations.json scenario.json --gm gamemaster.json --output inference.json
python tools/battle_video_review.py observations.json --scenario scenario.json --gm gamemaster.json --output review.json
```

`inference.json` の `reconstruction.privateHp` は区間内Tごと、各側の場の残HP候補。後の観測と両立した経路だけを残す。ひんしの直前は倒せる範囲の全HPを許す。個体が異なっても残HPだけ一致する場合がある。複数区間では `reconstruction.segments` 内の各要素に同じ形式で入る。実数候補は端末内の確認用に限る。

画面には `review.json` を取り込む。`count` は全経路の命中回数の下限と上限。`startTurns`、`hitTurns`、`cancelTurns` は全経路で共通したTのみ。回数が一致しても時刻が異なる場合がある。元動画時刻は実測のアンカーがあるTだけを表示する。

`ok` は与えた条件の範囲で探索完了。解なしは `conflict`、上限到達は `truncated`、版不明は `unknown_rules`。対象外の特殊フォームや、[公式説明](https://pokemongo.com/en/news/pvp-updates2026)にある旧版の処理順の揺れは `unsupported` として自動補完を保留する。1体につき個体候補1024件まで、探索量は既定10万、`limit` 上限25万。

`tools/battle_video_score.py` の `conditional_reconstruction` は独立ラベルと開始・終了が一致した注記付き区間を対象とする。範囲だけの回答、未出力、時間の異なる区間は完全一致にならない。人の注記を含むため、自動精度の合格率とは別に集計する。実録画での精度と端末ごとの校正は別途検証が必要。
