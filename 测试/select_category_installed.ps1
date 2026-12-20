$ErrorActionPreference = 'Stop'
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class UiAct {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint dx, uint dy, uint data, UIntPtr extra);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int cmd);
}
'@
Add-Type -AssemblyName System.Windows.Forms
$p = Get-Process -Name 'WF沃芙_标准色查询助手_v3.8.25' | Select-Object -First 1
[UiAct]::ShowWindow($p.MainWindowHandle, 9) | Out-Null
[UiAct]::SetForegroundWindow($p.MainWindowHandle) | Out-Null
Start-Sleep -Milliseconds 300
# 坐标按 2560x1440 实屏；点击查询范围下拉框中心
[UiAct]::SetCursorPos(300, 647) | Out-Null
[UiAct]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
[UiAct]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
Start-Sleep -Milliseconds 500
[System.Windows.Forms.SendKeys]::SendWait('{DOWN 11}{ENTER}')
Start-Sleep -Milliseconds 1200
$b=New-Object System.Drawing.Bitmap([System.Windows.Forms.Screen]::PrimaryScreen.Bounds.Width,[System.Windows.Forms.Screen]::PrimaryScreen.Bounds.Height)
$g=[System.Drawing.Graphics]::FromImage($b)
$g.CopyFromScreen(0,0,0,0,$b.Size)
$out='C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\测试\v3825_installed_category.png'
$b.Save($out,[System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $b.Dispose()
Write-Output $out
