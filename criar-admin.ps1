param([string]$VoxPDF = 'C:\Programas\VoxPDF')
$ErrorActionPreference = 'Stop'
$python = Join-Path $VoxPDF '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Instale o VoxPDF primeiro.' }
$nome = Read-Host 'Nome do administrador'
$email = Read-Host 'E-mail do administrador'
$senha = Read-Host 'Senha do administrador (12 a 128 caracteres)' -AsSecureString
if ($senha.Length -lt 12 -or $senha.Length -gt 128) { throw 'A senha deve ter de 12 a 128 caracteres.' }
$credencial = [System.Management.Automation.PSCredential]::new('admin',$senha)
$OutputEncoding = [Text.UTF8Encoding]::new($false)
Push-Location $PSScriptRoot
try {
    $credencial.GetNetworkCredential().Password | & $python -B -X utf8 -m concurseiro.accounts --name "$nome" --email "$email"
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
} finally {
    Pop-Location
    Remove-Variable credencial,senha -ErrorAction SilentlyContinue
}
