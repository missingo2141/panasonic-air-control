#ifndef AppVersion
#define AppVersion "4.0.0"
#endif
[Setup]
AppId={{286E35DD-E583-42CB-B1A6-D33781C06554}
AppName=Panasonic Air Control
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Panasonic Air Control
DefaultGroupName=Panasonic Air Control
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=Panasonic-Air-Control-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\Panasonic-Air-Control.exe
CloseApplications=yes
RestartApplications=no
[Files]
Source: "dist\Panasonic-Air-Control.exe"; DestDir: "{app}"; Flags: ignoreversion
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: checkedonce
[Icons]
Name: "{group}\Panasonic Air Control"; Filename: "{app}\Panasonic-Air-Control.exe"
Name: "{autodesktop}\Panasonic Air Control"; Filename: "{app}\Panasonic-Air-Control.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\Panasonic-Air-Control.exe"; Description: "Open Air Control"; Flags: nowait postinstall skipifsilent
