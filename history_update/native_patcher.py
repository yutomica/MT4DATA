"""Run the unchanged canonical patcher with an equivalence-verified Windows runtime."""
import json
import subprocess
from pathlib import Path
from file_hash import sha256_file

CONFIG = Path(__file__).resolve().parents[1] / 'data/runtime/native-patcher.json'
PS = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'

def win(path):
    return subprocess.check_output(['wslpath', '-w', str(Path(path).resolve())], text=True).strip()

def native_command(runtime, script, target, spec, symbol, period, manifest):
    args = [win(runtime), win(script), win(target), '--spec-csv', win(spec),
            '--symbol', symbol, '--period', str(period), '--model', '0', '--manifest', win(manifest)]
    quoted = ' '.join("'" + arg.replace("'", "''") + "'" for arg in args)
    return [PS, '-NoProfile', '-NonInteractive', '-Command',
            "$ErrorActionPreference='Stop'; & " + quoted + '; exit $LASTEXITCODE']

def patch_command(exec_root, target, spec, symbol, period, manifest):
    script = exec_root / 'utils/patch_fxt_broker_spec.py'
    if CONFIG.is_file():
        config = json.loads(CONFIG.read_text())
        runtime = Path(config['runtime'])
        if (config['status'] != 'equivalent' or sha256_file(runtime) != config['runtime_sha256']
                or sha256_file(script) != config['patcher_sha256']):
            raise ValueError('Native patcher verification is stale')
        return native_command(runtime, script, target, spec, symbol, period, manifest)
    return [str(exec_root / '.venv/bin/python'), str(script), str(target), '--spec-csv', str(spec),
            '--symbol', symbol, '--period', str(period), '--model', '0', '--manifest', str(manifest)]
