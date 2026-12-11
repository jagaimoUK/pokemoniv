# レイド・MAX厳選 第1段階：評価入力と保存確認候補

確定要件は [全10問の設計（PR #222）](https://github.com/jagaimoUK/pokemoniv/pull/222) を参照。本書は試作の境界であり、確定要件を変更しない。PR #221 の HEAD b261d07 を親に、公開PvPランキングの種族保護・進化元・検索式のヘルパーを再利用。共通画面、API、永続保存、Androidは変更しない。

## データ取得の判断

- みんポケの[レイド火力](https://9db.jp/pokemongo/data/2664)、[汎用アタッカー](https://9db.jp/pokemongo/data/13326)、[ボス別カウンター](https://9db.jp/pokemongo/data/2734)、[MAX火力・耐久](https://9db.jp/pokemongo/data/24212)、[MAX総合](https://9db.jp/pokemongo/data/21501) は人による比較に使う。[運営のデータ利用案内](https://9db.jp/pokemongo/data/14096)は出典付き・無改変の引用範囲を案内。公開画面を閲覧できることと、ランキングの定期取得・再配布の許諾は別。本機能向けの公開API・許諾は確認できなかったため、自動取得や転載は実装しない。
- [Pokebattlerの開発者向け資料](https://www.pokebattler.com/developers/)にレイド結果の公開HTTP APIがある。候補として有望だが、定期取得・永続化・再配布の条件とMAXの指標／カバー範囲は未確認。この試作からは送信しない。
- [公式MAX技説明](https://niantic.helpshift.com/hc/en/6-pokemon-go/faq/4797-collecting-max-particles-and-dynamaxing-or-gigantamaxing-pokemon-1729887059/)で攻撃・防御補助・HP回復が別用途であることを確認。MAXでレイド火力を代用しない。公式イベント告知は開催／解禁の証拠に使えるが、ランキング値は提供しない。レイドは同条件の攻略時間・耐久、MAXは役割ごとに攻撃／被ダメージ／回復量等の独立計算が必要。実データなしを推測で埋めない。

## 実行と境界

- `python pvpoke_pve_species.py` は #221 同梱の通常GL・メガGLスナップショットでPvP保護候補だけを出し、PvE欠測と全用途未評価を返す。ネットワーク・実データの書き換えなし。
- `--evidence path.json` は許諾確認済みまたは独立計算の版付きスタンドアロンJSONを読み込む。必須のメタデータは kind（independent / licensed / synthetic）、source、rights、version、source_updated_at、collected_at、rows。rightsは証拠の記録用であり許諾検証自体を自動化するものではない。
- 各 row は mode、role、group（type / boss）、target、scenario、species_form、dex、eligible、performance、coverage、scarcity。同一比較条件（例：同じPL、ボス・天候・技前提）で3指標を高いほど良く0〜100に変換した入力とする。別モード・役割・比較条件を混ぜない。性能指標は同条件の観測最大を100、総合は70/20/10。相対S/A/B/C/Dの境界は95/90/80/70、試作用ショートリストは相対90以上。総合点・相対ランク・保存数は別であり、最高ランクは全環境での優秀さを意味しない。
- 保存確認候補はPvP保護とPvEショートリストの和集合＋進化元、図鑑番号を使うので別フォームも含みうる。CP・favorite制限なし、`&!#curr`。合成入力の検索は専用プレビュー項目のみ。整理検索/APIキューは常に空。対象全ボス・全フォーム、将来性、所持、タグが未確認なので「全用途で不要」としない。
- 実ランキング取得、実データに基づく重み/閾値調整、6時間更新、永続化接続、Android実機と詳細計算は未実施。次：利用条件つきの小規模実データを出典・日時・条件つきで比較し、#221の低スコアCI原因を独立に切り分けたのち検証済み基盤へ接続。
