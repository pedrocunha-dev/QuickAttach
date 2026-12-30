; Instalador Windows do Anexa Fácil (Inno Setup 6). Salvo em UTF-8 com BOM por causa dos acentos.
; Gerado pelo workflow .github/workflows/build-windows.yml a partir de dist\AnexaFacil\.

#ifndef AppVersion
  #define AppVersion "1.4.1"
#endif

[Setup]
; Mesmo AppId do QuickAttach (nome até a 1.3.0): instala por cima, em vez de criar outro programa
AppId={{6B0F3C1E-7A54-4C59-9E0B-51A2C3D4E5F6}
AppName=Anexa Fácil
AppVersion={#AppVersion}
AppPublisher=Pedro Cunha
DefaultDirName={localappdata}\Programs\AnexaFacil
DefaultGroupName=Anexa Fácil
UsePreviousGroup=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=AnexaFacil-Setup
SetupIconFile=..\quickattach.ico
UninstallDisplayIcon={app}\AnexaFacil.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Restos da versão anterior. Os dados e as credenciais ficam em outra pasta (%USERPROFILE%)
Type: files; Name: "{app}\QuickAttach.exe"
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{autodesktop}\QuickAttach.lnk"
Type: filesandordirs; Name: "{autoprograms}\QuickAttach"

[Files]
Source: "..\dist\AnexaFacil\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: FaltaWebView2

[Icons]
Name: "{group}\Anexa Fácil"; Filename: "{app}\AnexaFacil.exe"
Name: "{autodesktop}\Anexa Fácil"; Filename: "{app}\AnexaFacil.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Instalando o componente WebView2 da Microsoft..."; Check: FaltaWebView2
Filename: "{app}\AnexaFacil.exe"; Description: "{cm:LaunchProgram,Anexa Fácil}"; Flags: nowait postinstall skipifsilent

[Code]
function TemWebView2(Raiz: Integer; Chave: String): Boolean;
var
  Versao: String;
begin
  Result := RegQueryStringValue(Raiz, Chave + '\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Versao)
    and (Versao <> '') and (Versao <> '0.0.0.0');
end;

function FaltaWebView2: Boolean;
begin
  Result := not (TemWebView2(HKLM, 'SOFTWARE\WOW6432Node') or TemWebView2(HKLM, 'SOFTWARE') or TemWebView2(HKCU, 'Software'));
end;
