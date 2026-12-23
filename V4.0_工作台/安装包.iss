; 在当前用户下安装，V4.0 系列沿用此 AppId 和安装路径。
#ifndef AppVersion
  #error 请使用 release.py 构建，或通过 /DAppVersion=版本号 指定版本
#endif
#define AppName "WF沃芙 标准色查询助手"
#define ProgramFolder "WF标准色查询助手_V" + AppVersion
#define InstalledExe "WF标准色查询助手.exe"

[Setup]
AppId={{F92CFA8A-4AD1-4698-B890-4B320DEB7D92}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} V{#AppVersion}
AppPublisher=WF沃芙
DefaultDirName={localappdata}\Programs\沃芙标准色助手V4.0
DefaultGroupName={#AppName} V4.0
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\安装包\输出
OutputBaseFilename=WF沃芙_标准色查询助手_V{#AppVersion}_安装包
SetupIconFile=源码\WF沃芙.ico
UninstallDisplayIcon={app}\{#InstalledExe}
UninstallDisplayName={#AppName} V{#AppVersion}
VersionInfoVersion={#AppVersion}.0
VersionInfoCompany=WF沃芙
VersionInfoProductName={#AppName}
VersionInfoDescription=沃芙标准色查询助手安装程序
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "chinesesimplified"; MessagesFile: "..\安装包\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; Flags: unchecked

[Files]
Source: "dist\{#ProgramFolder}\{#ProgramFolder}.exe"; DestDir: "{app}"; DestName: "{#InstalledExe}"; Flags: ignoreversion
Source: "dist\{#ProgramFolder}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName} V4.0"; Filename: "{app}\{#InstalledExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName} V4.0"; Filename: "{app}\{#InstalledExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#InstalledExe}"; WorkingDir: "{app}"; Description: "启动沃芙标准色查询助手"; Flags: nowait postinstall skipifsilent
