# 在已恢复的窗口内：点第 3 行（可直接使用）→ 截详情；点「全部 12」→ 截候选抽屉
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Runtime.InteropServices;
public class S{
 [DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);
 [DllImport("user32.dll")]public static extern bool ShowWindow(IntPtr h,int c);
 public struct RECT{public int L,T,R,B;}
}
"@
function Shot([string]$path){
  $p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
  $h=$p.MainWindowHandle
  $r=New-Object S+RECT; [S]::GetWindowRect($h,[ref]$r)|Out-Null
  $w=$r.R-$r.L; $ht=$r.B-$r.T
  $bmp=New-Object System.Drawing.Bitmap $w,$ht
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L,$r.T,0,0,(New-Object System.Drawing.Size $w,$ht))
  $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "shot $path ($($r.L),$($r.T),$w x $ht)"
}
function Click($r,[int]$ix,[int]$iy){
  [S]::SetCursorPos($r.L+$ix,$r.T+$iy)|Out-Null; Start-Sleep -Milliseconds 150
  [S]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 80
  [S]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 500
}
$audit='E:\标准色查找器\new-chat\标准色助手\V4.1\audit'
$p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
[S]::ShowWindow($p.MainWindowHandle,3)|Out-Null; Start-Sleep -Milliseconds 900
[S]::SetForegroundWindow($p.MainWindowHandle)|Out-Null; Start-Sleep -Milliseconds 600
$r=New-Object S+RECT; [S]::GetWindowRect($p.MainWindowHandle,[ref]$r)|Out-Null
"rect: $($r.L),$($r.T),$($r.R),$($r.B)"
# 最大化后图像坐标 = 屏幕坐标 + 8
Click $r 408 403      # 第 3 行（黑色·可直接使用）
Start-Sleep -Seconds 2
Shot (Join-Path $audit 'p4_exe_direct_detail.png')
Click $r 1397 743      # 详情里「全部 12」
Start-Sleep -Seconds 3
Shot (Join-Path $audit 'p4_exe_drawer.png')
"done"