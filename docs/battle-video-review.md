# 試合を選んで録画を振り返る

## 操作と受入

### 録画に結び付ける3対3の練習

保存した試合を1つ選び、たとえば最初の交代後に別の手を打ったらどうなるかを確認する。時系列の注記から該当時刻へ移り、仮定した編成、未確定の行動、観測との一致を確認する。複数の候補があれば自分で選ぶ。その時点で使える行動を選び、同じ条件のまま別の手と比較する。結果を残すときだけ練習履歴に保存する。

- 初回は録画の取り込み手順を示し、3対3の前提が足りない時も従来の時系列と1対1を使えるようにする。
- 再開時は同じ試合・同じ解析に対応した履歴を表示する。件数が多い時は局面を選んで絞り込む。
- 連打と誤選択では重複を防ぎ、別試合への切替・通信エラーでは以前の応答を混ぜない。試算から元の映像時刻に戻れるようにする。
- 観測の欠落、計算の矛盾、データ版の違いで推定が成立しない場合は、該当箇所と再開条件を示す。実戦の結果・外部分析への送信内容には加えない。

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

3対3は `python tools/battle_video_review.py measurements/observations.json --gm gamemaster.json --team team.json --output review.json` で準備する。通常技の回数とエネルギーの制約があれば `--scenario scenario.json` を併用する。計測した同じ素材・同じ対象範囲の先頭を、行動前で交代時計・進行中の技がない起点と仮定する。途中の局面は先頭からの手順を再計算して選ぶ。映像だけから個体値・技構成や相手の見えない手持ちを確定する機能はない。

team.json には以下を入れる。

- `source_identity` はこの計測結果と同じオブジェクト。先頭のフレームの元PTSを `start_pts` に入れる。`shields` は自分と相手の残数を順に並べる。
- `teams` は自分3体と相手3体を先発、控え、控えの順に入れた2配列。1体は例として `{"species":"quagsire","fast":"WATER_GUN","charged1":"AQUA_TAIL","charged2":"STONE_EDGE","atk":0,"def":15,"hp":15,"level":28.5,"cp":1476,"energy_points":0}` 。hp は個体値、残りHPは省略時に満タンになる hp_points を使う。buffs は攻撃・防御の段階で既定は [0,0]。選ばなかった自分の3体は任意の `reserves` に入れる。
- 通常ターンが連続した区間なら `end_pts` を指定する。500ミリ秒刻みの各時刻から75ミリ秒以内の実フレームを使い、両者の行動を未確定にして合法候補を調べる。入力ファイルの例は tests/test_battle_video_pipeline.py で合成動画から生成できる。
- ゲージ技・盾・強制交代などの時刻が分かる場合は end_pts を外し、`steps` に `[元PTS,自分の手,相手の手]` を時系列順で並べる。手は fast、wait、charge_0/1、switch_0/1/2、shield_yes/no のいずれか、候補の配列、または未確定の null。手順は1判断ごとに指定する。通常技の予備動作中や相手の盾選択中に自分が動けなければ wait。窓の両端も判断時刻にそろえる。
- 端末で試合と時刻を確認し明示保存した後、「この局面を照合」を押す。保存した仮定・時系列・行動だけを同じサービス内の既存エンジンで計算する。端末で選んだ動画・音声は送らない。既知の相手CP・技・選出に矛盾する保存は受け付けない。演習履歴は同じ利用者・編成・試合・解析に限定し、直近40件を表示する。計算版が変わると再開には同じ版で再解析が必要。

通常ターンごとの時刻誤差と連続する誤差の合計を±150ミリ秒、ゲージ技の演出を1回10±3秒とした暫定判定で、実録画での妥当性は未検証。交代・演出は通常ターンから切り離す。読み取れたHPを±3ポイント、手順の間は変化前後の範囲と照合する。発動順の同率は初回の両順序を試す。2度以上の同率や確率による能力変化、24候補や分岐追加64回を超える探索、欠落した時刻は未確定とする。候補を選んだ後の再戦は乱数を固定した試算。実際の対戦の乱数や結果を推測して記録に反映することはない。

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

### 判断を比較して、次に試す手を決める

1. 試合を1件選び、保存した振り返りから時系列の局面を選ぶ。「この局面を分析」で確認できるのは記録の結果と映像上の根拠。HPの変化は前後2秒以内、欠測・交代・終了をまたがない測定に限定する。時刻から元の映像を見直せる。
2. 条件をそろえて手を比較する時は、3対3の候補を選び、必要なら練習を保存してから分析する。直前の判断では仮定した相手の同時行動を固定する。今から試せる手は合法手のみ。比較の続きは公開情報を使う既存CPUで計算する。試算の違いだけで敗因や相手の意図を確定しない。
3. 自分の選出外3体が指定されていれば、相手の仮定した3体・順序を固定し、自分の全20組と各先発の60通りを計算する。各組の残り2体の順は元の順序を保持する。双方全快・盾2枚・エネルギー0からの単一試行。選出画面では選んだ組み合わせの結果を確認する。時間切れ・未対応は勝敗に換算しない。
4. 「詳しく聞く」で同じ計算結果を掘り下げる。質問一覧または端末内のキーワード分類を使う。文章の自由生成や外部AIへの送信、モデル学習は行わない。相手の意図は仮説と手掛かりを分けて読む。「相談を保存」でサーバーが同じ試合・練習・計算を照合してから、質問の種類、選んだ組、根拠、計算結果を保存する。
5. 「保存した相談」から同じ局面を開き、「次に何を練習する？」で1手を選択する。比較の条件や結果を確認し、別の練習として保存できる。記録や解析を取り違えた場合、版が異なる場合は計算を継続できない。履歴で保存時の結果を確認し、同じ版で局面を選び直す。

### 配信から1試合を選ぶ

大会の試合を1件だけ選び、「録画を振り返る」→「YouTube配信を振り返る」を開く。配信と自分の記録が一致するかは人が確認する。URLで表示できる映像を解析・保存できるとは限らない。

1. 配信URLと見たい時刻を秒で指定する。通常の視聴リンクが開くのはリンクを押したときだけ。URLと時刻だけで動画を取得しない。許諾がなければここまでで使える。
2. ローカルでの解析が許されている場合は、URLと手元の素材が同じ配信かを確認する。途中から始まるMP4なら「ファイル先頭の配信時刻」を入力する。59.5秒から始まるファイルの12秒は配信71.5秒。再編集で途中が飛ぶ場合、一定のオフセットを共有できる部分に限って扱う。
3. 確認欄にチェックし、MP4または手元で作成した playlist.json を選んで「端末内で試合を探す」。試合・対戦外の候補と判定不能な時間帯を確認する。対象の試合だけを開く。映像は端末内で再生する。自動境界がずれた場合、解析したMP4の開始秒・終了秒を手動指定できる。
4. 時系列から配信時刻、ファイル内の再生位置、試合内時刻と元PTSを照合する。端末内で区間の終わりまで再生した場合や区間外へ移動した場合は停止して区間の先頭に戻る。許諾のチェックを外すか、URLや素材を変えると端末の動画と未保存の区間を閉じる。保存した記録は残る。視聴リンクの秒未満は切り捨てる。保存後にURLは残らない。再度リンクが必要な場合は、表示した時刻と配信URLを入力する。
5. 対象の試合を確認して「振り返りを保存」。目視の注記や相手の編成などの仮定が足りない場合でも、映像上の変化を確認できる。編成と手順の前提を付けた試合は上の3対3・相談と同じ手順で練習する。

再生バーで移動して観測フレーム上に停止すると時系列の選択も移る。観測と観測の間で止めた場合は、その近くの観測へ移るか、元の選択に戻してから保存する。再生中や時刻がずれた状態では保存できない。配信画面の位置が合わずHPの変化を一度も確認できない場合は全体を判定不能とする。

ブラウザでのMP4計測は、WebCodecsと暗号化されていない単一のH.264映像、先頭の表示時刻が0、編集で隠した区間なし、128 MiB以下のファイルを想定する。音声は読み取らない。縦9対20の対戦画面が全高に収まる場合に、横位置を指定して約0.5秒ごとにHPバーの外枠と色を検査する。左右のゲージ、技の開始・主体、盾や勝敗は自動確定しない。未対応形式や配信レイアウトでは手元のFFmpeg計測と領域校正、または手動時刻を使う。

判定は、双方のHPを4回以上読み取れ、1.5秒以上続き、片側が3ポイント以上低下した区間を候補にする。短い遮蔽を許し、長い非表示後のHP回復を境界候補にする。長い演出・交代・高HPでの中断・リプレイ表示では分割や結合を誤る可能性がある。画面の表示がないだけで対戦終了や勝敗は決まらない。区間の出力は試合の時刻を保持した解析JSON。配信用の動画ファイルの切り出しやモデルの訓練は行わない。

### 手元で自動候補と時刻一覧を作る

FFmpegとNodeを用意し、上記の計測出力を使う。次の例では配信開始から60秒後のファイルを指定する。先頭からの場合は source_offset_ms を0にする。source_identity は対象の observations.json と同じオブジェクトを指定する。

```json
{"schema":"battle_video_segments_v1","local_processing_permitted":true,
 "source_identity":{},"source_offset_ms":60000}
```

```sh
python tools/battle_video_stream.py observations.json plan.json --auto --output-dir reviews
```

出力先は新規フォルダにする。index.json はファイル内と配信上の境界、各 game-XX.json は1試合分の振り返り、playlist.json は端末で選択する一覧。候補0件でも判定不能区間を確認する。計測の end_ms を省略するときはファイルの duration_s が必要。長時間の素材は対象範囲を絞り、観測数を調整する。

編成・行動を試算する場合は、計画に `match_inputs` を追加する。試合順に1要素ずつ、仮定がない試合は空のオブジェクトを置く。該当要素にはファイル内のミリ秒境界 `window_ms` と、同じ source_identity と元のPTSを持つ `team`、`annotations` などを直接指定し、計算には `--gm gamemaster.json` を付ける。第2試合だけに前提を与える合成例は tests/test_battle_video_stream.py にある。異なる範囲への注記流用は拒否する。1回の出力で全試合が同一素材の照合値を共有する。その照合値はファイルの真正性や利用許諾を証明するものではない。

自動検出した境界や素材の終了時刻に1ミリ秒未満の端数がある場合は、一覧全体をマイクロ秒単位で出力する。この場合、index.json の `file_window_us` をそのまま `window_us` に使う。配信時刻は `source_window_us`、試合一覧の形式は `battle_video_playlist_us_v1`。時刻を丸めて別の試合の注記を付けないよう、ミリ秒形式との混在は受け付けない。

### 許諾済み配信の手動区間

処理可能な原本と許諾を確認できる場合だけ、終了時刻を指定してローカルで計測する。次の例は最初の30秒に2区間を指定する場合。source_identity は上記と同様に指定する。

```json
{"schema":"battle_video_segments_v1","local_processing_permitted":true,
 "source_identity":{},"segments":[["match",0,8000],["non_battle",8000,12000],["match",12000,30000]]}
```

`python tools/battle_video_stream.py observations.json segments.json --output-dir reviews` は手動指定の各試合に1件の解析JSONと、元PTS・試合内時刻を持つ索引・一覧を作る。区間は先頭を含み末尾を含まない。空白・重複はエラー。非対戦は non_battle、判定不能は unknown と明記する。手動指定と --auto は併用しない。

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
EXPORT_SYNTHETIC_STREAM="$out/stream.json" PYTHONPATH=tests python3 -m unittest test_battle_video_stream
TEST_VIDEO_STREAM="$out/stream.json" node tests/browser_tournament_record_selection.cjs
TEST_VIDEO_COMPARE=yes TEST_VIDEO_STREAM="$out/stream.json" node tests/browser_tournament_record_selection.cjs
EXPORT_SYNTHETIC_WIDE="$out/wide.mp4" PYTHONPATH=tests python3 -m unittest test_battle_video_stream.StreamTests.test_right_hand_picture_vfr_and_interleaved_audio
TEST_VIDEO_WIDE=1 TEST_VIDEO_STREAM="$out/wide.mp4" node tests/browser_tournament_record_selection.cjs
node tests/browser_tournament_record_selection.cjs
STRATEGY_CHROMIUM_PATH=/usr/bin/chromium node tests/browser_party_manual_iv_persistence.cjs
```
