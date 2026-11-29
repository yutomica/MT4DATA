# 履歴更新と記録の見方

## 処理の流れ

1. FXTFから原本を取得し、ZIP/CSVの形式とSHA-256を検証する。
2. 前回成功runのCSVと照合し、差分CSV・HST取り込み計画を作る。
3. 既存FXT全対象を検査し、欠損候補・境界・容量を確認する。
4. HST・共有設定・FXT復元情報を保全し、MT4のネイティブ機能で差分を取り込む。
5. 必要な区間のFXTを生成する。既知の末尾異常は隔離再生で修復し、再検証する。
6. 検証済み差分だけを適用し、専用パッチャーで楽天仕様4項目を反映する。
7. 全期間検査、旧期間・境界・末尾Probe、HST照合とハッシュ検証を完了する。
8. 全組の成功後にrunを `complete` とし、集計結果を保存する。

具体的なコマンドは[実行リファレンス](../.agents/skills/mt4-history_update-from-fxtf/references/execution.md)、修復の条件は[修復リファレンス](../.agents/skills/mt4-history_update-from-fxtf/references/repair.md)を参照してください。実装は `history_update/`、Windows操作はその下の `windows/`、テストは `tests/` にあります。

## データと記録

配置と命名の正本は [PROJECT_MAP.md](../PROJECT_MAP.md) です。更新runにはCSV・生成候補・状態・復元情報が、artifactsには集計結果や検証記録が入ります。新規runでは同じrun-idを使って両者を対応させます。

過去runには別runの検査・生成物への参照が残っています。失敗runも復元証跡や再利用元になるため、移動・削除せず保持します。フォルダの日時や名前だけで成功と判断せず、`state.json` と完了記録を確認してください。

## 既存run一覧

2026-11-29に状態ファイルを確認した一覧です。リンク先はローカルのGit管理外ファイルです。

| run | 状態 | 記録 |
|---|---|---|
| `20261128_history_update` | `failed_restored` | [state](../data/history-update/20261128_history_update/state.json)・[失敗結果](../artifacts/mt4-history-update/20261128_history_update/result.json) |
| `20261128_history_update_repaired` | `failed_restored` | [state](../data/history-update/20261128_history_update_repaired/state.json) |
| `20261128_history_update_repaired_v2` | `failed_restored` | [state](../data/history-update/20261128_history_update_repaired_v2/state.json) |
| `20261128_history_update_repaired_v3` | `complete` | [state](../data/history-update/20261128_history_update_repaired_v3/state.json)・[完了結果](../artifacts/mt4-history-update/20261128_history_update_repaired/result.json) |

過去の完了結果フォルダ名には `v3` が含まれませんが、result.json内のrun参照先は成功した `v3` です。9組の差分更新・全期間検査・楽天仕様・27件のProbe・全12HST照合が記録されています。

6月末の既存末尾破損の修復は別作業です。[修復結果](../artifacts/mt4-history-update/20261128_tail_repair/repair-summary.json)を参照してください。旧 `20261128_implementation_validation.json` は修復前の記録です。

## 失敗と復元

通常失敗時は更新処理の復元経路を使い、元全体ハッシュとWindows属性の一致を確認します。強制終了などで復元処理が動かなかった場合は、残存ロック・退避元ファイル・transaction manifestを確認し、実行リファレンスに従って復元します。未復元箇所がある状態で追加更新しません。

失敗runのstateを手動で成功へ書き換えません。原因を修正して新しいrunを作り、ハッシュ照合済みの取得物・検証済み生成物だけを再利用します。

## 2026-11-29の配置整理

テストを `tests/`、PowerShellを `history_update/windows/`、CFD取得ソースを `mql4/scripts/` に分離しました。欠損レポートは `artifacts/reports/missing-data/`、EX4とコンパイルログは `artifacts/builds/mql4/`、移行記録は `artifacts/migration/` へ移動しました。

[移動一覧と移動時SHA-256](../artifacts/migration/20261129_layout.json)を保存しています。移動後に参照パスを修正したファイルでは、このハッシュは参照修正前の値です。既存データ・過去run・認証プロファイル・実HST/FXTは変更していません。
