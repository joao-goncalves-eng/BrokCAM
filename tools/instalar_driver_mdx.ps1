<#
.SYNOPSIS
    Instala (ou remove) o driver WinUSB da Roland MDX-40A para o BrokCAM controlar a máquina.

.DESCRIPTION
    O Windows liga a MDX-40A ao driver genérico de impressora USB (usbprint), que só o VPanel
    usa. O BrokCAM fala com a máquina pelo libusb, que precisa do driver WinUSB — que já vem
    no Windows 10/11. Este script faz o mesmo que o Zadig (técnica da biblioteca libwdi), sem
    baixar nada:

      1. gera um pacote de driver mínimo (INF que só aponta para o winusb.inf do Windows) para
         o USB ID 0B75:03DB (Roland MDX-40A);
      2. gera o catálogo (.cat) e o assina com um certificado criado NESTE PC; a chave privada
         é apagada logo depois (ninguém consegue assinar mais nada com ele) e só o certificado
         público fica nos repositórios "Autoridades raiz" e "Fornecedores confiáveis";
      3. instala o pacote (pnputil) e força a MDX-40A a usá-lo.

    Precisa de administrador (pede o UAC sozinho). Com -Remover, desfaz tudo: apaga o pacote,
    remove o certificado e devolve a máquina ao driver de impressora do Windows (para o VPanel).

.PARAMETER Remover
    Desinstala o driver do BrokCAM e remove o certificado.

.PARAMETER Silencioso
    Não espera Enter no fim (usado pelo instalador do BrokCAM).

.NOTES
    Parte do BrokCAM (licença MIT). Rode com:
      powershell -ExecutionPolicy Bypass -File tools\instalar_driver_mdx.ps1
#>
[CmdletBinding()]
param(
    [switch]$Remover,
    [switch]$Silencioso
)

$ErrorActionPreference = 'Stop'
$VID = '0B75'
$PID_ = '03DB'
$HWID = "USB\VID_${VID}&PID_${PID_}"
$PROVIDER = 'BrokCAM'
$CERT_SUBJECT = 'CN=BrokCAM - driver WinUSB da Roland MDX-40A (gerado neste PC)'
$INF_NAME = 'brokcam_mdx40a.inf'
$CAT_NAME = 'brokcam_mdx40a.cat'
# GUID da interface do dispositivo (fixo, para o libusb/WinUSB acharem a máquina)
$IFACE_GUID = '{5D8B6E1A-0B75-43DB-9A41-B70CA3D0A40A}'
$LOG = Join-Path $env:TEMP 'brokcam-driver-mdx.log'

function Escrever([string]$texto, [string]$cor = 'Gray') {
    Write-Host $texto -ForegroundColor $cor
    Add-Content -Path $LOG -Value ("{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $texto) -Encoding UTF8
}

function Terminar([int]$codigo) {
    if (-not $Silencioso) {
        Write-Host ''
        Read-Host 'Pressione Enter para fechar' | Out-Null
    }
    exit $codigo
}

# ---------------------------------------------------------------- administrador
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $args_ = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"")
    if ($Remover) { $args_ += '-Remover' }
    if ($Silencioso) { $args_ += '-Silencioso' }
    try {
        $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $args_ -Verb RunAs -Wait -PassThru
        exit $p.ExitCode
    } catch {
        Write-Host 'É preciso aceitar o pedido de administrador (UAC) para instalar o driver.' -ForegroundColor Yellow
        exit 5
    }
}

# ---------------------------------------------------------------- API do Windows (newdev.dll)
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class BrokcamNewDev {
    [DllImport("newdev.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern bool UpdateDriverForPlugAndPlayDevicesW(IntPtr hwndParent, string HardwareId,
        string FullInfPath, uint InstallFlags, out bool bRebootRequired);
}
'@ -ErrorAction SilentlyContinue

function Dispositivos {
    @(Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -like "USB\VID_${VID}&PID_${PID_}*" })
}

function Servico($dev) {
    try { (Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName 'DEVPKEY_Device_Service').Data } catch { '' }
}

function PacotesBrokcam {
    # nomes oemNN.inf publicados pelo BrokCAM para a MDX-40A
    $saida = & pnputil.exe /enum-drivers 2>$null
    $atual = @{}
    $lista = @()
    foreach ($linha in $saida) {
        if ($linha -match '^\s*$') {
            if ($atual['pub'] -and $atual['orig'] -eq $INF_NAME) { $lista += $atual['pub'] }
            $atual = @{}
            continue
        }
        $partes = $linha -split ':', 2
        if ($partes.Count -lt 2) { continue }
        $valor = $partes[1].Trim()
        if ($valor -match '^oem\d+\.inf$') { $atual['pub'] = $valor }
        elseif ($valor -ieq $INF_NAME) { $atual['orig'] = $INF_NAME }
    }
    if ($atual['pub'] -and $atual['orig'] -eq $INF_NAME) { $lista += $atual['pub'] }
    $lista | Select-Object -Unique
}

function RemoverCertificados {
    foreach ($loja in 'Cert:\LocalMachine\Root', 'Cert:\LocalMachine\TrustedPublisher', 'Cert:\CurrentUser\My', 'Cert:\LocalMachine\My') {
        Get-ChildItem $loja -ErrorAction SilentlyContinue | Where-Object { $_.Subject -eq $CERT_SUBJECT } | ForEach-Object {
            Remove-Item -Path $_.PSPath -DeleteKey -ErrorAction SilentlyContinue
            Remove-Item -Path $_.PSPath -ErrorAction SilentlyContinue
        }
    }
}

Escrever "BrokCAM — driver WinUSB da Roland MDX-40A ($HWID)" 'Cyan'

# ================================================================ remover
if ($Remover) {
    $pacotes = @(PacotesBrokcam)
    foreach ($oem in $pacotes) {
        Escrever "Removendo o pacote $oem…"
        & pnputil.exe /delete-driver $oem /uninstall /force | Out-Null
    }
    RemoverCertificados
    & pnputil.exe /scan-devices | Out-Null
    Start-Sleep -Seconds 2
    foreach ($d in @(Dispositivos)) {
        Escrever ("{0}: driver atual = {1}" -f $d.FriendlyName, (Servico $d))
    }
    if ($pacotes.Count -eq 0) {
        Escrever 'Nenhum driver do BrokCAM estava instalado.' 'Yellow'
    } else {
        Escrever 'Driver do BrokCAM removido. Se o VPanel não achar a máquina, desconecte e conecte o cabo USB.' 'Green'
    }
    Terminar 0
}

# ================================================================ instalar
$devs = @(Dispositivos)      # @(): com um só dispositivo o PowerShell 5.1 não devolve lista
if ($devs.Count -gt 0) {
    foreach ($d in $devs) {
        Escrever ("Encontrada: {0} (driver atual: {1})" -f $d.FriendlyName, (Servico $d))
    }
    if (@($devs | Where-Object { (Servico $_) -ieq 'WinUSB' -and $_.Status -eq 'OK' }).Count -eq $devs.Count) {
        Escrever 'A MDX-40A já usa o WinUSB. Nada a fazer.' 'Green'
        Terminar 0
    }
} else {
    Escrever 'A MDX-40A não está conectada agora: o driver será instalado e usado quando ela for ligada.' 'Yellow'
}

$pasta = Join-Path $env:TEMP ("brokcam-driver-mdx-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $pasta | Out-Null
$inf = Join-Path $pasta $INF_NAME
$cat = Join-Path $pasta $CAT_NAME
$data = (Get-Date).ToString('MM/dd/yyyy', [Globalization.CultureInfo]::InvariantCulture)

$conteudo = @"
; Pacote de driver gerado pelo BrokCAM: liga a Roland MDX-40A ao WinUSB do próprio Windows.
[Version]
Signature   = "`$Windows NT`$"
Class       = USBDevice
ClassGUID   = {88BAE032-5A81-49f0-BC3D-A4FF138216D6}
Provider    = %Provider%
DriverVer   = $data,1.0.0.0
CatalogFile = $CAT_NAME

[Manufacturer]
%Fabricante% = Roland, NTamd64, NTx86, NTarm64

[Roland.NTamd64]
%Dispositivo% = MDX_Install, $HWID

[Roland.NTx86]
%Dispositivo% = MDX_Install, $HWID

[Roland.NTarm64]
%Dispositivo% = MDX_Install, $HWID

[MDX_Install]
Include = winusb.inf
Needs   = WINUSB.NT

[MDX_Install.Services]
Include = winusb.inf
Needs   = WINUSB.NT.Services

[MDX_Install.HW]
AddReg = MDX_AddReg

[MDX_AddReg]
HKR,,DeviceInterfaceGUIDs,0x10000,"$IFACE_GUID"

[Strings]
Provider    = "$PROVIDER"
Fabricante  = "Roland DG"
Dispositivo = "Roland MDX-40A (WinUSB - BrokCAM)"
"@
# INF em UTF-16 LE (com BOM): o formato que o Windows sempre aceita
[IO.File]::WriteAllText($inf, $conteudo, [Text.Encoding]::Unicode)
Escrever "Pacote gerado em $pasta"

try {
    # reinstalação limpa: tira pacotes/certificado de uma instalação anterior do BrokCAM
    foreach ($oem in @(PacotesBrokcam)) {
        Escrever "Removendo a versão anterior ($oem)…"
        & pnputil.exe /delete-driver $oem /force | Out-Null
    }
    New-FileCatalog -Path $inf -CatalogFilePath $cat -CatalogVersion 2.0 | Out-Null
    RemoverCertificados
    $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $CERT_SUBJECT `
        -CertStoreLocation 'Cert:\LocalMachine\My' -KeyUsage DigitalSignature -KeyAlgorithm RSA -KeyLength 2048 `
        -HashAlgorithm SHA256 -NotAfter (Get-Date).AddYears(20)
    $sig = Set-AuthenticodeSignature -FilePath $cat -Certificate $cert -HashAlgorithm SHA256
    if ($sig.Status -ne 'Valid' -and $sig.Status -ne 'UnknownError') {
        throw "Falha ao assinar o catálogo: $($sig.StatusMessage)"
    }
    $cer = Join-Path $pasta 'brokcam_mdx40a.cer'
    Export-Certificate -Cert $cert -FilePath $cer | Out-Null
    # chave privada apagada: o certificado não serve para assinar mais nada
    Remove-Item -Path $cert.PSPath -DeleteKey
    Import-Certificate -FilePath $cer -CertStoreLocation 'Cert:\LocalMachine\Root' | Out-Null
    Import-Certificate -FilePath $cer -CertStoreLocation 'Cert:\LocalMachine\TrustedPublisher' | Out-Null
    Escrever 'Catálogo assinado (certificado local, chave privada já apagada).'

    $saida = & pnputil.exe /add-driver $inf 2>&1
    $saida | ForEach-Object { Add-Content -Path $LOG -Value "  pnputil: $_" -Encoding UTF8 }
    if (@(0, 259, 3010) -notcontains $LASTEXITCODE) {
        throw "O Windows recusou o pacote do driver (pnputil código $LASTEXITCODE). Detalhes em $LOG"
    }
    Escrever 'Pacote do driver adicionado ao Windows.'

    if ($devs.Count -gt 0) {
        $reboot = $false
        $INSTALLFLAG_FORCE = 0x1
        $ok = [BrokcamNewDev]::UpdateDriverForPlugAndPlayDevicesW([IntPtr]::Zero, $HWID, $inf, $INSTALLFLAG_FORCE, [ref]$reboot)
        if (-not $ok) {
            $err = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
            throw ("O Windows não aplicou o driver à MDX-40A (erro 0x{0:X8}). Detalhes em {1}" -f $err, $LOG)
        }
        Start-Sleep -Seconds 2
        foreach ($d in @(Dispositivos)) {
            Escrever ("{0}: driver atual = {1} ({2})" -f $d.FriendlyName, (Servico $d), $d.Status)
        }
        if ($reboot) { Escrever 'O Windows pediu para reiniciar o computador para concluir.' 'Yellow' }
    }
    Escrever 'Pronto! No BrokCAM, atualize a lista de portas (↻) e conecte em USB:MDX-40A.' 'Green'
    Escrever 'Para voltar ao VPanel: rode este script com -Remover (ou InstalarDriverMDX.bat remover).'
    Terminar 0
} catch {
    Escrever ("ERRO: " + $_.Exception.Message) 'Red'
    Escrever "Alternativa: use o Zadig (https://zadig.akeo.ie) — passo a passo em docs/INSTALACAO.md." 'Yellow'
    Terminar 1
} finally {
    Remove-Item -Path $pasta -Recurse -Force -ErrorAction SilentlyContinue
}
