# Termux から Compute Engine (`pokemoniv-web`) への接続・本番反映ガイド

このドキュメントは、**Termux（および Termux 内の proot Ubuntu）** から厳選アプリの本番 VM（Google Cloud Compute Engine）へ接続し、本番反映を行うための標準手順書です。
AI エージェント（Codex / Antigravity）がユーザーに操作を案内する際も、本ガイドのルールと分岐に従ってください。

---

## 0. AI エージェント向けの必須案内ルール

1. **「1ステップ＝1行」で案内する（複数行の一括貼り付けをさせない）**
   - スマホの Termux では、複数行を一度に貼り付けると途中で実行が途切れることがあります。
   - 特に `proot-distro login ubuntu`、`gcloud compute ssh ...`、`sudo -i`、`su - <USER>` など**シェルが切り替わるコマンド**の後ろに別コマンドを続けると、切り替え後のシェルに後続コマンドが渡らず必ず失敗します。
2. **現在のプロンプト（現在地）を確認して分岐する**
   - ユーザーが今どのシェルにいるか（Termux 素 / Ubuntu `root` / GCE VM `root` / GCE VM 一般ユーザー）で次に打つ 1 行が変わります。
3. **秘密情報・個人情報を出力・保存しない**
   - IP アドレス、Google アカウントのメールアドレス、Linux ユーザー名、SSH 鍵、`/etc/pokemoniv/pokemoniv.env` の内容は Git や公開ログへ記録しないでください。

---

## 1. 本番環境の基本構成（固定値）

| 項目 | 値 / パス | 備考 |
| :--- | :--- | :--- |
| GCP プロジェクト | `pokemoniv-production` | — |
| VM インスタンス名 | `pokemoniv-web` | — |
| ゾーン | `asia-northeast1-a` | — |
| SSH 接続ユーザー | `<GCE_USER>` | Google アカウントの `@` より前の文字列（`root` ではない） |
| アプリのコード（`.git`） | `~/pokemoniv`（`/home/<GCE_USER>/pokemoniv`） | `git pull` と `docker compose` はここで実行 |
| データ領域 | `/srv/pokemoniv` | `data`, `work`, `backups` のみ。**`.git` は存在しない** |
| 環境変数ファイル | `/etc/pokemoniv/pokemoniv.env` | `root` 所有（`0600`）のため `docker compose` には **`sudo` 必須** |
| ヘルスチェック URL | `http://127.0.0.1:8787/health` | VM 内部 loopback のみ |

---

## 2. 現在地別：接続〜本番反映フロー（1行ずつ実行）

### パターン A：Termux を開いた直後（プロンプト例：`~ $`）

1. スリープ切断防止を有効にする（任意）：
   ```sh
   termux-wake-lock
   ```
2. proot の Ubuntu 環境に入る：
   ```sh
   proot-distro login ubuntu
   ```
   → プロンプトが `root@localhost:~#` に変わったら **パターン B** へ進む。

---

### パターン B：Termux 内 Ubuntu（プロンプト例：`root@localhost:~#`）

Ubuntu 側が `root` で動いているため、**ユーザー名を省略して `gcloud compute ssh pokemoniv-web` と打つと `root@<IP>` へ接続しようとして `Permission denied (publickey)` になります。**
必ず `<GCE_USER>@pokemoniv-web` を明示してください。

1. VM へ SSH 接続する：
   ```sh
   gcloud compute ssh <GCE_USER>@pokemoniv-web --project=pokemoniv-production --zone=asia-northeast1-a
   ```
   - **もし `<GCE_USER>` を忘れた場合**：以下の 1 行で登録済みユーザー名を確認できます：
     ```sh
     gcloud compute instances describe pokemoniv-web --project=pokemoniv-production --zone=asia-northeast1-a --format="value(metadata.items.ssh-keys)"
     ```
   - **もし `gcloud: command not found` の場合**：
     ```sh
     source ~/.bashrc
     ```
   - **もし認証切れの場合**（Termux/Ubuntu ではブラウザ自動起動が失敗するため `--no-launch-browser` 必須）：
     ```sh
     gcloud auth login --no-launch-browser
     ```
   → プロンプトが `<GCE_USER>@pokemoniv-web:~$` に変わったら **パターン D** へ進む。

---

### パターン C：すでに GCE VM 内の `root` にいる場合（プロンプト例：`root@pokemoniv-web:/srv/pokemoniv#`）

`sudo -i` 等で VM 内の `root` になっている状態です。
- **VM の中からさらに `gcloud compute ssh` を実行しないでください**（権限不足エラーになります）。
- **`/srv/pokemoniv` には `.git` がないため、`git pull` は失敗します。**

1. 一般ユーザー（`<GCE_USER>`）へ戻る（どちらかを実行）：
   ```sh
   exit
   ```
   （戻れない場合は `su - <GCE_USER>` を実行）

   → プロンプトが `<GCE_USER>@pokemoniv-web:~$` に変わったら **パターン D** へ進む。

---

### パターン D：GCE VM の一般ユーザー（プロンプト例：`<GCE_USER>@pokemoniv-web:~$`）

ここから本番反映を行います。**1 行ずつ** 実行してください。

1. アプリのディレクトリへ移動：
   ```sh
   cd ~/pokemoniv
   ```
2. ローカル変更がないか確認（任意）：
   ```sh
   git status
   ```
3. 最新コードを取得：
   ```sh
   git pull origin main
   ```
4. Docker Compose で再ビルド・再起動（**`sudo` 必須**）：
   ```sh
   sudo docker compose -f deploy/compute-engine/compose.yaml up -d --build
   ```
5. コンテナの稼働状態を確認：
   ```sh
   sudo docker compose -f deploy/compute-engine/compose.yaml ps
   ```
6. ヘルスチェックを実行：
   ```sh
   curl -fsS http://127.0.0.1:8787/health
   ```
   `{"ok": true, ...}` が返り、新しいコンテナが起動していれば本番反映は完了です。

---

## 3. よくあるエラーと即時対処表

| エラー / 症状 | 原因 | 対処（1行コマンド） |
| :--- | :--- | :--- |
| `root@<IP>: Permission denied (publickey).` | Ubuntu 側が `root` のため接続先も `root` と誤認された | `gcloud compute ssh <GCE_USER>@pokemoniv-web --project=pokemoniv-production --zone=asia-northeast1-a` |
| `open /etc/pokemoniv/pokemoniv.env: permission denied` | `sudo` なしで `docker compose` を実行した | `sudo docker compose -f deploy/compute-engine/compose.yaml up -d --build` |
| `fatal: not a git repository` | `/srv/pokemoniv`（データ領域）や `/root` で `git pull` した | `cd ~/pokemoniv`（`root` にいる場合は先に `su - <GCE_USER>`） |
| `Request had insufficient authentication scopes` | すでに VM にログイン済みなのに VM 内で `gcloud compute ssh` を実行した | そのまま `exit` 等で `<GCE_USER>@pokemoniv-web` に戻り、`cd ~/pokemoniv` から反映する |
| 貼り付けたコマンドが途中で止まる | 複数行の一括コピペ、またはシェル切り替えコマンドと混在 | 1行ずつコピーして実行する |
| 直接 `ssh` で鍵エラーになる | `/sdcard/Download/` の鍵を直指定している、または権限が緩い | `cp ~/storage/downloads/<鍵> ~/.ssh/ && chmod 600 ~/.ssh/<鍵>` |
