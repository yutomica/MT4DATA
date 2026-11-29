param([Parameter(Mandatory=$true)][int]$ProcessId,[switch]$CloseTerminal)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class MTCloseHistory {
 [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h,uint m,IntPtr w,IntPtr l);
}
'@
$p=Get-Process -Id $ProcessId
if($p.Path -ne 'C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe'){throw 'Wrong terminal'}
$root=[System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
for($n=0;$n -lt 5;$n++){
 $dialog=$root.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,'#32770')))
 if(-not $dialog){break}
 while($true){
  $child=$dialog.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,'#32770')))
  if(-not $child){break};$dialog=$child
 }
 [MTCloseHistory]::PostMessage([IntPtr]$dialog.Current.NativeWindowHandle,0x10,[IntPtr]0,[IntPtr]0)|Out-Null
 Start-Sleep -Milliseconds 300
}
if($CloseTerminal){
 if(-not $p.CloseMainWindow()){throw 'Could not request terminal shutdown'}
 if(-not $p.WaitForExit(30000)){throw 'Terminal has not exited; no force termination'}
}
@{closedDialogs=$true;terminalClosed=[bool]$CloseTerminal}|ConvertTo-Json -Compress
