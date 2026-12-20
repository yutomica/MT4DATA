param([Parameter(Mandatory=$true)][string]$StatePath)
$ErrorActionPreference='Stop'
if(@(Get-Process terminal -ErrorAction SilentlyContinue).Count -ne 0){throw 'Another MT4 is running'}
if(Test-Path -LiteralPath $StatePath){throw 'Existing GUI state file'}
$terminal='C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe'
$launcher=Join-Path $PSScriptRoot '..\..\..\EABuilder\.agents\mt4\utils\Start-Mt4Background.ps1'
$launcher=(Get-Item -LiteralPath $launcher).FullName
$processId=& $launcher -TerminalPath $terminal -OpenHistory
@{pid=$processId;terminal=$terminal}|ConvertTo-Json|Set-Content -LiteralPath $StatePath -Encoding UTF8
$p=Get-Process -Id $processId
$p.WaitForInputIdle(15000)|Out-Null
Add-Type -AssemblyName System.Windows.Forms
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class MTOpenHistory {
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h,uint m,IntPtr w,IntPtr l);
}
'@
$p.Refresh()
[MTOpenHistory]::SetForegroundWindow($p.MainWindowHandle)|Out-Null
[MTOpenHistory]::PostMessage($p.MainWindowHandle,0x100,[IntPtr]0x71,[IntPtr]0)|Out-Null
Start-Sleep -Milliseconds 500
@{pid=$p.Id;status='history_requested'}|ConvertTo-Json -Compress
