; Instalador do BrokCAM para Windows (Inno Setup 6).
;
; Empacota a pasta gerada pelo PyInstaller (dist\BrokCAM) num único instalador:
;   dist\BrokCAM-<versão>-windows-x64-instalador.exe
;
; Não rode direto: use GerarExecutavel.bat (tools\build_exe.ps1), que gera o executável, testa e
; chama o compilador do Inno Setup se ele estiver instalado. No GitHub, o workflow
; .github\workflows\release.yml faz o mesmo a cada tag vX.Y.Z.
;
; Compilar à mão:  ISCC.exe /DAppVersion=0.4.1 installer\BrokCAM.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
; Parte numérica da versão (sem "-beta.1" etc.): VersionInfoVersion só aceita números
#define AppVersionNum Copy(AppVersion, 1, Pos("-", AppVersion + "-") - 1)
#ifndef SourceDir
  #define SourceDir "..\dist\BrokCAM"
#endif

#define AppName "BrokCAM"
#define AppExe "BrokCAM.exe"
#define AppUrl "https://github.com/joao-goncalves-eng/BrokCAM"

[Setup]
; AppId identifica o programa para atualizações/desinstalação: NÃO mude entre versões.
AppId={{6F1C2B7E-3D4A-4B8E-9C21-7A5E0B3D9F42}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=João Antônio Gonçalves
AppPublisherURL={#AppUrl}
AppSupportURL={#AppUrl}/issues
AppUpdatesURL={#AppUrl}/releases
AppComments=CAM para fabricar PCBs em fresadoras e lasers GRBL
VersionInfoVersion={#AppVersionNum}
VersionInfoDescription=Instalador do BrokCAM
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Instala só para o usuário atual sem pedir administrador; o assistente oferece "para todos".
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupIconFile=..\brokcam\ui\assets\brokcam.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName} {#AppVersion}
OutputDir=..\dist
OutputBaseFilename={#AppName}-{#AppVersion}-windows-x64-instalador
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
; Fecha o BrokCAM aberto antes de atualizar
CloseApplications=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
brazilianportuguese.AssocGroup=Associação de arquivos:
brazilianportuguese.AssocBcam=Abrir projetos .bcam com o BrokCAM (duplo clique)
brazilianportuguese.BcamType=Projeto do BrokCAM
english.AssocGroup=File associations:
english.AssocBcam=Open .bcam projects with BrokCAM (double click)
english.BcamType=BrokCAM project
brazilianportuguese.DriverGroup=Máquinas:
brazilianportuguese.MdxDriver=Instalar o driver USB da Roland MDX-40A (WinUSB; pede administrador)
brazilianportuguese.MdxDriverRun=Instalando o driver da Roland MDX-40A...
english.DriverGroup=Machines:
english.MdxDriver=Install the Roland MDX-40A USB driver (WinUSB; asks for administrator)
english.MdxDriverRun=Installing the Roland MDX-40A driver...

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "assocbcam"; Description: "{cm:AssocBcam}"; GroupDescription: "{cm:AssocGroup}"
; driver WinUSB da Roland MDX-40A (troca o driver de impressora do Windows; o VPanel deixa de achar a máquina)
Name: "mdxdriver"; Description: "{cm:MdxDriver}"; GroupDescription: "{cm:DriverGroup}"; Flags: unchecked

[InstallDelete]
; Atualização: remove a pasta interna da versão anterior para não sobrarem bibliotecas antigas
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; Comment: "CAM para PCB com GRBL"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.bcam\OpenWithProgids"; ValueType: string; ValueName: "BrokCAM.Projeto"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assocbcam
Root: HKA; Subkey: "Software\Classes\BrokCAM.Projeto"; ValueType: string; ValueName: ""; ValueData: "{cm:BcamType}"; Flags: uninsdeletekey; Tasks: assocbcam
Root: HKA; Subkey: "Software\Classes\BrokCAM.Projeto\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe},0"; Tasks: assocbcam
Root: HKA; Subkey: "Software\Classes\BrokCAM.Projeto\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: assocbcam

[Run]
; o script pede o UAC sozinho e grava um log em %TEMP%\brokcam-driver-mdx.log
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\_internal\tools\instalar_driver_mdx.ps1"" -Silencioso"; StatusMsg: "{cm:MdxDriverRun}"; Flags: runhidden waituntilterminated; Tasks: mdxdriver
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; atualização automática (o BrokCAM roda o instalador com /SILENT /RELAUNCH=1): reabre o programa no fim
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: ShouldRelaunch

[Code]
function ShouldRelaunch: Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCH|0}') = '1';
end;

[UninstallRun]
; devolve a MDX-40A ao driver de impressora do Windows (VPanel) se o driver foi instalado por aqui
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\_internal\tools\instalar_driver_mdx.ps1"" -Remover -Silencioso"; RunOnceId: "RemoverDriverMDX"; Flags: runhidden waituntilterminated; Tasks: mdxdriver
