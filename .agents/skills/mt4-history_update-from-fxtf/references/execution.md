# FXT差分更新の実行

MT4DATAルートから実行します。入力は各通貨ペアの既存ファイルを指すJSON配列です。要素は `symbol`、CSVまたはZIPの絶対 `path`、ファイルの `sha256` を含みます。楽天仕様CSVは標準FXTと照合してください。

```bash
uv run --locked python -B history_update/run_history_update.py \
  --downloads /path/to/inputs.json --spec-csv /path/to/rakuten-spec.csv
```

標準サーバーのM1 HSTを既定の基準にします。別途用意した整形済み価格履歴を使う場合は `--baseline-dir` を指定します。標準のHSTを超えてFXTだけを延長済みの場合、次回入力はそのHST末尾との重複から更新対象期間まで連続して収録している必要があります。

準備結果の欠損候補を確認した後、同じ引数に `--apply --approved-gaps <準備結果のダイジェスト>` を追加します。標準MT4の共有ランチャーで一時的にHSTを取り込んで差分FXTを生成し、元のHSTと設定を復元してから、差分を適用したFXTを検証します。

作業領域はMT4DATAルート直下の `.mt4data-update-work` です。更新成功時、適用前の終了時、または失敗後の復元確認時に削除します。更新済みFXTと実行時に指定した入力は残ります。
