# Termux・本番操作の補足

[共通必須規則（AGENTS.md）](../AGENTS.md) が入口。コードスパン内のパスはリポジトリルート基準。該当する節のみ参照する。旧AGENTS.mdの規則を保持した移設で、既存の承認・保護・適用範囲を変更しない。

## Termux から本番 VM（pokemoniv-web）への接続・本番反映ガイド（2026-11-30 追加）

- **手順書の単一正本**：`deploy/compute-engine/TERMUX_DEPLOY_GUIDE.md`（本リポジトリ内）
- ユーザーから本番 VM（`pokemoniv-web` / `pokemoniv-production` / `asia-northeast1-a`）への Termux 接続や本番反映の案内を求められた場合は、**指示がなくても必ず本書を読み**、以下のルールに従って案内すること：
  - **「1ステップ＝1行」で案内する**（複数行の一括コピペや、`proot-distro login` / `gcloud compute ssh` / `sudo -i` / `su -` のようなシェル切り替えコマンドと後続コマンドの混在をさせない）。
  - **現在のプロンプト（Termux 素 / proot Ubuntu `root` / VM 内 `root` / VM 内一般ユーザー）を確認して分岐する**。
  - Ubuntu 側が `root` の場合、`gcloud compute ssh pokemoniv-web` だけでは `root@<IP>` に接続しようとして `Permission denied (publickey)` になるため、必ず `<GCE_USER>@pokemoniv-web` を明示する（ユーザー名不明時は `metadata.items.ssh-keys` 確認コマンドを案内）。
  - コード（`.git`）は `~/pokemoniv` にあり、`/srv/pokemoniv` はデータ領域（`.git` なし）である。また `/etc/pokemoniv/pokemoniv.env` 読み取りのため `docker compose` には **`sudo` が必須**。
  - 個人情報（メールアドレス・ユーザー名・IP・鍵・env内容）をリポジトリや公開ログに記録しない。

