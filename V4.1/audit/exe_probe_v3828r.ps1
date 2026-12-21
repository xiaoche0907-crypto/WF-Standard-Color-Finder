# V3.8.28 Recovery EXE 冒烟：启动 → 粘贴 5 条白条色单 → 查询 → 截图
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Text;using System.Collections.Generic;using System.Runtime.InteropServices;
public class P7{
 public delegate bool EnumProc(IntPtr h,IntPtr l);
 [DllImport("user32.dll")]public static extern bool EnumWindows(EnumProc cb,IntPtr l);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)]public static extern int GetWindowTextW(IntPtr h,StringBuilder s,int n);
 [DllImport("user32.dll")]public static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
 [DllImport("user32.dll")]public static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);
 [DllImport("user32.dll")]public static extern bool PostMessageW(IntPtr h,uint m,IntPtr w,IntPtr l);
 [DllImport("user32.dll")]public static extern bool ShowWindow(IntPtr h,int c);
 public struct RECT{public int L,T,R,B;}
 public static List<IntPtr> Win(uint pid,string kw){
   var res=new List<IntPtr>();
   EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p); if(p==pid&&IsWindowVisible(h)){var sb=new StringBuilder(256);GetWindowTextW(h,sb,256); if(sb.ToString().Contains(kw)) res.Add(h);} return true;},IntPtr.Zero);
   return res;
 }
 public static void Enter(IntPtr h){
   PostMessageW(h,0x0100,(IntPtr)0x0D,(IntPtr)0x001C0001);
   PostMessageW(h,0x0101,(IntPtr)0x0D,(IntPtr)unchecked((int)0xC01C0001));
 }
}
"@
$NAME='WF标准色查询助手_V3828Recovery'
function Click([int]$x,[int]$y){
  [P7]::SetCursorPos($x,$y)|Out-Null; Start-Sleep -Milliseconds 150
  [P7]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 80
  [P7]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 450
}
function Shot([string]$path){
  $p=Get-Process -Name $NAME
  $h=$p.MainWindowHandle
  $r=New-Object P7+RECT; [P7]::GetWindowRect($h,[ref]$r)|Out-Null
  $w=$r.R-$r.L; $ht=$r.B-$r.T
  $bmp=New-Object System.Drawing.Bitmap $w,$ht
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L,$r.T,0,0,(New-Object System.Drawing.Size $w,$ht))
  $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "shot $path rect=($($r.L),$($r.T),$($w)x$($ht))"
}
$exe='E:\标准色查找器\new-chat\标准色助手\dist\WF标准色查询助手_V3828Recovery\WF标准色查询助手_V3828Recovery.exe'
$audit='E:\标准色查找器\new-chat\标准色助手\V4.1\audit'
Get-Process -Name $NAME -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
Start-Process -FilePath $exe | Out-Null
Start-Sleep -Seconds 22
$p=Get-Process -Name $NAME
[P7]::ShowWindow($p.MainWindowHandle,3)|Out-Null; Start-Sleep -Milliseconds 900
[P7]::SetForegroundWindow($p.MainWindowHandle)|Out-Null; Start-Sleep -Milliseconds 700
Shot (Join-Path $audit 'v3828r_exe_empty.png')

Click 180 300
Set-Clipboard -Value "海军蓝白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-55#""]`r`n黑白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-2#""]`r`n杏白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-TC22905-A""]`r`n咖白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-TR037043-D""]`r`n灰蓝白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-Z30097-43""]"
Start-Sleep -Milliseconds 500
[System.Windows.Forms.SendKeys]::SendWait("^v"); Start-Sleep -Seconds 1
[System.Windows.Forms.SendKeys]::SendWait("^{ENTER}"); Start-Sleep -Seconds 4
$dlg=[P7]::Win([uint32]$p.Id,'确认识别结果')
"dialog: $($dlg.Count)"
if($dlg.Count -gt 0){ [P7]::SetForegroundWindow($dlg[0])|Out-Null; Start-Sleep -Milliseconds 400; [P7]::Enter($dlg[0]) }
Start-Sleep -Seconds 28
Shot (Join-Path $audit 'v3828r_exe_result.png')
"done"