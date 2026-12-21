# 对已在运行的 V3828Recovery 实机执行一次查询（5 条白条色单），全屏截图
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Text;using System.Collections.Generic;using System.Runtime.InteropServices;
public class P9{
 public delegate bool EnumProc(IntPtr h,IntPtr l);
 [DllImport("user32.dll")]public static extern bool EnumWindows(EnumProc cb,IntPtr l);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)]public static extern int GetWindowTextW(IntPtr h,StringBuilder s,int n);
 [DllImport("user32.dll")]public static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
 [DllImport("user32.dll")]public static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);
 [DllImport("user32.dll")]public static extern bool PostMessageW(IntPtr h,uint m,IntPtr w,IntPtr l);
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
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
function Click([int]$x,[int]$y){
  [P9]::SetCursorPos($x,$y)|Out-Null; Start-Sleep -Milliseconds 160
  [P9]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 90
  [P9]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 450
}
function Shot([string]$path){
  $b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen(0,0,0,0,(New-Object System.Drawing.Size $b.Width,$b.Height))
  $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "shot $path"
}
$NAME='WF标准色查询助手_V3828Recovery'
$audit='E:\标准色查找器\new-chat\标准色助手\V4.1\audit'
$p=Get-Process -Name $NAME
[P9]::SetForegroundWindow($p.MainWindowHandle)|Out-Null
Start-Sleep -Milliseconds 800
Click 190 250
Set-Clipboard -Value "海军蓝白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-55#""]`r`n黑白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-2#""]`r`n杏白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-TC22905-A""]`r`n咖白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-TR037043-D""]`r`n灰蓝白条-[""大身:佳润泰纺织-Z30097彩棉小卫衣面料-Z30097-43""]"
Start-Sleep -Milliseconds 400
try { [System.Windows.Forms.SendKeys]::SendWait("^v") } catch { "sendkeys warn: $($_.Exception.Message)" }
Start-Sleep -Seconds 2
Shot (Join-Path $audit 'v3828r_paste.png')
Click 191 847
Start-Sleep -Seconds 5
$d=[P9]::Win([uint32]$p.Id,'确认识别结果')
"确认识别结果窗口: $($d.Count)"
if($d.Count -gt 0){ [P9]::SetForegroundWindow($d[0])|Out-Null; Start-Sleep -Milliseconds 500; [P9]::Enter($d[0]) }
Start-Sleep -Seconds 25
Shot (Join-Path $audit 'v3828r_result.png')
"done"