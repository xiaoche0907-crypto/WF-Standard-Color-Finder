Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;using System.Text;using System.Collections.Generic;using System.Runtime.InteropServices;
public class D{
 public delegate bool EnumProc(IntPtr h,IntPtr l);
 [DllImport("user32.dll")]public static extern bool EnumWindows(EnumProc cb,IntPtr l);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)]public static extern int GetWindowTextW(IntPtr h,StringBuilder s,int n);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)]public static extern int GetClassNameW(IntPtr h,StringBuilder s,int n);
 [DllImport("user32.dll")]public static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
 [DllImport("user32.dll")]public static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")]public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")]public static extern IntPtr WindowFromPoint(POINT p);
 [DllImport("user32.dll")]public static extern bool GetCursorPos(out POINT p);
 public struct RECT{public int L,T,R,B;}
 public struct POINT{public int X,Y;}
 public static string Info(IntPtr h){
   var t=new StringBuilder(256); GetWindowTextW(h,t,256);
   var c=new StringBuilder(256); GetClassNameW(h,c,256);
   RECT r; GetWindowRect(h,out r);
   uint p; GetWindowThreadProcessId(h,out p);
   return string.Format("{0}|{1}|pid={2}|rect={3},{4},{5},{6}", t, c, p, r.L,r.T,r.R,r.B);
 }
 public static List<string> List(uint pid){
   var res=new List<string>();
   EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p); if(p==pid&&IsWindowVisible(h)) res.Add(Info(h)); return true;},IntPtr.Zero);
   return res;
 }
}
"@
$p=Get-Process -Name 'WF标准色查询助手_V4.1Preview4'
"main hwnd: $($p.MainWindowHandle)  title: $($p.MainWindowTitle)"
"--- windows of pid ---"
[D]::List([uint32]$p.Id) | ForEach-Object { $_ }
"--- foreground ---"
[D]::Info([D]::GetForegroundWindow())
$pt=New-Object D+POINT; [D]::GetCursorPos([ref]$pt)|Out-Null
"cursor: $($pt.X),$($pt.Y)"
$pt2=New-Object D+POINT; $pt2.X=1371; $pt2.Y=661
"window at (1371,661): " + [D]::Info([D]::WindowFromPoint($pt2))
$pt3=New-Object D+POINT; $pt3.X=1379; $pt3.Y=669
"window at (1379,669): " + [D]::Info([D]::WindowFromPoint($pt3))