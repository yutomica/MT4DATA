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
- 認証済みEdgeプロファイルと取得CSV/ZIPはGitへ追加しない。PIN・Cookie等をログやチャットに出力しない。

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
更新の成功条件は境界照合、全期間構造検査、楽天仕様と実行時Probe、およびHST・設定の復元確認です。一時ファイルは成功時または失敗後の復元確認時に削除します。復元未完了は完了として扱いません。
