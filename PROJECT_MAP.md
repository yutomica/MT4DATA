# MT4DATA プロジェクトマップ

## ローカルプロジェクト

- ルート：`C:\Users\yutom\Projects\MT4DATA`
- WSLルート：`/mnt/c/Users/yutom/Projects/MT4DATA`
- スキル：`.agents/skills/mt4-history_update-from-fxtf/SKILL.md`
- 保守対象実装：`history_update/`
- Windows操作：`history_update/windows/`（PowerShell、UTF-8 BOMを維持）
- 回帰テスト：`tests/`
- CFD取得用MQL4ソース：`mql4/scripts/`
- 案内：[README.md](README.md)、[履歴更新の実行手順](.agents/skills/mt4-history_update-from-fxtf/references/execution.md)
- 欠損レポート：`artifacts/reports/missing-data/`
- MQL4ビルド成果物：`artifacts/builds/mql4/`
- 初回整形済みCSV：`data/processed_202608`
- 既存取得原本：`data/fxtf_raw_202608`
- 一時作業先：`.mt4data-update-work`（実行専用、完了後に削除）
- 専用Edgeプロファイル：`artifacts/mt4-history-update/private/edge-profile`（Git対象外）

新規の独立取得原本は `data/raw/<provider>/<取得日>/`、独立整形結果は `data/processed/<基準日>/` に置く。`exe.bash` の引数省略時は初回CSVのパスを使う。

## 外部の実行環境

- MT4：`C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe`
- MT4データルート：`C:\Users\yutom\AppData\Roaming\MetaQuotes\Terminal\22B5A58A650C24CEB4A7175EED132ECE`
- HST：上記の `history\RakutenSecurities-Demo`。未作成時の読み込み元は `history\default`。
- FXT：上記の `tester\history`
- Probe：上記の `MQL4\Experts\ProbeTesterSymbolSpec.ex4`
- 実行環境・共有ランチャー： [EABuilderのマップ](../EABuilder/PROJECT_MAP.md)

標準FXTと照合した楽天仕様CSVを `--spec-csv` に渡す。
