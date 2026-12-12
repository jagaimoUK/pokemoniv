# 対戦記録 CSV v1（独立試作）

練習対戦・GBLの観測記録を出し入れする、依存追加なしの変換モジュールです。既存の `pvpoke_battle_store.py` と `battle-result-v1` 契約は再現可能な計算結果専用なので、欠損のある実戦記録には流用しません。[設計 Draft #179](https://github.com/jagaimoUK/pokemoniv/pull/179) 第5節の観測記録のうち、日時、リーグ／シーズン、セット、レート、先発、把握できた3体までの個体と技、結果を扱います。既存の保存・計算・画面は変更しません。

## 合成データで試す

リポジトリのルートで実行します。シェル例の `demo.csv` は新規の作業ファイルです。リダイレクト先に既存ファイルを指定しないでください。

```sh
python3 -m pvpoke_match_record_csv from-json < tests/fixtures/match-record-csv-demo.json > demo.csv
python3 -m pvpoke_match_record_csv validate < demo.csv
python3 -m pvpoke_match_record_csv to-json < demo.csv
python3 -m pvpoke_match_record_csv canonicalize < demo.csv > demo-canonical.csv
python3 -m unittest discover -s tests -p test_match_record_csv.py -v
```

変換は標準入出力のみ。入力全体を検証してから出力します。エラーは終了コード2と入力値を含まないメッセージで返し、正常CSVやJSONとして途中出力しません。ただし、シェルの `>` が事前にファイルを空にする挙動は変えられません。

## CSVの約束

- ヘッダー固定、各行に `match-record-v1`。UTF-8（BOM付きも受け付け）、最大1 MiB・5,000行（重複判定前）。他形式と無断で混ぜず、版違いはエラーにします。
- 必須なのは不変の `battle_id`（例 `demo-001`）と `source`（`manual`、`video`、`public`、`simulation`）。観測やシミュレーションを混ぜて集計しないための種別です。日時は日付だけでも、タイムゾーン付きの日時でも入力できます。
- 未観測は空欄（JSONは `null`）。レート0、引分、中断、勝敗不明を区別します。両ロスター列には、最大3個のJSON配列を格納します。各枠は `species_id`、`cp`、`fast_move`、`charged_move_1`、`charged_move_2` の分かる項目だけ入力できます。フォーム込みの種族IDを使います。枠が不明なら `null` のままにし、相手の未公開技を推測で補完しません。
- 同じID・同じ正規化内容は1件にまとめ、同じID・異なる内容は入力全体を拒否します。既存DBや別ファイルをまたぐ重複は本工程の対象外です。
- CSV出力では、式と解釈されやすい先頭文字やアポストロフィを保護します。変換モジュール同士の往復では復元します。第三者のCSVを先に表計算ソフトで開いたり、表計算ソフト上で編集・再保存したりした場合の安全性・文字型の完全保持は保証しません。その場合はテキストとして取り込んでください。

## 次の工程

独立検証環境では `PVP_MATCH_RECORD_ENABLED=1` で、サーバーが認証した所有者の1戦を `POST /app-api/match-record` に保存できます。保存は手入力の `{"record":{...}}`、取得は `{"battle_id":"..."}` です。同内容の再送は同じ行を使い、同じ所有者・IDで内容が異なる場合は409になります。別の所有者の記録にはアクセスできません。

「パーティ作成」の「対戦記録」または `/app/match-record` を開くと、手入力の1戦を保存し、同じIDで確認できます。接続キーまたはAuth0トークンはページ内だけで保持します。保存APIではサーバーのアクセスキーと、検証済みのAuth0発行者・ユーザー識別子に基づく所有者を区別します。一時ブラウザー資格情報だけでは記録にアクセスできません。記録は専用の `match_records.sqlite3` に保存します。セット入力、期間絞り込み、集計、PDFは後続工程です。
