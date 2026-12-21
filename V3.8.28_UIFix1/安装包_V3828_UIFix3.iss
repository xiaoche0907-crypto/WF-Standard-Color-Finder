; WF沃芙 标准色查询助手 V3.8.28 UI Fix 3 —— 安装包脚本（Inno Setup 6）
; 安装到当前用户目录，无需管理员权限；开始菜单 + 桌面快捷方式；自带卸载程序。
#define MyAppName "WF沃芙 标准色查询助手"
#define MyAppVersion "3.8.28"
#define MyAppVerName "WF沃芙 标准色查询助手 V3.8.28 UI Fix 3"
#define MyAppExeName "WF标准色查询助手_V3828_UIFix3.exe"
#define BuildDir "E:\标准色查找器\new-chat\标准色助手\V3.8.28_UIFix1\交付\WF标准色查询助手_V3.8.28_UIFix3_便携版"
#define OutDir "E:\标准色查找器\new-chat\标准色助手\V3.8.28_UIFix1\交付"

[Setup]
AppId={{9F2C51B4-3E7A-4C1D-9A55-7B21E0C4D812}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppVerName}
AppPublisher=WF沃芙
DefaultDirName={localappdata}\Programs\标准色查询助手V2
DefaultGroupName=WF沃芙 标准色查询助手
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename=WF沃芙_标准色查询助手_V3.8.28_UIFix3_安装包
SetupIconFile=E:\标准色查找器\new-chat\标准色助手\V3.8.28_UIFix1\源码\WF沃芙.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppVerName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
AllowNoIcons=no
ShowLanguageDialog=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupAppTitle=安装 - {#MyAppVerName}
SetupWindowTitle=安装 - {#MyAppVerName}
WelcomeLabel1=欢迎安装 [name]
WelcomeLabel2=即将在你的电脑上安装 [name/ver]。%n%n安装到当前用户目录，不需要管理员权限；你的色库索引、保存路径等本地设置会保留。
SelectDirLabel3=安装程序将把 [name] 安装到下面的文件夹。
SelectDirBrowseLabel=点「下一步」继续；要更换位置，点「浏览」。
SelectProgramGroupLabel=选择开始菜单文件夹
ReadyLabel1=安装程序已准备好，点「安装」开始。
ReadyLabel2a=点「安装」开始安装，或点「上一步」修改设置。
InstallingLabel=正在安装 [name]，请稍候…
FinishedHeadingLabel=[name] 安装完成
FinishedLabelNoIcons=[name] 已安装到你的电脑。
FinishedLabel=[name] 已安装到你的电脑，可通过桌面或开始菜单的快捷方式启动。
ClickFinish=点「完成」退出安装程序。
ButtonNext=下一步(&N) >
ButtonBack=< 上一步(&B)
ButtonInstall=安装(&I)
ButtonCancel=取消(&C)
ButtonFinish=完成(&F)
ButtonBrowse=浏览(&R)...
ButtonYes=是(&Y)
ButtonNo=否(&N)
ButtonOK=确定
ExitSetupTitle=退出安装
ExitSetupMessage=安装尚未完成，确定要退出吗？
ConfirmUninstall=确定要卸载 %1 及其组件吗？
UninstalledAll=%1 已成功卸载。
StatusUninstalling=正在卸载 %1...

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: checkedonce

[InstallDelete]
; 升级时清掉旧版本的主程序，避免安装目录里同时存在多个版本、点错 exe
Type: files; Name: "{app}\WF标准色查询助手_V3828_UIFix1.exe"
Type: files; Name: "{app}\WF标准色查询助手_V3828_UIFix2.exe"

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"



