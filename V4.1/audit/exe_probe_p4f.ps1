# 补测：键盘切到「可直接使用」行，再打开「全部 12」候选抽屉，验证用户模式抽屉无匹配分
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Runtime.InteropServices;
public class R{
 [DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);
 public struct RECT{public int L,T,R,B;}
}
"@
function Shot([string]$path){
  $p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
  $h=$p.MainWindowHandle
  $r=New-Object R+RECT; [R]::GetWindowRect($h,[ref]$r)|Out-Null
  $w=$r.R-$r.L; $ht=$r.B-$r.T
  $bmp=New-Object System.Drawing.Bitmap $w,$ht
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L,$r.T,0,0,(New-Object System.Drawing.Size $w,$ht))
  $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "shot $path  ($($r.L),$($r.T),$w x $ht)"
}
$audit='E:\标准色查找器\new-chat\标准色助手\V4.1\audit'
$p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
$r=New-Object R+RECT; [R]::GetWindowRect($p.MainWindowHandle,[ref]$r)|Out-Null
"rect: $($r.L),$($r.T),$($r.R),$($r.B)"
[R]::SetForegroundWindow($p.MainWindowHandle)|Out-Null; Start-Sleep -Milliseconds 500

# 表格聚焦：点第 1 行再按 Down 两次
$cx=$r.L+700; $cy=$r.T+245
[R]::SetCursorPos($cx,$cy)|Out-Null; Start-Sleep -Milliseconds 150
[R]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 80
[R]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 500
[System.Windows.Forms.SendKeys]::SendWait("{DOWN}{DOWN}")
Start-Sleep -Seconds 2
Shot (Join-Path $audit 'p4_exe_direct_detail.png')

# 打开候选抽屉（「全部 12」按钮）
$bx=$r.L+1389; $by=$r.T+603
[R]::SetCursorPos($bx,$by)|Out-Null; Start-Sleep -Milliseconds 200
[R]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 90
[R]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Seconds 2
Shot (Join-Path $audit 'p4_exe_drawer.png')
"done"