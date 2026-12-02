# ミミッキュの「ばけのかわ」 Phase 1

調査日 2026-12-02。厳選アプリの実装比較、公開資料によるゲーム仕様の照合、固定ゲームデータを使う合成再現を実施した。Phase 1の成果物は本書と `tools/test_mimikyu_disguise_phase1.cjs`。

## 調査対象

| 対象 | 調査時点のHEADまたは統合先 | 結果と引き継ぎ |
| --- | --- | --- |
| 厳選アプリ `origin/main` | `e03d35f47c8f93b3f282820432a54f95e5167014` | 作業ルールと共通修正の起点。現行の不足分析、パーティ評価、Sandbox、厳選・読み取りアプリ連携を照合した。 |
| PR #126 | `fbef9c977e64dc5cb5e8879a645506ef6ef16c7b` | Open。未来メタ予測と仮仕様表示、比較用の相手シールド＋1を保持。追跡中のHEADに対するPR起点のActionsは取得できた12本が成功。［[実装報告](https://github.com/jagaimoUK/pokemoniv/pull/126#issuecomment-7054245836)／[最新引き継ぎ](https://github.com/jagaimoUK/pokemoniv/pull/126#issuecomment-7077184187)／[Actionsの一例](https://github.com/jagaimoUK/pokemoniv/actions/runs/45007764345)］ |
| PR #123 | `2542fd7a6220e5071d0dcf02675cade76b8d2d6d` | Open、Draft。3対3と6→3の実験コードはこのHEADにある。取得できたPR起点のActions 13本が成功。［[対戦UIの引き継ぎ](https://github.com/jagaimoUK/pokemoniv/pull/123#issuecomment-7062209768)／[最新引き継ぎ](https://github.com/jagaimoUK/pokemoniv/pull/123#issuecomment-7077183523)］ |
| PR #124 | HEAD `bcf5c4226842070884e4fa7d0789898c09391c4a`、統合コミット `da94ce1cd6b38206ce4f48225ce59d59d02fe66f` | 旧ベースへマージ済み。旧ベースの先端は `8c9f50ad9bd1c79c724270d88773dabea48440c2`。現行機能は `main` に #137（`52293917bf9acbfbd6fb5096a40be013aa118d00`）で統合され、後続変更が入っているため `main` のコードを確認した。引き継ぎの手書きHEADには誤記があり、GitHubのHEADとGitの取得結果を採用した。［[最終引き継ぎ](https://github.com/jagaimoUK/pokemoniv/pull/124#issuecomment-7129470253)／[mainへの統合](https://github.com/jagaimoUK/pokemoniv/pull/137)］ |

既存3作業ツリーの未コミット変更は検出されず、Phase 1用の作業ツリーを `origin/main` から作成した。対象3PRおよび旧統合先の `AGENTS.md` を正本と比較した。対象PRの版は少なくとも正本の強化された作業開始ルール・後続設計書参照指示より古い。ルール同期の変更は加えていない。正本の設計書第2章「全15問の確定仕様」、第3章、第5章「残る技術検証」、第8章を参照した。既存結果の保持、差分計算後の再集計、Web推薦と実際のGO操作の分離を接続条件とする。［[作業ルール](https://github.com/jagaimoUK/pokemoniv/blob/e03d35f47c8f93b3f282820432a54f95e5167014/AGENTS.md)／[設計書](https://github.com/jagaimoUK/pokemoniv/blob/main/docs/mega-iv-selection-cross-app-design.md)］

本番の公開 `/health` は `ok: true` を返したが `commit` は空だった。公開 `/app` はナビゲーション差し込み欄を実際の空欄に置換すると、#160統合コミット `62aa0a1312cc1ebd7fc4c3f3add95c959b6cc306` と同じ `main` の画面ソースにバイト単位で一致した。公開 `/app/party` も同じコミットの画面ソースと一致。稼働コンテナ全体のSHA、認証後の機能、実行中のエンジン設定は未確認。#160以降の `main` 差分は作業ルールとデプロイ手順書のみ。追跡したGit履歴では、#126の未来メタ機能と #123 の3対3実験経路はこの本番相当のコードに入っていない。［[GCEのデプロイ手順](https://github.com/jagaimoUK/pokemoniv/blob/main/deploy/compute-engine/TERMUX_DEPLOY_GUIDE.md)／[旧本番調査](https://github.com/jagaimoUK/pokemoniv/pull/160#issuecomment-7272853160)／[公開ヘルス](https://pokemoniv-web.duckdns.org/health)］

## ゲーム仕様と計算上の判定

公開根拠は、[Play! Pokémon公式告知](https://www.pokemon.com/us/news/battle-with-mimikyu-in-the-play-pokemon-pokemon-go-championship-series)、[Pokémon GO対戦アップデート](https://pokemongo.com/news/pvp-updates-competitors-cup-2026)、[公式既知問題の2026-10-08版](https://niantic.helpshift.com/hc/hi/6-pokemon-go/faq/5505-new-pvp-battle-system-known-issues/?l=ja&s=gyms-battle)、[Pokémon GO Hub](https://pokemongohub.net/post/meta/mimikyu-pvp-battle-mechanic-in-pokemon-go-explained/)、実戦参加者の[HP1報告](https://www.reddit.com/r/TheSilphArena/comments/1xt4bhw/mimikyu_shield_ko/)、[能力変化の比較](https://www.reddit.com/r/TheSilphArena/comments/1ue6q92/can_mimikyu_get_double_debuffed_after_one_attack/)、[GOロケット団の録画付き観察報告](https://www.reddit.com/r/TheSilphArena/comments/1sfq36h/mimikyu_disguisedtobusted_transition/)を参照した。録画付き投稿とGBLの[録画付き投稿](https://www.reddit.com/r/pokemongo/comments/1uetxd9/mimikyu_basically_has_3_shields_in_the_gbl/)は投稿者の観察を参照した。録画フレームからHPを独立計測していない。GameMasterはPvPokeの固定データであり、Pokémon GOサーバーの数値を直接示す資料とは証拠の出所が異なる。

| ID | Pokémon GO側の根拠 | 固定データでの計算結果 |
| --- | --- | --- |
| M-01 | 公式が最初のシールド未使用のゲージ技を発動条件と説明。通常技のみで発動する根拠なし。 | みずでっぽうのダメージは通常どおり、発動なし。 |
| M-02 | 最初のシールド未使用ゲージ技で保護することは公式説明で確認。 | 初回で `mimikyu_busted` へ変化。 |
| M-03 | 公式の発動条件から通常シールド時の温存を確認。GOロケット団の報告も一致。 | 通常シールド2枚を使った後も発動可能。残数0では追加の通常シールド使用不可。 |
| M-04 | **仮仕様は1 HP。** GO Hubの本文に0と1の両記述があり、GBLでHP1時に倒れたという別の観察報告を照合した。HPの直接測定・公式の数値は未取得。 | 1 HP減少。 |
| M-05 | **仮仕様はHP1でひんし。** GBLの一次観察報告1件。HP1を確立した再現映像は未取得。 | ダメージ処理でHP0、ひんし原因はゲージ技。 |
| M-06 | 一度のみという公式の発動条件と整合。 | 二発目は通常ダメージ。特殊発動イベントは1件。 |
| M-07 | 防御が下がることは公式既知問題で確認可能。**−1の数値と実効防御倍率は仮仕様。** | 通常発動は固有−1、実効防御は元の4/5。発動済み開始の二重適用は下記参照。 |
| M-08 | 公式既知問題は、防御を下げるゲージ技の効果が実際に適用されると明記。サイコファングの実戦比較が両方の低下を支持。攻撃・自己バフ・確率効果と発動の順序は未検証。 | アシッドボムは被弾時点0、技の−2、フォルムの−1で最終−3。 |
| M-09 | 正確な重ね方、上限付近での切り詰め順、バフ後の戻り方は未検証。 | 技と固有の補正を順に適用して±4で切り詰める。追加アシッドボムで−4。 |
| M-10 | Bustedと固有低下の交代維持はGO HubおよびGOロケット団の観察報告と整合。通常補正との組合せの対人実測は未取得。 | `reset(true)` はBustedを保持し通常補正を消す再現が通過。simulateモードの交代入口には別経路がある。 |
| M-11 | CMP同値、HP1とゲージ技が重なる場合の詳細は未検証。 | 攻撃実数値が異なる二体で、高い側の先行を確認。真の同値と再試行時の乱数は未検証。 |
| M-12 | 通常技の最終ターンとゲージ技が重なる各条件は未検証。 | 指定した1ケースでゲージ技の後に通常技が解決。全ターン長・同時KOは未探索。 |
| M-13 | ミラーの観測映像は未確認。 | 双方が独立に一度ずつ発動。 |
| M-14 | 対戦毎の開始形態はGO Hubおよび公式の一戦単位の説明と整合。 | 同じオブジェクトで通常の新規戦闘を開始すると未発動・防御補正0に戻る。 |
| M-15 | うのみのミサイル等の例外を実機で未確認。 | エンジンは `instant` を通常シールドとばけのかわの両方から除外。既存データの疑似技をダメージ処理に直接投入して確認。 |

大会参加資格は能力仕様とは独立に扱う。2026 WorldsはCompetitors Cupを使用しミミッキュは対象外。Play! Pokémonの2026-11-16以降の競技ルールでは禁止リストから除外された。GBLの個別カップも開催時点の条件を使う。

数値を確定する対人試験では、Pokémon GOのフレンド対戦で攻撃側と防御側のCP・IV・技を固定する。通常技だけで残り1 HPと2 HPを作る二試行を設け、ミミッキュ側の「シールドを使う」選択を見送り、直後のHPとひんしを比較する。ゲージ技との境目には通常技を入力せず、処理待ちの通常技がないことを両画面の録画で確認する。防御補正は同じ通常技で、未発動、補正なしで発動、アシッドボムで発動、交代後に戻った時の各ダメージを比較する。該当段階で削り量が変わらない組み合わせは、技またはIVを選び直し、能力低下の表示文言だけで段階を確定しない。

## 現行エンジンとの差とPhase 2の最小変更案

1. 両GameMasterで、未発動のフォームは `charged_move_damage/protect`、Bustedは `trigger: none` と `nativeStatBuffs: [0,-1]`。現行データでは2回目の保護を防げている。保護判定と後段のフォルム変化が別条件のため、`Battle.useMove` のゲージ技処理で、発動可能なフォームか、シールドを使っていないか、除外技かを一度判定し、同じ判定からダメージ軽減・フォーム遷移・発動イベントを処理する。通常シールド残数を減らす処理は独立させる。［[Battle.js](https://github.com/jagaimoUK/pokemoniv/blob/e03d35f47c8f93b3f282820432a54f95e5167014/vendor/pvpoke/src/js/battle/Battle.js#L1279)］
2. 発動済み開始の再現では、`Pokemon.changeForm` と `Pokemon.reset` が固有−1を両方適用し、段階が−2になる。同じ個体・技設定のアクアテールは通常発動直後41、発動済み初期化直後50。実際のダメージ差を伴う。ミミッキュの固有段階を識別できる状態を個体の `activeFormId` と `nativeStatBuffs` から取り、初期化と再登場で一度だけ適用する。通常段階は履歴・入出力で区別する。上限時に通常段階が切り詰められるかは実測まで候補として保持し、別の合算方式へ全種を切り替えない。［[Pokemon.js](https://github.com/jagaimoUK/pokemoniv/blob/e03d35f47c8f93b3f282820432a54f95e5167014/vendor/pvpoke/src/js/pokemon/Pokemon.js#L1924)］
3. `Battle.setNewPokemon` はsimulateモードで通常の `reset()` を呼ぶ。回帰試験では `switch` の実行部分だけを呼ぶと、離脱前のHPを保持しても再入場時に未発動に戻る。#123では現在フォーム変更個体を対象外にしているため、これはサポート追加時に解消すべき接続点。交代開始／新規対戦開始を呼び出し元から区別し、既存の交代時計・行動順・HP/エネルギーの保存に沿って状態を渡す。［[Battle.jsの交代入口](https://github.com/jagaimoUK/pokemoniv/blob/e03d35f47c8f93b3f282820432a54f95e5167014/vendor/pvpoke/src/js/battle/Battle.js#L83)／[#123の対戦実装](https://github.com/jagaimoUK/pokemoniv/blob/2542fd7a6220e5071d0dcf02675cade76b8d2d6d/pvpoke_rl_team_native.js)］
4. 通常計算は Direct Node Matrix → TeamRanker → 同じBattle/Pokemonを通る。SandboxのPython/Node、`pvpoke_iv_boundaries.js`、公開観測V2、#123の対戦には動的フォームの除外条件がある。まず標準計算とSandboxでミミッキュだけを明示的に対応し、同一のHP・エネルギー・フォーム・行動履歴を並べて比較する。発動イベントには原因技、対象、ターン、発動前後のフォームを記録し、行動決定者には見えた項目だけを出す。ブラウザー側フォールバックが同じ仕様を持つか確認できない場合、詳細計算は判定不能として返す。

## 戦術探索・厳選への接続

- `pvpoke_battle_policy.js` の既存手動／温存方針とシールド決定フックを再利用する。シールドの選択前に実際の相手技を知らせず、公開ルールで見える技、通常技の観察回数、推定エネルギー範囲、公開フォーム、自己の状態から評価する。通常技の見積ダメージとターン長、防御低下による削り増加、次の技、後続のシールド価値を使う。未公開の技・IV・次の操作だけを差し替える反例で、同じ公開観測から同じ選択になることを検証する。
- 両サイドで標準、先に消費、通常シールドで1回または2回温存、後続へ残す、公開観測による動的な判断を比較する。シールドがない場合などの選べない分岐は探索しない。標準値、戦術別値、探索済み最悪条件、条件付きの勝ち筋、完全情報のみの勝ち筋をそれぞれ記録する。#126の `1-2/0-1` は既に直接計算も有効な対面における比較列。上位推薦や勝率をこの列で決めない。未来予測の既存メタ定義と探索結果を別に保存する。
- 既存24条件を先に評価し、未発動・発動済みごとにダメージ境界、HP、CMP、技の発動回数、残りHP/エネルギー・シールドを差分比較する。現メタ全種は軽量計算を通し、敗北からでも境界を跨ぐ候補は追加探索する。重要個体の分類は、保有個体で代替できるかを含めて判断する。発動済みで始める場合、実際の行動履歴から到達した状態と分析用の初期条件を記録する。
- 3対3は #123 の現在選べる行動・シールド決定を待つ処理・公開観測を再利用する。交代成功と失敗、相手の技温存、交代時計、ひんし・時間切れを対にして確認する。6→3はルール上選出できる組合せを使い、相手の非公開選出に応じて事前に出し分けない。後続が節約シールドを利用できたかを対戦結果で比較し、1対1からの推定と表示を分ける。
- `pvpoke_calculation_version.py` はDirectのゲームデータ・エンジンをハッシュ化済み。既存 `pvpoke_matchup_cache.py`、パーティセルID、`pvpoke_party_strategy.cell_key`、選抜履歴の鮮度判定を優先し、能力仕様・初期状態・戦術・公開条件・必要なシードをキーに追加する。共通エンジン変更は両方向を再評価し、影響が絞れなければ保守的に失効扱いとする。再計算後は推薦を再集計し、旧結果は参照可能にする。
- 確定推薦、仮推薦、再評価待ち、判定保留、整理候補を既存画面と読み取りアプリ連携で表現する。仮の不利・未探索・未対応・旧評価は保護解除の根拠から外す。Web側の推薦状態変更がGOの名前・タグ操作を必要とするかを、既存の完了証跡と同期状態に基づいて別途判定する。現行契約で保留個体を安全に除外できる場合はWeb側で対応する。読み取りアプリの `main` は `bfe3d4134469ea7ce547601e6c746d83f62da919`。作業ルールに同じ設計書を参照する指示があることを確認した。［[読み取りアプリの作業ルール](https://github.com/jagaimoUK/PokemonIVReader-public-ci/blob/bfe3d4134469ea7ce547601e6c746d83f62da919/AGENTS.md)］

## 再現手順と結果

PowerShell、Node.js、Pythonを使用する。固定データは既存の取得関数で一時ディレクトリに取得し、SHA-256照合を通す。既に取得済みの場合はその `gamemaster.json` を指定できる。

```powershell
$env:MIMIKYU_PHASE1_DATA = Join-Path ([IO.Path]::GetTempPath()) 'pokemoniv-mimikyu-phase1-approved'
python -c "import os; from urllib.request import urlopen; from pvpoke_data_snapshot import install_snapshot; install_snapshot(os.environ['MIMIKYU_PHASE1_DATA'], lambda url: urlopen(url, timeout=25).read())"
$env:MIMIKYU_PHASE1_GAMEMASTER = Join-Path $env:MIMIKYU_PHASE1_DATA 'gamemaster.json'
node --test tools/test_mimikyu_disguise_phase1.cjs
node --test tests/test_sandbox_runner.cjs
```

- `main` は上流GameMaster `797820327642f49deb8e9706492090ccac680bc7`。#123/#126のエンジンを比較する場合は、各HEADから抽出した `vendor/pvpoke` を `PVP_PVPOKE_SOURCE` に指定し、[旧固定GameMaster](https://raw.githubusercontent.com/pvpoke/pvpoke/6477226670913974993c1f7c936331d55cd7d893/src/data/gamemaster.json)を `MIMIKYU_PHASE1_GAMEMASTER` に指定する。テストはどちらのSHA-256も検証する。これらの比較で使うNode／Sandboxの呼び出し側は `main` 版。
- 専用再現は3組とも **11/12**。発動済み初期化は実値 `[-2, 50]`、通常発動と同じ `[-1, 41]` を期待するため終了コード1。標準Matrixでミミッキュを両サイドで計算し、同じ入力がSandboxで拒否されることも再現した。simulateモード交代とSandbox拒否の2件は既存制約を再現する試験で、T-04/T-10の合格を示す試験へはPhase 2で置き換える。
- 既存Sandbox回帰は **9/9**。Node v26.13.1、Python 3.13.17、Windowsローカル。専用再現のテスト全体はおよそ0.22〜0.25秒。キャッシュ利用率、製品の対面計算時間、スマートフォン表示、実機は未計測。今回の成果物に対する新規CIは未実施。

次工程では、発動済み初期化の再現を通してから、標準計算とSandboxの同一条件を比較する。HP1・能力変化の上限・交代順の未確定条件は計算版と共に表示する。ローカルの固定データと現行コードを使える Codex Local の GPT-6.2 Sol High を推奨する。ダメージと交代の共通処理には高い精度を配分し、ケース選別と既存テストの再利用で所要時間と使用量を抑える。
