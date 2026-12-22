; Inno Setup script for BlackBone Agents. Built by build-installer.bat (needs dist\BlackBoneAgents from build-exe.bat).
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{B1ACB0DE-A6E7-4C1A-9E55-51AC00B0E001}
AppName=BlackBone Agents
AppVersion={#AppVersion}
AppPublisher=BlackBone
DefaultDirName={autopf}\BlackBone Agents
DefaultGroupName=BlackBone Agents
DisableProgramGroupPage=yes
OutputDir=installer
OutputBaseFilename=BlackBoneAgents-Setup-{#AppVersion}
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\BlackBoneAgents.exe
WizardImageFile=assets\wizard.bmp
WizardSmallImageFile=assets\wizard-small.bmp
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\BlackBoneAgents\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\BlackBone Agents"; Filename: "{app}\BlackBoneAgents.exe"
Name: "{autodesktop}\BlackBone Agents"; Filename: "{app}\BlackBoneAgents.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\BlackBoneAgents.exe"; Description: "{cm:LaunchProgram,BlackBone Agents}"; Flags: nowait postinstall skipifsilent
; Settings, projects, chats and API keys live in your user folder (.blackbone-agents) and are kept on uninstall / update.
