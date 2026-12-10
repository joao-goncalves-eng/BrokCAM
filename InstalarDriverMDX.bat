@echo off
rem Instala (ou, com "remover", desinstala) o driver WinUSB da Roland MDX-40A para o BrokCAM.
rem Pede permissao de administrador (UAC). Detalhes: docs\INSTALACAO.md
cd /d "%~dp0"
if /i "%~1"=="remover" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "tools\instalar_driver_mdx.ps1" -Remover
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "tools\instalar_driver_mdx.ps1"
)
