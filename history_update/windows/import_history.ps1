param([Parameter(Mandatory=$true)][string]$PlanFile,[switch]$Commit)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class MTHistoryImport {
 [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h,uint m,IntPtr w,IntPtr l);
 [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h,uint m,IntPtr w,IntPtr l);
 [DllImport("user32.dll",CharSet=CharSet.Unicode,EntryPoint="SendMessageW")] public static extern IntPtr SetText(IntPtr h,uint m,IntPtr w,string text);
}
'@
$plan=Get-Content -LiteralPath $PlanFile -Raw -Encoding UTF8 | ConvertFrom-Json
$p=Get-Process terminal
if(@($p).Count -ne 1 -or $p.Path -ne 'C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe'){throw 'Expected one backtest terminal'}
$root=[System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
foreach($item in $plan){
 if($item.added_rows -eq 0){continue}
 $csv=$item.csv_windows
 if(-not (Test-Path -LiteralPath $csv)){throw 'CSV missing'}
 if((Get-FileHash -LiteralPath $csv -Algorithm SHA256).Hash.ToLower() -ne $item.csv_sha256){throw 'CSV changed'}
 $period=if($item.period -eq 60){'H1'}else{'M'+$item.period}
 & (Join-Path $PSScriptRoot 'select_history.ps1') -Symbol $item.symbol -Period $period | Out-Null
 $history=$root.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,'#32770')))
 if($history.Current.Name -notlike "*$($item.symbol),$period"){throw 'Wrong selected history'}
 $countControl=$history.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty,'1270')))
 $before=[long]([regex]::Match($countControl.Current.Name,'\d+').Value)
 if($before -ne $item.before_rows){throw 'Record count changed; prepare a fresh import plan'}
 $button=$history.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty,'1161')))
 [MTHistoryImport]::PostMessage([IntPtr]$button.Current.NativeWindowHandle,0xF5,[IntPtr]0,[IntPtr]0)|Out-Null
 $dialog=$null
 for($attempt=0;$attempt -lt 100;$attempt++){
  $dialog=$history.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,'#32770')))
  if($dialog){break};Start-Sleep -Milliseconds 100
 }
 if(-not $dialog -or $dialog.Current.Name -notlike "*$($item.symbol),$period"){throw 'Import dialog unavailable'}
 $controls=@{}
 foreach($c in $dialog.FindAll([System.Windows.Automation.TreeScope]::Children,[System.Windows.Automation.Condition]::TrueCondition)){$controls[$c.Current.AutomationId]=$c}
 foreach($id in @('1305','1306','1297')){if($controls[$id].Current.Name -ne '0'){throw 'Import skips/time offset must be zero'}}
 if($controls['1291'].Current.Name -ne ','){throw 'CSV separator must be comma'}
 [MTHistoryImport]::SendMessage([IntPtr]$controls['1384'].Current.NativeWindowHandle,0xF1,[IntPtr]1,[IntPtr]0)|Out-Null
 [MTHistoryImport]::SendMessage([IntPtr]$controls['1287'].Current.NativeWindowHandle,0xF1,[IntPtr]0,[IntPtr]0)|Out-Null
 [MTHistoryImport]::SetText([IntPtr]$controls['1133'].Current.NativeWindowHandle,0xC,[IntPtr]0,$csv)|Out-Null
 [MTHistoryImport]::PostMessage([IntPtr]$controls['1022'].Current.NativeWindowHandle,0xF5,[IntPtr]0,[IntPtr]0)|Out-Null
 $open=$null
 for($attempt=0;$attempt -lt 100;$attempt++){
  $open=$dialog.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,'#32770')))
  if($open){break};Start-Sleep -Milliseconds 100
 }
 if(-not $open -or $open.Current.Name -ne '開く'){throw 'File picker unavailable'}
 $filename=$open.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty,'1148')))
 if($filename.Current.Name -ne [IO.Path]::GetFileName($csv)){throw 'Unexpected file picker name'}
 $button=$open.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty,'1')))
 [MTHistoryImport]::PostMessage([IntPtr]$button.Current.NativeWindowHandle,0xF5,[IntPtr]0,[IntPtr]0)|Out-Null
 $ready=$false
 for($attempt=0;$attempt -lt 600;$attempt++){
  $rows=[MTHistoryImport]::SendMessage([IntPtr]$controls['1265'].Current.NativeWindowHandle,0x1004,[IntPtr]0,[IntPtr]0).ToInt64()
  if($rows -eq $item.added_rows){$ready=$true;break};Start-Sleep -Milliseconds 100
 }
 if(-not $ready){throw 'Preview row count mismatch; import not committed'}
 $id=if($Commit){'1'}else{'2'}
 [MTHistoryImport]::PostMessage([IntPtr]$controls[$id].Current.NativeWindowHandle,0xF5,[IntPtr]0,[IntPtr]0)|Out-Null
 $expected=if($Commit){$item.expected_rows}else{$item.before_rows}
 $ready=$false
 for($attempt=0;$attempt -lt 1800;$attempt++){
  $child=$history.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,'#32770')))
  $rows=[long]([regex]::Match($countControl.Current.Name,'\d+').Value)
  if(-not $child -and $rows -eq $expected){$ready=$true;break};Start-Sleep -Milliseconds 100
 }
 if(-not $ready){throw 'Post-import count/dialog check failed; stop and restore from backup'}
 @{symbol=$item.symbol;period=$period;rows=$rows;committed=[bool]$Commit}|ConvertTo-Json -Compress
}
