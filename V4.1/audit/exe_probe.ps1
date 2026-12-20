# Preview 3 EXE 实机探针：粘贴色单 -> 查询 -> 截窗 -> 打开查询设置 -> 截窗
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Runtime.InteropServices;
public class P3{
 [DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);
 [DllImport("user32.dll")]public static extern bool ShowWindow(IntPtr h,int c);
 public struct RECT{public int L,T,R,B;}
}
"@
function Click([int]$x,[int]$y){
  [P3]::SetCursorPos($x,$y)|Out-Null; Start-Sleep -Milliseconds 120
  [P3]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 60
  [P3]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 400
}
function Shot([string]$path){
  $p=Get-Process -Name 'WF标准色查询助手_V4.1Preview3'
  $h=$p.MainWindowHandle
  $r=New-Object P3+RECT; [P3]::GetWindowRect($h,[ref]$r)|Out-Null
  $w=$r.R-$r.L; $ht=$r.B-$r.T
  $bmp=New-Object System.Drawing.Bitmap $w,$ht
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L,$r.T,0,0,(New-Object System.Drawing.Size $w,$ht))
  $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "shot $path"
}

$exe='E:\标准色查找器\new-chat\标准色助手\V4.1\dist\WF标准色查询助手_V4.1Preview3\WF标准色查询助手_V4.1Preview3.exe'
$audit='E:\标准色查找器\new-chat\标准色助手\V4.1\audit'
Get-Process -Name 'WF标准色查询助手_V4.1Preview3' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
Start-Process -FilePath $exe | Out-Null
Start-Sleep -Seconds 15

$p=Get-Process -Name 'WF标准色查询助手_V4.1Preview3'
[P3]::ShowWindow($p.MainWindowHandle,3)|Out-Null; Start-Sleep -Milliseconds 700
[P3]::SetForegroundWindow($p.MainWindowHandle)|Out-Null; Start-Sleep -Milliseconds 600

Click 180 300
Set-Clipboard -Value "ZH1047 深蓝色 牛仔`r`n2301 米色 坑条`r`n云感绒 卡其色`r`n日本棉 雾霾蓝"
Start-Sleep -Milliseconds 500
[System.Windows.Forms.SendKeys]::SendWait("^v"); Start-Sleep -Seconds 1
[System.Windows.Forms.SendKeys]::SendWait("^{ENTER}"); Start-Sleep -Seconds 3
Click 1379 669
Start-Sleep -Seconds 22
Shot (Join-Path $audit 'p3_exe_query_v3.png')

Click 320 870
Start-Sleep -Seconds 2
Shot (Join-Path $audit 'p3_exe_settings_v2.png')
"done"