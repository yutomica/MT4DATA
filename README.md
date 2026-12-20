# MT4DATA

Rakutenバックテスト専用MT4のFXT差分更新を扱うプロジェクトです。生成するティックはM1 OHLCに基づく擬似ティックです。

## 入口

- [PROJECT_MAP.md](PROJECT_MAP.md)：ローカル・外部環境のパスの正本、データ配置の規則。
- [履歴更新スキル](.agents/skills/mt4-history_update-from-fxtf/SKILL.md)：更新時の必須確認と安全条件。
- [実行リファレンス](.agents/skills/mt4-history_update-from-fxtf/references/execution.md)：取得・準備・適用・復元の詳細。
- [AGENTS.md](AGENTS.md)：Codexの作業規約。

## フォルダ構成

```text
MT4DATA/
├── README.md / AGENTS.md / PROJECT_MAP.md
├── pyproject.toml / uv.lock / .python-version / .gitignore
├── exe.bash                    # 複数CSVの一括整形
├── .agents/skills/             # 作業手順・実行リファレンス
├── history_update/             # Python実装の正本
│   └── windows/                # Windows操作用PowerShell
├── tests/                      # 回帰テスト
├── mql4/scripts/               # CFD取得用MQL4ソース
├── data/                       # 取得原本・整形結果・更新run・実行環境
└── artifacts/                  # 検証結果・レポート・ビルド成果物・移行記録
```

`data/`・`artifacts/`・`.venv/` はGit管理外です。過去のデータ・runはパスを維持しています。新規配置の規則はPROJECT_MAP.mdを参照してください。認証済みEdgeプロファイルは共有しないでください。

## Python環境

WSLでMT4DATAルートから実行します。Python 3.12以上とuvを使用します。

```bash
uv sync --locked
```

Windows操作は本PCのWindows PowerShellを使います。Windows版PythonとWSL版Pythonの環境は分けて管理します。

## CSVの整形

単一CSVの整形例です。出力には新しいパスを指定してください。

```bash
uv run python history_update/update_csv.py \
  --input data/raw/fxtf/20261129/USDJPY_M1.csv \
  -o data/processed/20261129/USDJPY_M1_cleaned.csv
```

複数の `*_M1.csv` を処理する場合は入力・出力フォルダを指定します。

```bash
bash exe.bash data/raw/fxtf/20261129 data/processed/20261129
```

日付と入力パスは実際の取得物に合わせて変更してください。引数省略時は従来の初回データを処理します。CSV整形だけではMT4の履歴は更新されません。

## MT4履歴の差分更新

[実行リファレンス](.agents/skills/mt4-history_update-from-fxtf/references/execution.md) に従います。差分適用後に残すのは更新済みの標準FXTです。入力として指定したファイルは保持し、実行用の作業ファイルは片付けます。


## 回帰テスト

実HST/FXTを更新せず、一時ファイルで検証します。変更の影響するテストを実行してください。実行例：

```bash
set -e
for test in tests/test_*.py; do
  uv run python "$test"
done
```

個別実行例：

```bash
uv run python tests/test_csv.py
uv run python tests/test_fxt_delta.py
```
