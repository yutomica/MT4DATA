"""SHA-256 with native Windows sequential I/O for large NTFS files."""
import hashlib,subprocess
from pathlib import Path

def sha256_file(path):
    path=Path(path).resolve();before=path.stat()
    if str(path).startswith('/mnt/c/') and before.st_size>=64*1024*1024:
        windows=subprocess.check_output(['wslpath','-w',str(path)],text=True).strip().replace("'","''")
        digest=subprocess.check_output(['/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NonInteractive','-Command',f"$ErrorActionPreference='Stop'; (Get-FileHash -LiteralPath '{windows}' -Algorithm SHA256).Hash.ToLower()"],text=True).strip()
        if len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):raise ValueError('Invalid native hash output')
    else:
        with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    after=path.stat()
    if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('File changed during hash')
    return digest
