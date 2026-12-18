; WF 标准色查询助手 V4.1 Preview 2 修复版安装脚本
; 独立 AppId / 独立安装目录，不覆盖现有 V3.8.28。

#define MyAppName "WF标准色查询助手 V4.1 Preview 2"
#define MyAppVersion "4.1.0-preview2-fix"
#define MyAppExeName "WF标准色查询助手_V4.1Preview2_fix.exe"
#define ProjectRoot "E:\标准色查找器\new-chat\标准色助手"
#define BuildDir "E:\标准色查找器\new-chat\标准色助手\V4.1\dist\WF标准色查询助手_V4.1Preview2_fix"
#define PackageDir "E:\标准色查找器\交付\V4.1_Preview2_修复版"

[Setup]
AppId={{C1919348-9943-4798-B773-9588D46CD01C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=WF沃芙
DefaultDirName={localappdata}\Programs\标准色查询助手_V4.1Preview
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
OutputDir={#PackageDir}
OutputBaseFilename=WF标准色查询助手_V4.1Preview2_fix_安装包
SetupIconFile={#ProjectRoot}\源码\WF沃芙.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UsePreviousAppDir=no
UsePreviousLanguage=no
AllowNoIcons=yes
InfoBeforeFile={#PackageDir}\安装前说明.txt
SetupLogging=yes
ChangesEnvironment=no
VersionInfoCompany=WF沃芙
VersionInfoDescription=WF标准色查询助手 V4.1 Preview 2 修复版 安装程序
VersionInfoProductName=WF标准色查询助手 V4.1 Preview 2
VersionInfoProductVersion=4.1.0.0

[Languages]
Name: "chinesesimplified"; MessagesFile: "{#ProjectRoot}\安装包\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标："; Flags: checkedonce

[InstallDelete]
; 只清理本测试版自己的旧文件，不触碰 V3.8.28。
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\WF标准色查询助手_V4.1Preview.exe"
Type: files; Name: "{app}\WF标准色查询助手_V4.1Preview2.exe"

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#PackageDir}\安装前说明.txt"; DestDir: "{app}"; DestName: "安装前说明.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\安装说明"; Filename: "{app}\安装前说明.txt"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName} 修复版"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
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
    if missing <> '' then
      MsgBox('安装包已复制主程序，但以下组件没有落地：' + #13#10#13#10 +
             missing + #13#10 +
             '请重新运行安装包；如果杀毒软件拦截了解压，请先把安装目录加入信任后重试。',
             mbError, MB_OK);
  end;
end;
