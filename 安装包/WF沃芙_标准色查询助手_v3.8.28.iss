; WF沃芙 标准色查询助手 v3.8.28 安装脚本（Inno Setup 6）
; 安装版使用 onedir：QtWebEngine 全部文件落到安装目录，不依赖 onefile 解压。

#define MyAppName "WF沃芙 标准色查询助手"
#define MyAppVersion "3.8.28"
#define MyAppExeName "WF沃芙_标准色查询助手_v3.8.28.exe"
#define ProjectRoot "C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手"
#define PackageDir "C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\安装包"

[Setup]
AppId={{851898B3-5F72-427A-9EE9-7EAC274D9A4C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher=WF沃芙
DefaultDirName={localappdata}\Programs\标准色查询助手V2
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
OutputDir={#PackageDir}\输出
OutputBaseFilename=WF沃芙_标准色查询助手_安装包_v3.8.28
SetupIconFile={#ProjectRoot}\源码\WF沃芙.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UsePreviousAppDir=no
UsePreviousLanguage=no
AllowNoIcons=yes
InfoBeforeFile={#PackageDir}\安装前说明_v3.8.28_wf.txt
SetupLogging=yes
ChangesEnvironment=no
VersionInfoCompany=WF沃芙
VersionInfoDescription=WF沃芙 标准色查询助手 安装程序
VersionInfoProductName=WF沃芙 标准色查询助手
VersionInfoProductVersion=3.8.28.0

[Languages]
Name: "chinesesimplified"; MessagesFile: "{#PackageDir}\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标："; Flags: checkedonce

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.27.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.26.exe"
Type: files; Name: "{app}\使用说明_V3.8.27.pdf"
Type: files; Name: "{app}\使用说明_V3.8.25.pdf"
Type: files; Name: "{app}\使用说明_V3.8.26.pdf"
Type: filesandordirs; Name: "{app}\使用视频"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.25.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.24.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.23.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.22.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.21.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.20.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.19.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.18.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.17.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.16.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.15.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.14.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.13.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.10.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.9.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.8.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.7.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.6.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.5.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.4.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.3.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.2.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.8.1.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.7.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.6.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.5.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.4.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.2.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.1.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v3.exe"
Type: files; Name: "{app}\WF沃芙_标准色查询助手_v2.exe"
Type: files; Name: "{app}\标准色查询助手.exe"
Type: files; Name: "{app}\标准色查询助手_v2.exe"
Type: filesandordirs; Name: "{userprograms}\标准色查询助手 V2"
Type: files; Name: "{autodesktop}\标准色查询助手 V2.lnk"

[Files]
; 安装版直接部署 onedir 目录：Python、QtWebEngineProcess、资源包、VC 运行库都在里面，
; 不要求目标电脑另外安装 Python / PySide6，也不依赖 onefile 临时解压。
Source: "{#ProjectRoot}\dist\WF沃芙_标准色查询助手_v3.8.28\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; 补一份 d3dcompiler_47.dll；QtWebEngine 在部分精简 Windows 上缺少它。
Source: "C:\Windows\System32\d3dcompiler_47.dll"; DestDir: "{app}\_internal"; Flags: ignoreversion
Source: "{#ProjectRoot}\使用说明.txt"; DestDir: "{app}"; DestName: "使用说明.txt"; Flags: ignoreversion
Source: "{#ProjectRoot}\DESIGN.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\README_目录说明.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\打包说明_v3.8.28.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\牛仔下单色字段核验.csv"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PackageDir}\安装前说明_v3.8.28_wf.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\使用说明_V3.8.28.pdf"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\使用视频\使用视频_30秒.mp4"; DestDir: "{app}\使用视频"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\使用说明"; Filename: "{app}\使用说明.txt"
Name: "{group}\图文使用说明"; Filename: "{app}\使用说明_V3.8.28.pdf"
Name: "{group}\安装说明"; Filename: "{app}\安装前说明_v3.8.28_wf.txt"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
{ 安装完成后自检：QtWebEngine 组件必须完整落到安装目录。
  其他电脑不需要另装 Python / PySide6；这些文件都由安装包带过去。 }
procedure CurStepChanged(CurStep: TSetupStep);
var
  missing: String;
begin
  if CurStep = ssPostInstall then
  begin
    missing := '';
    if not FileExists(ExpandConstant('{app}\_internal\PySide6\QtWebEngineProcess.exe')) then
      missing := missing + 'QtWebEngineProcess.exe' + #13#10;
    if not FileExists(ExpandConstant('{app}\_internal\PySide6\resources\qtwebengine_resources.pak')) then
      missing := missing + 'qtwebengine_resources.pak' + #13#10;
    if not FileExists(ExpandConstant('{app}\_internal\PySide6\resources\icudtl.dat')) then
      missing := missing + 'icudtl.dat' + #13#10;
    if not FileExists(ExpandConstant('{app}\_internal\d3dcompiler_47.dll')) then
      missing := missing + 'd3dcompiler_47.dll' + #13#10;
    if not FileExists(ExpandConstant('{app}\_internal\PySide6\Qt6Multimedia.dll')) then
      missing := missing + 'Qt6Multimedia.dll' + #13#10;
    if not FileExists(ExpandConstant('{app}\_internal\contact_xiaoche.png')) then
      missing := missing + 'contact_xiaoche.png' + #13#10;
    if not FileExists(ExpandConstant('{app}\使用视频\使用视频_30秒.mp4')) then
      missing := missing + '使用视频_30秒.mp4' + #13#10;
    if not FileExists(ExpandConstant('{app}\使用说明_V3.8.28.pdf')) then
      missing := missing + '使用说明_V3.8.28.pdf' + #13#10;
    if missing <> '' then
      MsgBox('安装包已复制主程序，但以下 QtWebEngine 组件没有落地：' + #13#10#13#10 +
             missing + #13#10 +
             '请重新运行安装包；如果杀毒软件拦截了解压，请先把安装目录加入信任后重试。',
             mbError, MB_OK);
  end;
end;









