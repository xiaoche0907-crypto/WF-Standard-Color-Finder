# Preview 4 EXE 实机探针：启动 -> 确认默认普通用户模式 -> 查一轮 -> 截主窗/设置
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Runtime.InteropServices;
public class P4{
 [DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);
 [DllImport("user32.dll")]public static extern bool ShowWindow(IntPtr h,int c);
 public struct RECT{public int L,T,R,B;}
}
"@
function Click([int]$x,[int]$y){
  [P4]::SetCursorPos($x,$y)|Out-Null; Start-Sleep -Milliseconds 120
  [P4]::mouse_event(0x0002,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 60
  [P4]::mouse_event(0x0004,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 400
}
function Shot([string]$path){
  $p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
  $h=$p.MainWindowHandle
  $r=New-Object P4+RECT; [P4]::GetWindowRect($h,[ref]$r)|Out-Null
  $w=$r.R-$r.L; $ht=$r.B-$r.T
  $bmp=New-Object System.Drawing.Bitmap $w,$ht
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L,$r.T,0,0,(New-Object System.Drawing.Size $w,$ht))
  $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  "shot $path"
}

$exe='E:\标准色查找器\new-chat\标准色助手\V4.1\dist\WF标准色查询助手_V4.1Preview4\WF标准色查询助手_V4.1Preview4.exe'
$audit='E:\标准色查找器\new-chat\标准色助手\V4.1\audit'
Get-Process -Name 'WF标准色查询助手_V4.1Preview4' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
Start-Process -FilePath $exe | Out-Null
Start-Sleep -Seconds 16

$p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
[P4]::ShowWindow($p.MainWindowHandle,3)|Out-Null; Start-Sleep -Milliseconds 800
[P4]::SetForegroundWindow($p.MainWindowHandle)|Out-Null; Start-Sleep -Milliseconds 600
Shot (Join-Path $audit 'p4_exe_launch.png')

Click 180 300
Set-Clipboard -Value "深咖啡色-[""大身:盛氏布行-SD2548-10支精棉高品质卫衣-120-A(WF023)/(深咖啡色)""]`r`n雾霾蓝-[""大身:众合优品纺织-ZH1047-NZ0888/(雾霾蓝)""]`r`n黑色-[""大身:中正纺织-99308-4/(黑色)""]"
Start-Sleep -Milliseconds 500
[System.Windows.Forms.SendKeys]::SendWait("^v"); Start-Sleep -Seconds 1
[System.Windows.Forms.SendKeys]::SendWait("^{ENTER}"); Start-Sleep -Seconds 3
Click 1379 669
Start-Sleep -Seconds 18
Shot (Join-Path $audit 'p4_exe_query.png')

# 查询设置（普通用户模式：应只有「色库更新于…」和开发者模式开关）
Click 320 905
Start-Sleep -Seconds 2
Shot (Join-Path $audit 'p4_exe_settings.png')
"done"