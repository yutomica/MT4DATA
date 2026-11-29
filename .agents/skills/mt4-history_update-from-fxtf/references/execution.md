# 実行手順

## 配置と環境

新規run-idと保存先はPROJECT_MAP.mdに従う。取得器が原本と同じフォルダに生成するmanifestも保全し、集計・検証結果は同じrun-idのartifactsへ保存する。回帰テストはMT4DATAルートから `uv run python tests/test_<対象>.py` で実行する。

- ブラウザ操作：MT4DATAの `history_update/windows/edge_cdp.ps1` / `history_update/download_fxtf.py`。
- データ処理：PROJECT_MAP.mdのMT4DATAルートの `history_update/`。
- Python：MT4DATAの `.venv/bin/python`（WSL、pandas・numpy）。MT4仕様パッチはMQL4_execの正本を呼ぶ。通常は同プロジェクトのWSL環境を使う。大きなNTFSファイルの処理には、同じPython版の独立Windows環境を `data/runtime/` に用意し、小さなFXTでWSLとの出力全バイト・検証manifest一致を確認した場合に限り `native_patcher.py` から利用できる。`data/runtime/native-patcher.json` の検証済み実行ファイル・正本スクリプトのSHA-256を実行前に照合する。パッチャーの検査内容や価格本体の全体ハッシュ確認は変更しない。
- Windows操作：本PCのWindows PowerShell 5.1。PowerShellファイルは日本語を含むためUTF-8 BOM付きで保存する。
- 初回の既存CSV：MT4DATAの `data/processed_202608`。次回以降は前回成功runの `csv` をbaseline-dirとして使う。日時から最新成功runを推測せずstate.jsonのcompleteを確認する。
- 今回検証済みの取得画面：`https://my.fxtrade.co.jp/portal/link/currency`。画面変更時は実際のリンクを確認してから修正する。

## 1. Edge起動・認証・取得

WSLからWindows PowerShellの `-File` にWindows形式の絶対パスを渡す。

```powershell
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File <MT4DATA>\history_update\windows\edge_cdp.ps1 -Action start -ProfilePath <MT4DATA>\artifacts\mt4-history-update\private\edge-profile
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File <MT4DATA>\history_update\windows\edge_cdp.ps1 -Action list
```

startでポート使用中なら別ブラウザを起動せず、既存の専用セッションをlistで確認する。表示されたFXTFのtarget idだけを使う。パスキー認証はユーザーに依頼する。認証済みなら依頼を繰り返さない。

commandモードは `-TargetId` と `-RequestFile`（UTF-8 JSON）を受ける。公式ページで確認したリンクを使ってログインページ→チャートデータへ進む。例：

```json
{"method":"Page.navigate","params":{"url":"https://my.fxtrade.co.jp/portal/link/currency"}}
```

ページのリンクや通貨ペア名だけをRuntime.evaluateで確認し、口座情報やCookieを収集しない。

```bash
uv run python history_update/download_fxtf.py --target-id <確認したID> --out-dir data/raw/fxtf/<run-id>
```

各取得は専用WebSocket接続を完了まで維持する。保存先指定だけして切断すると既定のDownloadsへ保存される場合があるため、取得完了イベントまで接続を維持する。ファイルサイズ安定、ZIP形式、CRC、CSVメンバー、SHA-256を検証する。部分成功のmanifestを3通貨ペア完了と扱わない。失敗理由を調査した上で対象だけ再取得するときは `--symbols EURUSD` 等を使用する。

各manifestの検証済みファイルから、次のdownloads.jsonを作る。pathはWSL絶対パス、hashは実ファイルと照合する。秘密のダウンロードURLを保存しない。

```json
[{"symbol":"USDJPY","path":"/absolute/path/USDJPY_M1.zip","sha256":"検証したSHA-256"}]
```

実際にはUSDJPY・EURJPY・EURUSDの3要素を必要とする。

## 2. データ準備と適用

```bash
<MT4DATA>/.venv/bin/python <MT4DATA>/history_update/run_history_update.py --downloads <downloads.json> --baseline-dir <既存CSVフォルダ> --run-dir <MT4DATA>/data/history-update/<日時> --spec-csv <確認済み楽天仕様CSV>
```

CSV整形・差分統合はhistory_update/update_csv.pyに統合済み。旧create_data.pyとmerge_m1.pyは廃止。exe.bashは同じ処理を通貨ペアごとに呼ぶバッチ入口。既存CSV、取得ZIP、HST、FXTを照合する。全9本のFXT検証が通るまで、MT4のデータを書き換えない。準備済みrunは同じ引数で再開できるが、異なる取得ファイルを混ぜない。失敗状態を手動でpreparedへ書き換えて再開しない。

`gap_candidates.csv`を、週末・取引休止・配信元の無配信区間と照合する。説明できない欠損を補間しない。確認結果と根拠をrun内 `gap_review.json` に保存し、受け入れられる場合にだけ `{"status":"accepted","reason":"具体的な確認結果"}` とする。これはCodexが行うデータ整合確認であり、ユーザーへ形式だけの承認を要求しない。

準備が通った後、同じコマンドへ `--apply` を付ける。主な順序は次のとおり。

1. 空き容量を差分とHST保全領域で見積もり、HSTをハッシュ付き保全。
2. 本処理で起動した専用MT4のPIDだけを管理。既存の別実行があれば停止。
3. ネイティブのヒストリーセンターで通貨ペア・時間足を選択。既存件数、CSVハッシュ、ゼロ時刻オフセット、区切り、出来高設定、プレビュー行数を確認してから追加分だけ取り込む。
4. MT4を通常終了し、HSTの全既存バーと新バーをCSVと再照合。
5. 最新部分の短期生成を先に検査する。既知の末尾異常は [repair.md](repair.md) のネイティブ再生成で修復・再検証する。各組の必要な助走・照合区間＋追加期間だけをgenerate_delta.pyの `--verify-repeat` で独立に2回生成し、完全一致を確認する。生成候補の末尾異常も自動修復経路へ渡す。元FXTは必ず復元。
6. 全組の境界照合が通ってからFXT差分適用。既存確定部分を保持し、ヘッダーを整合。
7. 既存patch_fxt_broker_spec.pyで楽天仕様を適用。価格本体の前後ハッシュ一致を確認。
8. 読み取り専用に戻してTestRecalculate=falseで旧期間・境界・新末尾をProbe。生HTML、ログ、実行時仕様、FXT不変を確認。
9. 非対象HSTを保全状態と照合・必要なら復元。全組の成功後だけstate.jsonをcompleteにする。

完了後は `uv run python history_update/summarize_update.py --run <run> --output <新規result.json>` で、検証済みmanifestから期間・追加レコード数・修復内容・ハッシュ・Probe結果をJSON/CSVへまとめる。この処理は未完了runを完了として集計しない。更新なしの組があれば別途明記する。

UI処理は現在確認済みの日本語MT4画面・32bit TreeViewに限定する。未知の画面、件数不一致、予期しないダイアログでは止める。座標を固定して別の通貨へ入力しない。

## 3. 復元

通常の失敗はrun_history_update.pyのfinallyで本処理のMT4を終了し、適用済みFXTを逆順に戻し、HSTを復元する。OS停止や強制終了はfinallyが動かないため、以下を確認してから再開する。

- `<symbol><period>_0.fxt.history-update-original` と `.generation-lock` があれば生成中断。元のoriginal.json、サイズ・SHA-256と照合し、MT4停止後に元ファイルを戻して読み取り専用へ戻す。生成途中のFXTは捨てず別名へ保全する。
- `.delta-lock` があればtransactionsのmanifestを調べる。対応workの元ヘッダー・末尾・長さで復元する。

```bash
<MT4DATA>/.venv/bin/python <MT4DATA>/history_update/fxt_delta.py rollback --work <run>/transactions/<symbol-period>
```

復元前に対象のWindows読み取り専用属性を解除し、復元後に再設定する。元全体SHA-256一致を確認する。復元情報の破損、残存MT4、原本の同一性不明を無視しない。

## 検証済み範囲と現在の制約

- 本PCのEdgeでユーザーのパスキー認証後、対象3通貨ペアのZIP取得・CRC検証を実施済み。
- MT4DATAの既存CSVとHST全12組の過去OHLCV一致を確認済み。
- FXT差分処理の追記、末尾置換、二重適用拒否、時刻不整合拒否、境界不一致拒否、完全復元を合成データで検証済み。
- 2026-11-28の末尾修復ではEURJPY/EURUSDのM1・M15に翌営業日の実データを一時的にネイティブインポートし、既存全バー不変・追加OHLCV一致を確認した。MT4はdefaultを読み、取り込み結果を `history/RakutenSecurities-Demo` に作成した。新規4本は使用後に保全先へ退避し、既存HST全63本のハッシュとファイル集合を復元確認した。現在の `prepare_import.py` と `run_history_update.py` は実サーバーフォルダを優先し、ファイルがない場合だけdefaultへフォールバックする。失敗時は新規HSTを退避し、既存HST・共有設定・Windows属性を復元する。
- EURJPY/EURUSD M15の2026-06-30 23:45バーの不整合は、同日のユーザー修復依頼に基づき解消済み。MT4が正常生成した末尾555/130レコードで元の603/142レコードを置換し、境界前全バイト・ヘッダー・最終OHLCVを保持した。全期間構造検査、旧期間/末尾Probe、楽天仕様、Probe前後のFXT全体ハッシュ一致を確認。記録は `artifacts/mt4-history-update/20261128_tail_repair/repair-summary.json` と `verification-final/complete.json`。
- 元のHSTだけで短期再生成するとEURJPYの不整合末尾が全バイト一致で再現した。実際の翌日データを一時取り込みし、生成対象を6月末までに限定すると両通貨で正常な末尾が得られた。取得履歴の絶対末尾を生成するときも時刻検証を省略せず、未来の価格を捏造して補わない。
- この個別修復は通常の差分処理ではない。通常更新の不一致拒否・未完成末尾の一致条件は維持する。`repair_fxt_tail.py` の復元は `uv run python history_update/repair_fxt_tail.py rollback --work <修復run>/<SYMBOL>-repair`。検証済み修復後に別の更新があればハッシュ不一致で復元を拒否する。
- 9組の履歴期間延長は、後続の `data/history-update/20261128_history_update_repaired_v3` で完了した。既存本体を保持して計41,731,093レコード（2,336,941,208バイト）を追記し、9本の全期間検査・楽天仕様・27件のProbe・12HSTの全バー照合を完了。完了記録は `artifacts/mt4-history-update/20261128_history_update_repaired/result.json`。次回のbaseline-dirは同成功runの `csv`。6月末の個別修復記録と差分更新記録は区別する。
- 2026-11-28に取得した3CSVの最新は2026-10-30 23:49（データ表記時刻）。11月分を取得できたと報告しない。
- 同日の通常更新run `data/history-update/20261128_history_update` では既存9FXT検査と全12HSTのネイティブ取り込み・全バー照合に成功したが、最新部の試験生成でEURJPY M15の2026-10-30 23:45バー256レコードのモデル時刻不整合が再発した。`pilot/failure.json` に詳細を保存。FXT差分は未適用、HST63本・共有設定・属性は復元、新規12HSTは退避済みでstateは `failed_restored`。取得CSVの絶対末尾を安全に生成できるまで期間延長を完了扱いしない。

適用記録は `fxt_delta.py` が保存した最新manifestを読み直してからverifiedへ更新し、適用前に読み込んだ古い辞書で整合確認フラグを消さない。2026-11-28の初回完了集計で発見した記録不具合は修正済み。`verify_applied_fxt.py` はFXTを読み取り専用で再監査し、元ヘッダー＋保持部分＋保存末尾からの元全体SHA、追記SHA、更新後全体SHA、構造ヘッダーを照合して証拠を保存する。実データの再適用は行わない。
