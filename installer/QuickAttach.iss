; Instalador Windows do QuickAttach (Inno Setup 6).
; Gerado pelo workflow .github/workflows/build-windows.yml a partir de dist\QuickAttach\.

#ifndef AppVersion
  #define AppVersion "1.2.0"
#endif

[Setup]
AppId={{6B0F3C1E-7A54-4C59-9E0B-51A2C3D4E5F6}
AppName=QuickAttach
AppVersion={#AppVersion}
AppPublisher=Pedro Cunha
DefaultDirName={localappdata}\Programs\QuickAttach
DefaultGroupName=QuickAttach
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=QuickAttach-Setup
SetupIconFile=..\quickattach.ico
UninstallDisplayIcon={app}\QuickAttach.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\QuickAttach\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\QuickAttach"; Filename: "{app}\QuickAttach.exe"
Name: "{autodesktop}\QuickAttach"; Filename: "{app}\QuickAttach.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\QuickAttach.exe"; Description: "{cm:LaunchProgram,QuickAttach}"; Flags: nowait postinstall skipifsilent
