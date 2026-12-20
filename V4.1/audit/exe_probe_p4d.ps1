Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Text;using System.Runtime.InteropServices;
public class F{
 [DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")]public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll",CharSet=CharSet.Unicode)]public static extern int GetWindowTextW(IntPtr h,StringBuilder s,int n);
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")]public static extern bool PostMessageW(IntPtr h,uint m,IntPtr w,IntPtr l);
 [DllImport("user32.dll")]public static extern bool IsWindowEnabled(IntPtr h);
 public struct RECT{public int L,T,R,B;}
}
"@
function Shot([string]$path){
  $p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
  $h=$p.MainWindowHandle
  $r=New-Object F+RECT; [F]::GetWindowRect($h,[ref]$r)|Out-Null
  $w=$r.R-$r.L; $ht=$r.B-$r.T
  $bmp=New-Object System.Drawing.Bitmap $w,$ht
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L,$r.T,0,0,(New-Object System.Drawing.Size $w,$ht))
  $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "shot $path"
}
$audit='E:\标准色查找器\new-chat\标准色助手\V4.1\audit'
$dlg=[IntPtr]46072432
# 用主窗句柄之外的弹窗句柄：从前景窗口取
$h=[F]::GetForegroundWindow()
$sb=New-Object System.Text.StringBuilder 256; [F]::GetWindowTextW($h,$sb,256)|Out-Null
"foreground: $($sb.ToString()) hwnd=$h enabled=$([F]::IsWindowEnabled($h))"
[F]::SetForegroundWindow($h)|Out-Null; Start-Sleep -Milliseconds 400
# 直接发 Enter 键消息到弹窗
[F]::PostMessageW($h,0x0100,[IntPtr]0x0D,[IntPtr]0x001C0001)|Out-Null
Start-Sleep -Milliseconds 200
[F]::PostMessageW($h,0x0101,[IntPtr]0x0D,[IntPtr]0xC01C0001)|Out-Null
Start-Sleep -Seconds 3
Shot (Join-Path $audit 'p4_exe_enter.png')
"done"