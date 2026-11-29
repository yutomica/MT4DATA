param([string]$Symbol='USDJPY',[string]$Period='M1',[switch]$OpenImport)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public class MTTree {
 [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h,uint m,IntPtr w,IntPtr l);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h,uint m,IntPtr w,IntPtr l);
 [DllImport("kernel32.dll")] public static extern IntPtr OpenProcess(uint access,bool inherit,int pid);
 [DllImport("kernel32.dll")] public static extern IntPtr VirtualAllocEx(IntPtr p,IntPtr address,uint size,uint alloc,uint protect);
 [DllImport("kernel32.dll")] public static extern bool WriteProcessMemory(IntPtr p,IntPtr address,byte[] data,uint size,out UIntPtr written);
 [DllImport("kernel32.dll")] public static extern bool ReadProcessMemory(IntPtr p,IntPtr address,byte[] data,uint size,out UIntPtr read);
 [DllImport("kernel32.dll")] public static extern bool VirtualFreeEx(IntPtr p,IntPtr address,uint size,uint type);
 [DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr h);
 public static string Text(IntPtr tree,IntPtr item,IntPtr process,IntPtr remote) {
  byte[] data=new byte[40]; UIntPtr count;
  Array.Copy(BitConverter.GetBytes((uint)1),0,data,0,4);
  Array.Copy(BitConverter.GetBytes((uint)item.ToInt64()),0,data,4,4);
  Array.Copy(BitConverter.GetBytes((uint)(remote.ToInt64()+64)),0,data,16,4);
  Array.Copy(BitConverter.GetBytes(256),0,data,20,4);
  if(!WriteProcessMemory(process,remote,data,40,out count))throw new Exception("UI text request failed");
  if(SendMessage(tree,0x113E,IntPtr.Zero,remote)==IntPtr.Zero)throw new Exception("Tree item unavailable");
  byte[] text=new byte[512];
  if(!ReadProcessMemory(process,new IntPtr(remote.ToInt64()+64),text,512,out count))throw new Exception("UI text read failed");
  return Encoding.Unicode.GetString(text).Split('\0')[0];
 }
}
'@
$p=Get-Process terminal
if (@($p).Count -ne 1) {throw 'Expected exactly one MT4'}
if($p.Path -ne 'C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe'){throw 'Wrong MT4'}
$root=[System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
$dialog=$root.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,'#32770')))
if(-not $dialog){
 [MTTree]::PostMessage($p.MainWindowHandle,0x100,[IntPtr]0x71,[IntPtr]0)|Out-Null
 Start-Sleep -Milliseconds 500
 $dialog=$root.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,'#32770')))
}
if(-not $dialog){throw 'History center did not open'}
$tree=$dialog.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty,'1350')))
$treeH=[IntPtr]$tree.Current.NativeWindowHandle
$process=[MTTree]::OpenProcess(0x438,$false,$p.Id)
if($process -eq [IntPtr]::Zero){throw 'Cannot access UI control buffer'}
$remote=[MTTree]::VirtualAllocEx($process,[IntPtr]::Zero,1024,0x3000,4)
if($remote -eq [IntPtr]::Zero -or $remote.ToInt64() -gt [uint32]::MaxValue){throw 'Unsupported tree control architecture'}
try {
 $stack=New-Object 'Collections.Generic.Stack[IntPtr]'
 $stack.Push([MTTree]::SendMessage($treeH,0x110A,[IntPtr]0,[IntPtr]0))
 $match=[IntPtr]::Zero
 while($stack.Count){
  $item=$stack.Pop()
  if($item -eq [IntPtr]::Zero){continue}
  $name=[MTTree]::Text($treeH,$item,$process,$remote)
  if($name -eq $Symbol){$match=$item;break}
  $stack.Push([MTTree]::SendMessage($treeH,0x110A,[IntPtr]1,$item))
  $stack.Push([MTTree]::SendMessage($treeH,0x110A,[IntPtr]4,$item))
 }
 if($match -eq [IntPtr]::Zero){throw 'Symbol not found'}
 [MTTree]::SendMessage($treeH,0x110B,[IntPtr]9,$match)|Out-Null
 [MTTree]::SendMessage($treeH,0x100,[IntPtr]0x0D,[IntPtr]0)|Out-Null
 [MTTree]::SendMessage($treeH,0x1114,[IntPtr]0,$match)|Out-Null
 $rect=New-Object byte[] 16
 [BitConverter]::GetBytes([uint32]$match.ToInt64()).CopyTo($rect,0)
 $count=[UIntPtr]::Zero
 [MTTree]::WriteProcessMemory($process,$remote,$rect,16,[ref]$count)|Out-Null
 if([MTTree]::SendMessage($treeH,0x1104,[IntPtr]1,$remote) -eq [IntPtr]::Zero){throw 'Tree rectangle unavailable'}
 [MTTree]::ReadProcessMemory($process,$remote,$rect,16,[ref]$count)|Out-Null
 $x=[BitConverter]::ToInt32($rect,0)+4
 $y=[BitConverter]::ToInt32($rect,4)+4
 [MTTree]::SendMessage($treeH,0x203,[IntPtr]1,[IntPtr](($y -shl 16) -bor $x))|Out-Null
 [MTTree]::SendMessage($treeH,0x202,[IntPtr]0,[IntPtr](($y -shl 16) -bor $x))|Out-Null
 Start-Sleep -Milliseconds 300
 $child=[MTTree]::SendMessage($treeH,0x110A,[IntPtr]4,$match)
 $selected=[IntPtr]::Zero
 while($child -ne [IntPtr]::Zero){
  $name=[MTTree]::Text($treeH,$child,$process,$remote)
  if($name.EndsWith("($Period)")){$selected=$child;break}
  $child=[MTTree]::SendMessage($treeH,0x110A,[IntPtr]1,$child)
 }
 if($selected -eq [IntPtr]::Zero){throw 'Period not found'}
 [MTTree]::SendMessage($treeH,0x110B,[IntPtr]9,$selected)|Out-Null
 [MTTree]::SendMessage($treeH,0x100,[IntPtr]0x0D,[IntPtr]0)|Out-Null
 [MTTree]::SendMessage($treeH,0x1114,[IntPtr]0,$selected)|Out-Null
 $rect=New-Object byte[] 16
 [BitConverter]::GetBytes([uint32]$selected.ToInt64()).CopyTo($rect,0)
 $count=[UIntPtr]::Zero
 [MTTree]::WriteProcessMemory($process,$remote,$rect,16,[ref]$count)|Out-Null
 if([MTTree]::SendMessage($treeH,0x1104,[IntPtr]1,$remote) -eq [IntPtr]::Zero){throw 'Tree rectangle unavailable'}
 [MTTree]::ReadProcessMemory($process,$remote,$rect,16,[ref]$count)|Out-Null
 $x=[BitConverter]::ToInt32($rect,0)+4
 $y=[BitConverter]::ToInt32($rect,4)+4
 [MTTree]::SendMessage($treeH,0x203,[IntPtr]1,[IntPtr](($y -shl 16) -bor $x))|Out-Null
 [MTTree]::SendMessage($treeH,0x202,[IntPtr]0,[IntPtr](($y -shl 16) -bor $x))|Out-Null
 Start-Sleep -Milliseconds 300
 Start-Sleep -Milliseconds 500
 if($dialog.Current.Name -notlike "*${Symbol},${Period}"){throw 'Selected history does not match request'}
 if($OpenImport){
  $button=$dialog.FindFirst([System.Windows.Automation.TreeScope]::Children,(New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty,'1161')))
  [MTTree]::PostMessage([IntPtr]$button.Current.NativeWindowHandle,0xF5,[IntPtr]0,[IntPtr]0)|Out-Null
 }
 @{selected=$name;dialog=$dialog.Current.Name} | ConvertTo-Json -Compress
} finally {
 [MTTree]::VirtualFreeEx($process,$remote,0,0x8000)|Out-Null
 [MTTree]::CloseHandle($process)|Out-Null
}
