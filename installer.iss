#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8F3C2B71-5D4A-4E9B-A6C1-2D7E90B4F1A3}
AppName=NutriChek
AppVersion={#AppVersion}
AppPublisher=NutriChek
DefaultDirName={autopf}\NutriChek
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=NutriChek-Setup
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\NutriChek.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\NutriChek.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\NutriChek"; Filename: "{app}\NutriChek.exe"
Name: "{autodesktop}\NutriChek"; Filename: "{app}\NutriChek.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NutriChek.exe"; Description: "{cm:LaunchProgram,NutriChek}"; Flags: nowait postinstall skipifsilent
