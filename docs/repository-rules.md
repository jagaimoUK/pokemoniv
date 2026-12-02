# 厳選アプリ固有の開発規則

共通ルールは両リポジトリの main:AGENTS.md。作業開始時に共通ルールと本書を併用し、対象PR・ブランチ固有の制約を保持する。本書は厳選アプリの固有規則の正本。Android固有規則をWebへ無条件に適用しない。

## メガ厳選・Android連携

- メガ厳選・重要個体保存・差分計算・メガCP/PL・パーティ・Android同期/オーバーレイは、厳選リポジトリの docs/mega-iv-selection-cross-app-design.md（全15問の確定要求＋技術検証）の第2・3・5・8章を実際に読み、最新PR引き継ぎ・コードと照合。mainに存在するか確認し、未反映なら docs/mega-iv-cross-app-spec-20261125 ブランチの同パスを参照。Android固有の照合設定をWebへ適用しない。本機能群のPRマージ・本番デプロイは別途明示承認必須。設計書の確認を反映済みと混同しない。
  - main正本：https://github.com/jagaimoUK/pokemoniv/blob/main/docs/mega-iv-selection-cross-app-design.md
  - 未反映時：https://github.com/jagaimoUK/pokemoniv/blob/docs/mega-iv-cross-app-spec-20261125/docs/mega-iv-selection-cross-app-design.md

## Termux・本番配備

- Termuxから本番VM（pokemoniv-web / pokemoniv-production / asia-northeast1-a）への接続・配備案内は必ず最新mainの deploy/compute-engine/TERMUX_DEPLOY_GUIDE.md を読む。1ステップ1行、シェル切替と後続コマンドを混在させない。Termux/proot Ubuntu root/VM root/一般ユーザーの現在プロンプトで分岐。Ubuntu rootからは `<GCE_USER>@pokemoniv-web` を明示（不明ならガイドのmetadata.items.ssh-keys確認手順）。コードは ~/pokemoniv、/srv/pokemoniv はデータ領域。docker compose はsudo必須。メール・ユーザー名・IP・鍵・env内容を公開しない。
- 詳細は最新の deploy/compute-engine/TERMUX_DEPLOY_GUIDE.md を正本とする。本番操作の承認条件は共通AGENTS.mdに従う。

## 進行中の開発指示書

一覧の正本は [docs/active-development-specs.md](active-development-specs.md)。作業開始時に最新版を実際に読み、対象PR・最新HEAD・引き継ぎと照合する。完了時はユーザー確認後に一覧のリンクだけ外し、指示書は履歴として保持する。
