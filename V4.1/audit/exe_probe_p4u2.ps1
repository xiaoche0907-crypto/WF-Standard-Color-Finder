# Preview 4 UIUX 最终 EXE 复测：空态 → 查色 → 设置 → 多尺寸 → 窄窗详情抽屉
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Text;using System.Collections.Generic;using System.Runtime.InteropServices;
public class P5{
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
 [DllImport("user32.dll")]public static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int t,uint flags);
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
 public static void Esc(IntPtr h){
   PostMessageW(h,0x0100,(IntPtr)0x1B,(IntPtr)0x00010001);
   PostMessageW(h,0x0101,(IntPtr)0x1B,(IntPtr)unchecked((int)0xC0010001));
 }
}
"@
function Click([int]$x,[int]$y){
  [P5]::SetCursorPos($x,$y)|Out-Null; Start-Sleep -Milliseconds 150
  [P5]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 80
  [P5]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 450
}
function Shot([string]$path){
  $p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
  $h=$p.MainWindowHandle
  $r=New-Object P5+RECT; [P5]::GetWindowRect($h,[ref]$r)|Out-Null
  $w=$r.R-$r.L; $ht=$r.B-$r.T
  $bmp=New-Object System.Drawing.Bitmap $w,$ht
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L,$r.T,0,0,(New-Object System.Drawing.Size $w,$ht))
  $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "shot $path rect=($($r.L),$($r.T),$($r.W-$r.L)x$($r.B-$r.T))"
}
$exe='E:\标准色查找器\new-chat\标准色助手\V4.1\dist\WF标准色查询助手_V4.1Preview4\WF标准色查询助手_V4.1Preview4.exe'
$audit='E:\标准色查找器\new-chat\标准色助手\V4.1\audit'
Get-Process -Name 'WF标准色查询助手_V4.1Preview4' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
Start-Process -FilePath $exe | Out-Null
Start-Sleep -Seconds 18
$p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
[P5]::ShowWindow($p.MainWindowHandle,3)|Out-Null; Start-Sleep -Milliseconds 900
[P5]::SetForegroundWindow($p.MainWindowHandle)|Out-Null; Start-Sleep -Milliseconds 700
Shot (Join-Path $audit 'p4u_exe_empty.png')

Click 180 300
Set-Clipboard -Value "深咖啡色-[""大身:盛氏布行-SD2548-10支精棉高品质卫衣-120-A(WF023)/(深咖啡色)""]`r`n雾霾蓝-[""大身:众合优品纺织-ZH1047-NZ0888/(雾霾蓝)""]`r`n黑色-[""大身:中正纺织-99308-4/(黑色)""]`r`n卡其色-[""大身:宏兴布行-HX6002-3/(卡其色)""]`r`n黑色-[""大身:左右时尚-18287-1/(黑色)""]"
Start-Sleep -Milliseconds 500
[System.Windows.Forms.SendKeys]::SendWait("^v"); Start-Sleep -Seconds 1
[System.Windows.Forms.SendKeys]::SendWait("^{ENTER}"); Start-Sleep -Seconds 4
$dlg=[P5]::Win([uint32]$p.Id,'确认识别结果')
"dialog: $($dlg.Count)"
if($dlg.Count -gt 0){ [P5]::SetForegroundWindow($dlg[0])|Out-Null; Start-Sleep -Milliseconds 400; [P5]::Enter($dlg[0]) }
Start-Sleep -Seconds 24
Shot (Join-Path $audit 'p4u_exe_result.png')

Click 320 905
Start-Sleep -Seconds 2
Shot (Join-Path $audit 'p4u_exe_settings.png')
[P5]::SetForegroundWindow($p.MainWindowHandle)|Out-Null
[P5]::Esc($p.MainWindowHandle)|Out-Null
Start-Sleep -Seconds 1

[P5]::ShowWindow($p.MainWindowHandle,9)|Out-Null; Start-Sleep -Milliseconds 700
foreach($sz in @(@(1280,720),@(1366,768),@(1024,700),@(1600,900),@(1280,720))){
  $w=$sz[0]; $t=$sz[1]
  [P5]::SetWindowPos($p.MainWindowHandle,[IntPtr]::Zero,40,40,$w,$t,0x0004)|Out-Null
  Start-Sleep -Milliseconds 900
  Shot (Join-Path $audit ("p4u_exe_${w}x${t}.png"))
  if($w -eq 1024){
    Click (40+963) (40+110)
    Start-Sleep -Seconds 2
    Shot (Join-Path $audit 'p4u_exe_drawer1024.png')
    [P5]::SetForegroundWindow($p.MainWindowHandle)|Out-Null
    [P5]::Esc($p.MainWindowHandle)|Out-Null
    Start-Sleep -Milliseconds 800
  }
}
"done"