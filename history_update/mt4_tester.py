"""Run the standard tester and remove the input and reports it created."""
from pathlib import Path
import shutil
import subprocess
import uuid

UTILS = Path(__file__).resolve().parents[2] / 'EABuilder/.agents/mt4/utils'
PS = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
TERMINAL = r'C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe'
ROOT = Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE')


def windows_path(path):
    return subprocess.check_output(['wslpath', '-w', str(path)], text=True).strip()


def launcher_command(config=None, *, preflight=False):
    cmd = [PS, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
           '-File', windows_path(UTILS / 'Start-Mt4Background.ps1'), '-TerminalPath', TERMINAL]
    if config is None:
        cmd.append('-OpenHistory')
    else:
        cmd += ['-ConfigPath', windows_path(config)]
    if preflight:
        cmd.append('-ValidateOnly')
    return cmd


def run_tester(root, settings, report):
    token = f'mt4data-{uuid.uuid4().hex}'
    tester = root / 'tester'
    config = tester / f'{token}.ini'
    report_dir = tester / 'tmpdir'
    native_report = report_dir / f'{token}.html'
    subprocess.run(launcher_command(config, preflight=True), check=True)
    stream = config.open('x')
    try:
        with stream:
            stream.write(f'{settings.rstrip()}\nTestReport=tester\\tmpdir\\{token}.html\n')
        subprocess.run(launcher_command(config), check=True)
        if not native_report.is_file() or not native_report.stat().st_size:
            raise ValueError('Tester report missing')
        shutil.copy2(native_report, report)
    finally:
        if not terminal_running():
            for path in report_dir.glob(f'{token}.*'):
                path.unlink()
            config.unlink(missing_ok=True)


def terminal_running():
    return subprocess.check_output(
        [PS, '-NoProfile', '-NonInteractive', '-Command',
         '@(Get-Process terminal -ErrorAction SilentlyContinue).Count'], text=True
    ).strip() != '0'
