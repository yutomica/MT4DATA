# MT4DATA プロジェクトマップ

## ローカルプロジェクト

- ルート：`C:\Users\yutom\Projects\MT4DATA`
- WSLルート：`/mnt/c/Users/yutom/Projects/MT4DATA`
- スキル：`.agents/skills/mt4-history_update-from-fxtf/SKILL.md`
- 保守対象実装：`history_update/`
- Windows操作：`history_update/windows/`（PowerShell、UTF-8 BOMを維持）
- 回帰テスト：`tests/`
- CFD取得用MQL4ソース：`mql4/scripts/`
- 案内：`README.md`、処理と記録の見方：`docs/history-update.md`
- 欠損レポート：`artifacts/reports/missing-data/`
- MQL4ビルド成果物：`artifacts/builds/mql4/`
- 配置変更の記録：`artifacts/migration/`
- 初回ベースラインCSV：`data/processed_202608`
- 既存取得原本：`data/fxtf_raw_202608`
- 新規取得・検証結果：`artifacts/mt4-history-update/<run>/`
- 更新run：`data/history-update/<run>/`。次のベースラインはstate.jsonがcompleteのrunだけ採用。
- 専用Edgeプロファイル：`artifacts/mt4-history-update/private/edge-profile`（Git対象外）

新規の独立取得原本は `data/raw/<provider>/<取得日>/`、独立整形結果は `data/processed/<基準日>/` に置く。履歴更新の取得原本は `data/raw/fxtf/<run-id>/`、更新runは `data/history-update/<run-id>/`、検証結果は `artifacts/mt4-history-update/<run-id>/` とし、同じrun-id（例：`YYYYMMDD_HHMMSS_history_update`、JST）を使う。既存データ・過去run・認証プロファイルは参照と復元情報を保つため移動しない。`exe.bash` の引数省略時は従来の初回CSVパスを維持する。新しい配置は入力・出力引数で指定する。

## 外部の実行環境

- MT4：`C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe`
- MT4データルート：`C:\Users\yutom\AppData\Roaming\MetaQuotes\Terminal\22B5A58A650C24CEB4A7175EED132ECE`
- 更新済みの対象HST：上記の `history\RakutenSecurities-Demo`（USDJPY/EURJPY/EURUSD × M1/M15/M30/H1の12本）。未作成時の読み込み元は `history\default`。
- ネイティブ取り込み先の確認事項：2026-11-28の実機ではdefaultから読み込んだ履歴の取り込み結果が `history\RakutenSecurities-Demo` に作成された。既存履歴の場所と保存先を混同しない。修復時の一時生成ファイルは保全先へ退避済み。最新成功run `data/history-update/20261128_history_update_repaired_v3` は実サーバーフォルダに更新済み12本を保持し、defaultの元63本と共有設定は保全時の内容へ戻している。次回のbaseline-dirはこの成功runの `csv` を使う。
- FXT：上記の `tester\history`
- Probe：上記の `MQL4\Experts\ProbeTesterSymbolSpec.ex4`
- 実行支援プロジェクト：`C:\Users\yutom\Projects\MQL4_exec`
- 楽天仕様反映：上記の `utils\patch_fxt_broker_spec.py`
- MT4ランチャー：上記の `utils\Start-Mt4Background.ps1`
- 仕様と生成記録：上記の `docs\RAKUTEN_OFFLINE_FXT.md`

外部実装はコピーせず正本を呼ぶ。楽天仕様CSVは上記の記録と実ファイルから確認して `--spec-csv` に渡す。存在しない過去runのパスを推測で補わない。パスを変更する場合はこの文書と実装の既定値を同期する。
