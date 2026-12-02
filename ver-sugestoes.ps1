param(
    [ValidateRange(1,1000)][int]$Limite = 50,
    [string]$VoxPDF = 'C:\Programas\VoxPDF'
)
$ErrorActionPreference = 'Stop'
$python = Join-Path $VoxPDF '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Instale o VoxPDF ou informe sua pasta com -VoxPDF.' }
Push-Location $PSScriptRoot
try {
    & $python -B -X utf8 -m concurseiro.feedback --limit $Limite
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
