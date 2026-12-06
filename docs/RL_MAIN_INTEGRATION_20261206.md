# 強化学習の研究成果を現行mainへ統合

対象: Draft #123 の `1663849701071545ec7de4611d784044ea19efc8`、統合元 main `c653441bdf270ac772fb125edebefd8b2e7e7bff`。

- 最新mainに未導入の学習器v1〜v9、評価ランナー、1v1/3v3/6→3の研究補助、テスト、合成フィクスチャ、実験資料を収録。既存の本番Web、プレイヤーとCPUの見せ合い・選出順、個体データ、認証、メガ・不足分析には上書きをしない。
- Draft #123の元ブランチを直接マージする事前試算は44ファイルで競合。現在のmainに存在する `pvpoke_rl_team_env.py` と `pvpoke_rl_team_preview.py` には、学習側の既定60通りと本番側の順序つき120通りを共存させる互換機能があるため、旧ブランチの版で置き換えない。
- チェックポイント、秘密、利用者データ、旧ブランチの端末用Codex設定やCI設定を持ち込まない。
- これは研究実装をリポジトリに統合するPRで、学習済みCPUを本番で有効化するPRではない。独立評価の根拠ができるまで、既存CPUを保つ。

## 統合後の再現確認（合成データ）

```sh
PYTHONPATH=.:tests python -m unittest discover -s tests -p 'test_rl*.py'
python tools/run_rl_multi.py --policy v7 --train 32 --evaluate-seen 8 --evaluate-unseen 8 --seeds 12,42
python tools/run_rl_multi.py --policy v9 --train 32 --evaluate-seen 8 --evaluate-unseen 8 --seeds 12,42
```

- この小規模再現は配線の確認であり、実戦性能の合格判定ではない。v7/v9とも未見16戦で9勝6敗1時間切れ。訓練済み・未訓練・固定の比較で時間切れは勝敗から分離した。既知ロスターの訓練済み評価では16戦中9戦が時間切れ。学習の優越性は主張しない。
- 本番組み込み前には、より広い大会想定ロスターを公開情報だけで作り、学習に使わない編成・複数seed・固定選出と自由選出で現行CPUと比較する。既存CPUのタイムアウト率・応答時間・合法手・公開情報境界に対する後退がないことを条件とする。利用者の実機試験は条件にしない。

[元の研究結果](https://github.com/jagaimoUK/pokemoniv/pull/123#issuecomment-7458901421)
