# 機能別指示書の索引（対象節のみ）

[共通必須規則（AGENTS.md）](../AGENTS.md) が入口。コードスパン内のパスはリポジトリルート基準。該当する節のみ参照する。旧AGENTS.mdの規則を保持した移設で、既存の承認・保護・適用範囲を変更しない。

進行中指示書を登録する際は、この索引の対象行に記載する（root AGENTS.md はこの索引を恒常的に参照）。完了後の対象行削除には従来通り本人確認が必要。過去のブランチ・PRの状態は着手時に現況を照合する。

## 個体値厳選・メガ進化・Android連携の設計書（文書PR提案：2026-11-25）

- **設計書の単一正本（全15問の確定要求＋技術検証）**：`docs/mega-iv-selection-cross-app-design.md`（本リポジトリ内）
- **Web `main` 反映後の正本URL**：https://github.com/jagaimoUK/pokemoniv/blob/main/docs/mega-iv-selection-cross-app-design.md
- **Web `main` 未反映の場合のDraft参照URL**：https://github.com/jagaimoUK/pokemoniv/blob/docs/mega-iv-cross-app-spec-20261125/docs/mega-iv-selection-cross-app-design.md
- 厳選アプリの重要個体保存・差分計算、メガCP/PL、パーティ機能、Android同期・オーバーレイへ着手する際は、**本書の第2章・第3章・第5章・第8章を実際に読み**、最新対象PRの[AI-HANDOFF v1]・コードと照合する。
- Android現行開発正本は `jagaimoUK/PokemonIVReader-public-ci` の `main`。歴史的Private `PokemonIVReader` の作業ブランチを現行開発先と推定しない。
- 設計書がWeb `main` に存在するか、取得してから参照URLを選ぶ。未反映の場合は上記DraftのURLを使う。**本指示を読めたことと本番反映は別**。当該案件の個別制限を優先し、通常のマージ・本番反映は「通常リリースの事前許可とAI間の引き継ぎ」に従う。

## パーティ分析・保有個体・厳選履歴：確定設計（2026-12-15）

- パーティ機能と保有/理想の個体最適化は [パーティ分析・個体最適化・最新厳選履歴連携](./party-analysis-owned-inventory-design.md) を参照する。正本URL（main 反映後）：https://github.com/jagaimoUK/pokemoniv/blob/main/docs/party-analysis-owned-inventory-design.md
- main 未反映時は [設計の作業ブランチ](https://github.com/jagaimoUK/pokemoniv/blob/release/ce-party-analysis-design-v1/docs/party-analysis-owned-inventory-design.md) を参照。全15問・開発順・検証条件を最新 main と作業対象PRの AI-HANDOFF に照合する。
- 大会期限までの優先範囲は動的評価、実保有個体での構築改善、選出と練習。既存のメガ・厳選連携設計、保存・GO操作の分離、PR #123 Draft と既存の承認・配備ルールは維持する。

## 開発指示書の共有保管と進行中リンク管理ルール（2026-12-02 追加）

- 複数工程・複数セッション・複数リポジトリにまたがる開発指示書を作成または受領した場合は、チャット履歴だけに留めず、**必ず GitHub の共有可能な場所（原則 `docs/` 配下）へ配置し、`main:AGENTS.md` にリンクを記載する**（Antigravity / Codex 等の別セッションからも確実に参照できるようにするため）。
- リンク記載時は、参照可能な正本 URL（`main` 反映前は作業ブランチ URL と `main` 予定 URL）および関連作業ブランチ／対象範囲を明記する。
- 対象の開発が完了したと判断した時は、**必ずユーザーに確認したうえで `AGENTS.md` から該当リンクを外す**（指示書ファイル自体は履歴として `docs/` に残す）。

### 進行中の開発指示書
- **大会分析のChatGPT往復（P0-B）**：[技術仕様と合成受入](./tournament-chatgpt-roundtrip.md)。対象 `release/ce-tournament-chatgpt-roundtrip`。[作業版](https://github.com/jagaimoUK/pokemoniv/blob/release/ce-tournament-chatgpt-roundtrip/docs/tournament-chatgpt-roundtrip.md)・[main反映後](https://github.com/jagaimoUK/pokemoniv/blob/main/docs/tournament-chatgpt-roundtrip.md)。
- **録画分析（#336・R01）**：[操作と受入](./battle-video-review.md)・[残HPと通常技の復元](./battle-video-reconstruction.md)。作業版 `feat/recording-336-1225`。実機・独立30試合の判定前は未受入。
- **AI対AI観戦（タスク210）**：[最小仕様・受入](./party-ai-spectator.md)。対象 `release/ce-ai-spectator-1225`。既存6→3選出・Native対戦を使用し、通常練習の非公開情報を保護。
- パーティ5画面と通し操作の受入（feat/party-workspace-1224）。[作業版](https://github.com/jagaimoUK/pokemoniv/blob/feat/party-workspace-1224/docs/party-workspace-1224.md)・[main反映後](https://github.com/jagaimoUK/pokemoniv/blob/main/docs/party-workspace-1224.md)。
- 2026-12-24 パーティの補完構築・ABBへのACC・3環境の対戦比較と受入条件。対象 `feat/party-acc-1224`。[作業版](https://github.com/jagaimoUK/pokemoniv/blob/feat/party-acc-1224/docs/party-counter-scenarios-1224.md)・[main反映後](https://github.com/jagaimoUK/pokemoniv/blob/main/docs/party-counter-scenarios-1224.md)。従来推薦の置換は検証待ち。
- **パーティの構築・選出・計算精度**：[受入と再現手順](./party-reliability.md)。初回は `feat/party-reliability-1223`。[初回の作業版](https://github.com/jagaimoUK/pokemoniv/blob/feat/party-reliability-1223/docs/party-reliability.md)・選出と時計の回帰は `fix/party-selection-regressions-1224` の[作業版](https://github.com/jagaimoUK/pokemoniv/blob/fix/party-selection-regressions-1224/docs/party-reliability.md)・[main反映後](https://github.com/jagaimoUK/pokemoniv/blob/main/docs/party-reliability.md)。
- **大会準備7割：対戦・分析の統合改善**：[共通接続仕様と通し受入](./tournament-readiness-practice-analysis.md)。対戦と分析の分離開発、記録から練習・振り返りまで。[作業版](https://github.com/jagaimoUK/pokemoniv/blob/docs/tournament-readiness-practice-analysis-20261218/docs/tournament-readiness-practice-analysis.md)・[main反映後](https://github.com/jagaimoUK/pokemoniv/blob/main/docs/tournament-readiness-practice-analysis.md)。#123 は Draft を維持。
- **通常GLパーティの構築・動的推薦・個体連携**：[実施手順と受入条件](./party-quality-evaluation.md)。対象は `release/ce-party-quality-20261217`。[作業版](https://github.com/jagaimoUK/pokemoniv/blob/release/ce-party-quality-20261217/docs/party-quality-evaluation.md)・[main反映後](https://github.com/jagaimoUK/pokemoniv/blob/main/docs/party-quality-evaluation.md)。確定15問と #123 Draft を維持。
- **読み取り個体の区分連携**：[観測区分の引き継ぎと配布順](./reader-observed-status.md)。対象ブランチは `fix/observed-pokemon-status-20261211` とAndroidの `fix/box-status-history-20261211`。

- **練習対戦（操作→振り返り・再戦→強化学習→練習メニュー）**：[開発順と受け入れ条件](./team-practice-training-roadmap.md)。現段階は `release/ce-practice-live-rematch-20261206`。本番配備は通常リリースの規則に従い、Draft #123 の保護を維持する。

- **ミミッキュ「ばけのかわ」統合改善（全6工程：Phase 1〜6）**
  - 指示書正本：`docs/mimikyu-disguise-integration-spec.md`（https://github.com/jagaimoUK/pokemoniv/blob/main/docs/mimikyu-disguise-integration-spec.md）
  - 関連ブランチ（いずれも `main` 未統合）：
    - Phase 1：`docs/mimikyu-disguise-phase1-20261202`（`docs/mimikyu-disguise-phase1.md`, `tools/test_mimikyu_disguise_phase1.cjs`）
    - Phase 2：`feature/mimikyu-disguise-phase2-20261202`
    - Phase 3：`feature/mimikyu-disguise-phase3-20261202`
  - 関連 PR：PR #126（未来メタ・仮仕様）、PR #123（Draft 維持・3対3 / 6→3）、PR #124（マージ済み・最新仕様は `main` を確認）。Phase 4〜6 は未着手。

## 大会相手分析のAPI不要版

- 現行の配布範囲は [大会相手分析：API不要の出力](./tournament-opponent-export-manual.md)。Geminiへの実送信、キー、課金、公開時の権限変更は別の承認が必要。保護対象のPR #123はDraftのまま。

## 大会相手の登録・BO3記録と分析
- [大会対戦相手の登録・分析](./tournament-opponent-intake.md)：登録・CSV/タップ記録・匿名文書取り込み・スマホ検証。対象は `release/ce-tournament-intake-20261216` から通常リリース手順で統合する範囲。保護対象PR #123はDraftを維持。

