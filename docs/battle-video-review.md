# 試合を選んで録画を振り返る

## 操作と受入

大会タブから「保存した相手・試合から選ぶ」を開き、例として第2セットの第1試合だけを選ぶ。「録画を振り返る」で手元の解析ファイルを開き、映像時刻・HP・左右のゲージの見た目・不明箇所を確認する。候補は条件付きの表示に限定する。選出と試合中の判断を分け、局面から次の一手を比較する。保存は明示操作で行い、選択を戻せば同じ記録から読み直せる。従来の動画メモ、資料の紐づけ、分析、対戦練習は残す。

- 初めて使う人には、試合を1件選ぶこと、動画の送信が不要なこと、未保存状態を明示する。
- 再開時は選択したセットと試合の保存結果を開く。同名の別人に引き継がない。
- 大量の記録では既存の絞り込みとページ送りを使う。一度に表示するのは1件の局面に絞る。
- 違うファイル、破損、矛盾、記録の変更では既存結果を消さない。複数選択で一括上書きしない。
- 障害や再ログイン時に古い応答を採用しない。別の利用者に録画の内容を見せない。

録画担当は同意と停止を経て保存した端末の原本を維持する。オフライン処理が出力する観測と計算候補を大会記録側が受け取り、既存の所有者・試合参照を検証する。統合はこのブランチで行う。対戦記録・BOX・外部AI向けの出力に解析や試算を書き戻さない。公開試験には合成ファイルだけを使う。320pxと390pxのブラウザ、実機、精度評価、配備は別々に判定する。

## 手元で準備する

[オフライン計測](battle-video-offline.md) の手順で observations.json を作る。縦長9対20の実験用設定は JSON に `{"detector":"portrait_v1"}` とだけ記述し、ローカルに NumPy を用意する。360×800、720×1600、1080×2400 用。バーの外枠と円形ボタンの輪郭を探す。対応外の画面・表示の重なり・ダメージ演出では誤読や欠測がある。左右の塗りの深さはエネルギー換算に使用しない。

```sh
python tools/battle_video_review.py measurements/observations.json --output review.json
python tools/battle_video_review.py measurements/observations.json --scenario scenario.json --gm gamemaster.json --output with-candidates.json
```

録画の一部を扱う場合は計測時に --start-ms と --end-ms を指定する。複数の試合は別の範囲で扱う。シナリオを指定すると同じ入力から既存エンジンを再実行する。シナリオは仮定を含む。対戦当時の版との一致、映像と手入力の対応、試合の選択は別途照合が要る。URLだけで動画を取得しない。ファイル名、原本のハッシュ、音声・画素、個人名を解析の受渡しに入れない。

### 注記と再戦の条件

`--annotations annotations.json` では、計測出力と同じ `source_identity` と、元のPTS順に並べた `events` を渡す。各要素は `[元PTS, "self" または "opponent", 動作]`。動作は fast_start、fast_hit、fast_cancel、switch、shield。結果だけは `[元PTS,"result","win"]` の形で win、loss、draw、interrupt、unknown のいずれか1つを末尾に置く。計測済みフレームを使う。開始時点の命中は直前の区間に含める。目視した注記と自動候補は分ける。

`--scenario` と `--gm` に加え、任意の `--practice practice.json` で区間末の条件付き1対1を計算する。次の例は合成試験用。source_identity は対象の observations.json と同じオブジェクトに、end_pts は選んだ区間の最終フレームの元PTSに置き換える。

```json
{
  "source_identity": {},
  "end_pts": 0,
  "initial": {
    "self": {"hp":158,"energy":9,"shields":1},
    "opponent": {"hp":190,"energy":11,"shields":1}
  }
}
```

双方の技・個体値・レベル・CPをシナリオで明示する。通常技の回数が仮定下で各1候補、能力変化が両者とも [0,0]、HPとエネルギーが計算範囲内、自分の盾が1枚の例に限る。範囲に含まれることだけでは、その組合せが実際に起きたと証明できない。両者行動可能、控え・交代・進行中の技なしと仮定する。ローカルの対戦エンジンで最初のゲージ技に盾を使う場合と使わない場合の2通りを試す。相手は盾を使えれば使い、ゲージ技は使用可能になり次第使う。対象外の状態で停止した場合は前提を確認するか、練習を付けずに観測だけを開く。実戦の勝敗・選出は変わらない。

名前や原本は送信しない。明示保存すると、時系列、技や種族・数値の仮定、比較結果、選んだ時点と相談項目をその所有者の記録に保存する。ファイルの出所や計算結果の真正性は画面やサーバーで証明できない。手元で生成したものを使う。原本の照合は同じバイト列を確認するためのもの。動画の選択と照合は端末内で行い、128 MiB超の原本は別プレイヤーで時刻を確認する。

### 許諾済み配信の手動区間

処理可能な原本と許諾を確認できる場合だけ、終了時刻を指定してローカルで計測する。次の例は最初の30秒に2区間を指定する場合。source_identity は上記と同様に指定する。

```json
{"schema":"battle_video_segments_v1","local_processing_permitted":true,
 "source_identity":{},"segments":[["match",0,8000],["non_battle",8000,12000],["match",12000,30000]]}
```

`python tools/battle_video_stream.py observations.json segments.json --output-dir reviews` は手動指定の各試合に1件の解析JSONと、元PTS・試合内時刻を持つ索引を作る。区間は先頭を含み末尾を含まない。空白・重複はエラー。非対戦は non_battle、判定不能は unknown と明記する。自動境界検出・映像書き出し・URL取得は行わない。

### 独立採点の手順

非公開フォルダに ledger.json と、各 game の名前の子フォルダを用意する。同じ試合の再掲や再圧縮には同じ game を割り当て、1件だけ採用する。同一収録に共通の session、元動画の派生物に共通の family を割り当てる。IDは外部に出さない。別ファイルの重複は台帳作成時の確認に依存する。

```json
{"schema":"battle_video_ledger_v1","tolerance_us":50000,
 "games":[{"game":"example","session":"s1","family":"f1","label_version":"v1",
 "split":"development","window_ms":[0,5000],"strata":["synthetic"]}]}
```

1. 出力を見る前に子フォルダ内の labels.json を確定する。採点器の独立ラベル形式に source_identity を含める。手動HUDは measurement_ref と採点区間を必須とし HP 3pp、ゲージ6ppに固定。言語、画質、機種群、勝敗、演出、音声有無などを strata で記録する。
2. development、calibration、frozen をセッション別に分ける。frozen は real、human_blind、adjudicated のすべてが true かつ used_for_tuning が false の場合だけ。これらは申告なので第三者が検証する。調整に使った素材は以後 development に移す。
3. `python tools/battle_video_benchmark.py private` の出力を予測前に別の変更履歴へ保管する。後で再生成した値は事前固定の証拠にならない。
4. 各子フォルダに同じ録画・時間範囲の features.json と、必要に応じて observations.json、inference.json を置く。該当区間に予測がない通常技は不一致扱い。
5. `python tools/battle_video_benchmark.py private --seal "$SEAL" --revision "$(git rev-parse HEAD)" --split frozen --output cohort.json` で各試合、項目別の分母と一致数、未知点の断定、イベント誤差、層別件数を確認する。Wilson区間は各点を独立と仮定した参考値で、同一試合の観測間の相関を補正しない。30件や点推定だけで自動合格にしない。

### 合成試験を再現する

Python 3.11以降、NumPy、FFmpeg、Node 22以降とChromiumを利用する。テスト環境で実行し、未使用の出力先を指定する。

```sh
python3 -m unittest discover -s tests -p 'test_battle_video_*.py'
PYTHONPATH=tests python3 -m unittest test_tournament_record_selection test_tournament_registry test_box_first_curator
out=$(mktemp -d)
EXPORT_SYNTHETIC_REVIEW="$out/example.json" PYTHONPATH=tests python3 -m unittest test_battle_video_pipeline.PipelineTests.test_bars_feed_both_tools_without_timestamp_conversion
TEST_VIDEO_REVIEW="$out/example.json" node tests/browser_tournament_record_selection.cjs
node tests/browser_tournament_record_selection.cjs
STRATEGY_CHROMIUM_PATH=/usr/bin/chromium node tests/browser_party_manual_iv_persistence.cjs
```
