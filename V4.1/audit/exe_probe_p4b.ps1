# 补探针：确认弹窗用 Enter 提交，再截查询结果与设置
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Runtime.InteropServices;
public class P4b{
 [DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);
 public struct RECT{public int L,T,R,B;}
}
"@
function Click([int]$x,[int]$y){
  [P4b]::SetCursorPos($x,$y)|Out-Null; Start-Sleep -Milliseconds 150
  [P4b]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 80
  [P4b]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 500
}
function Shot([string]$path){
  $p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
  $h=$p.MainWindowHandle
  $r=New-Object P4b+RECT; [P4b]::GetWindowRect($h,[ref]$r)|Out-Null
  $w=$r.R-$r.L; $ht=$r.B-$r.T
  $bmp=New-Object System.Drawing.Bitmap $w,$ht
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L,$r.T,0,0,(New-Object System.Drawing.Size $w,$ht))
  $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "shot $path"
}
$audit='E:\标准色查找器\new-chat\标准色助手\V4.1\audit'
$p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
# 逐个顶层窗口找标题含「确认识别结果」的窗口
$sig=@'
using System;using System.Text;using System.Collections.Generic;using System.Runtime.InteropServices;
public class W{
 public delegate bool EnumProc(IntPtr h,IntPtr l);
 [DllImport("user32.dll")]public static extern bool EnumWindows(EnumProc cb,IntPtr l);
 [DllImport("user32.dll")]public static extern int GetWindowTextW(IntPtr h,StringBuilder s,int n);
 [DllImport("user32.dll")]public static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
 [DllImport("user32.dll")]public static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
 public struct RECT{public int L,T,R,B;}
 public static List<IntPtr> Find(uint pid,string kw){
   var res=new List<IntPtr>();
   EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p); if(p==pid&&IsWindowVisible(h)){ var sb=new StringBuilder(256); GetWindowTextW(h,sb,256); if(sb.ToString().Contains(kw)) res.Add(h);} return true;},IntPtr.Zero);
   return res;
 }
}
'@
Add-Type $sig -ErrorAction SilentlyContinue
$dlg=[W]::Find([uint32]$p.Id,'确认识别结果')
"dialog count: $($dlg.Count)"
if($dlg.Count -gt 0){
  $h=$dlg[0]
  $r=New-Object W+RECT; [W]::GetWindowRect($h,[ref]$r)|Out-Null
  "dialog rect: $($r.L),$($r.T),$($r.R),$($r.B)"
  [W]::SetForegroundWindow($h)|Out-Null; Start-Sleep -Milliseconds 500
  # 按钮相对弹窗右下：确认并查找
  $bx=[int](($r.L+$r.R)/2 + 300); $by=[int]($r.B - 24)
  "click $bx,$by"
  [W]::SetCursorPos($bx,$by)|Out-Null; Start-Sleep -Milliseconds 200
  [W]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 90
  [W]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Seconds 1
}
Start-Sleep -Seconds 20
Shot (Join-Path $audit 'p4_exe_query2.png')
"done"