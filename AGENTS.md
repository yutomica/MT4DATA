# MT4DATA Codexガイド

## 目的と入口

FXTFのCSV取得、履歴整形、Rakutenバックテスト専用MT4の差分更新を扱う独立プロジェクトです。作業ディレクトリは `C:\Users\yutom\Projects\MT4DATA`（WSL: `/mnt/c/Users/yutom/Projects/MT4DATA`）。
履歴更新には `.agents/skills/mt4-history_update-from-fxtf/SKILL.md` と、その実行リファレンスを読みます。外部パスは本プロジェクトの `PROJECT_MAP.md` を正本とし、使用する参照先だけ存在確認します。

## 実装と環境

- 実装の正本は `history_update/`。スキル内・成果物内にスクリプトのコピーを作らない。
- CSVの読み込み・整形・検証・差分統合は `history_update/update_csv.py` に集約する。`exe.bash` は複数CSVの呼び出しだけを行う。
- `uv sync --locked` でPython環境を準備し、MT4DATAルートから `uv run python ...` を実行する。WSLのPythonとWindowsのPythonを混同しない。
- Windows操作は本PCのWindows PowerShellで実行する。日本語を含むPS1はUTF-8 BOMを維持する。
- コードは単純に保ち、例外を握りつぶさない。外部プロジェクトの変更前にそのAGENTS.mdを確認する。EAの変更は本プロジェクトの通常作業範囲外。
- 認証済みEdgeプロファイル、取得CSV/ZIP、HST保全、実行結果は `data/` または `artifacts/` に置き、Gitへ追加しない。PIN・Cookie等をログやチャットに出力しない。

## 更新対象と保全

- USDJPY・EURJPY・EURUSD × H1/M30/M15、model 0。M1 OHLCからの擬似ティックであり実ティックではない。
- MT4本体・共有テスターを扱う処理はメインエージェントが直列実行する。別のMT4が動いていれば停止して報告し、他者のプロセスを終了しない。
- パスキー本人確認はユーザーがWindows Helloで行う。認証済みなら繰り返し依頼しない。
- HSTはMT4のネイティブ取り込みを使う。既存の確定済み履歴を無断で修正しない。
- 承認済みのFXT差分処理に限り、検証済みティックの追加・一致する末尾バーの置換・必要なヘッダー整合を許可する。楽天仕様は既存の専用パッチャーでspread/minimum lot/maximum lot/lot stepの4項目だけ反映する。
- 変更前に復元情報を保全し、境界の一致、価格本体、対象範囲、ハッシュ、Windows属性を確認する。全期間再生成へ勝手に切り替えない。
- インポート・FXT生成・仕様反映・Probeの失敗を成功としない。失敗時は対応する復元処理とハッシュ確認を行い、未復元を報告する。
- 初期セットアップやコード変更の依頼だけで、実HST/FXTの更新を実行しない。

## 検証と既知の制約

コード変更後はCSV回帰テスト `uv run python tests/test_csv.py`、FXT差分回帰テスト `uv run python tests/test_fxt_delta.py` のうち影響するものを実行する。スキル変更時はskill-creatorのquick_validate.pyでも検証する。
実データ更新は、既存全対象の検査、差分境界照合、楽天仕様・実行時Probeの完了後だけ成功とする。2026-11-28に確認したEURJPY/EURUSD M15の末尾不整合は、ユーザーの修復依頼に基づき同日修復し、実ファイル全期間検査・旧期間/末尾Probe・ハッシュ照合を完了した。正本記録は `artifacts/mt4-history-update/20261128_tail_repair/repair-summary.json`。旧 `20261128_implementation_validation.json` は修復前の記録である。その後の `data/history-update/20261128_history_update_repaired_v3` で9組の差分更新・全期間検査・楽天仕様・計27件のProbe・全12HST照合を完了した。取得CSVの最新2026-10-30 23:49まで更新済み。正本の完了記録は `artifacts/mt4-history-update/20261128_history_update_repaired/result.json`。
末尾修復処理を変更した場合は `uv run python tests/test_fxt_tail_repair.py` も実行する。ネイティブ取り込みはdefaultの履歴を読み、接続先サーバー名のフォルダへ保存する場合がある。取り込み先の実ファイルを確認し、既存・新規ファイル双方を保全/復元対象とする。

同日の通常更新run `data/history-update/20261128_history_update` は、最新2026-10-30のEURJPY M15試験生成で末尾のモデル時刻不整合が再発したため `failed_restored`。全12HSTの取り込み・照合後に元へ復元し、FXT差分は未適用。既存6月末の修復済みFXTには不整合が戻ったわけではない。詳細は同runの `pilot/failure.json` と `artifacts/mt4-history-update/20261128_history_update/result.json`。

最新M1を含む生成候補の絶対末尾にも同種の不整合が生じる。更新依頼には診断・修復・再検証を含め、既知の最終バー異常は `ensure_generated_fxt.py` の隔離ネイティブ再生経路で修復して更新を継続する。未知の異常は原因と正常な修復候補を立証し、回帰テスト後に再実行する。検証を無効化したり未来の価格を作ったりしない。再生修復を変更した場合は `test_replay_csv.py`、`test_replay_tail.py`、`test_ensure_generated_fxt.py`、適用記録を変更した場合は `test_applied_integrity.py` も実行する。失敗runは保持し、新しいrunから検証済み生成物だけを再利用する。
