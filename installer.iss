; ============================================
; PPT数字人汇报系统 - Inno Setup 安装脚本
; 编译命令: iscc installer.iss
; ============================================

[Setup]
AppName=PPT数字人汇报系统
AppVersion=1.0.0
AppPublisher=Digital Human Team
AppPublisherURL=https://github.com/ppt-digital-human
AppSupportURL=https://github.com/ppt-digital-human/issues
AppUpdatesURL=https://github.com/ppt-digital-human/releases
DefaultDirName={autopf}\PPTDigitalHuman
DefaultGroupName=PPT数字人汇报系统
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=PPT数字人汇报系统_Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowedInPackage=x64compatible
WizardStyle=modern
UninstallDisplayIcon={app}\PPT数字人汇报系统.exe
; Use lowest privileges - no need for admin for a user-space app
PrivilegesRequired=lowest
; Enable privs override for per-user install
PrivilegesRequiredOverridesAllowed=dialog

; ============================================
; Languages
; ============================================
[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

; ============================================
; Tasks
; ============================================
[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加选项:"; Flags: checkedonce
Name: "quicklaunchicon"; Description: "创建快速启动栏图标"; GroupDescription: "附加选项:"; Flags: unchecked

; ============================================
; Files
; ============================================
[Files]
Source: "dist\PPT数字人汇报系统\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; ============================================
; Icons
; ============================================
[Icons]
Name: "{group}\PPT数字人汇报系统"; Filename: "{app}\PPT数字人汇报系统.exe"
Name: "{group}\卸载PPT数字人汇报系统"; Filename: "{uninstallexe}"
Name: "{commondesktop}\PPT数字人汇报系统"; Filename: "{app}\PPT数字人汇报系统.exe"; Tasks: desktopicon
Name: "{userappdata}\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\PPT数字人汇报系统"; Filename: "{app}\PPT数字人汇报系统.exe"; Tasks: quicklaunchicon

; ============================================
; Run
; ============================================
[Run]
Filename: "{app}\PPT数字人汇报系统.exe"; Description: "立即启动PPT数字人汇报系统"; Flags: nowait postinstall skipifsilent

; ============================================
; Uninstall - Only remove app files, preserve user data
; ============================================
; Note: Do NOT use filesandordirs on {app} as it would delete
; user config/data stored in the app's data/ subdirectory.
; Instead, we let Inno Setup auto-remove installed files.

; ============================================
; Code
; ============================================
[Code]
function InitializeSetup(): Boolean;
begin
  Result := True;
end;
