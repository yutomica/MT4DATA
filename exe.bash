#!/usr/bin/env bash

set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
input_dir="${1:-${script_dir}/data/fxtf_raw_202608}"
output_dir="${2:-${script_dir}/data/processed_202608}"

mkdir -p -- "${output_dir}"

shopt -s nullglob
input_files=("${input_dir}"/*_M1.csv)

if ((${#input_files[@]} == 0)); then
    echo "入力ファイルが見つかりません: ${input_dir}/*_M1.csv" >&2
    exit 1
fi

for input_file in "${input_files[@]}"; do
    filename="$(basename -- "${input_file}")"
    output_file="${output_dir}/${filename%.csv}_cleaned.csv"

    echo "処理中: ${filename}"
    uv run --project "${script_dir}" python "${script_dir}/history_update/update_csv.py" --input "${input_file}" -o "${output_file}"
done
