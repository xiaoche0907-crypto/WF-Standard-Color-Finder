; 沃芙标准色查询助手 V3.9 安装包
#define AppName "WF沃芙 标准色查询助手"
#define AppVersion "3.9.5"
#define ProgramFolder "WF标准色查询助手_V" + AppVersion
#define AppExe ProgramFolder + ".exe"

[Setup]
AppId={{ED9CB70E-CC3E-4820-B469-EDC499A655A1}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} V{#AppVersion}
AppPublisher=WF沃芙
DefaultDirName={localappdata}\Programs\沃芙标准色助手V3.9
DefaultGroupName={#AppName} V3.9
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\安装包\输出
OutputBaseFilename=WF沃芙_标准色查询助手_V{#AppVersion}_安装包
SetupIconFile=源码\WF沃芙.ico
UninstallDisplayIcon={app}\{#AppExe}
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
Source: "dist\{#ProgramFolder}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName} V3.9"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName} V3.9"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Description: "启动沃芙标准色查询助手"; Flags: nowait postinstall skipifsilent
