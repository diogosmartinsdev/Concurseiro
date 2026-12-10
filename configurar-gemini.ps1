param(
    [Parameter(Mandatory=$true)][string]$Email,
    [switch]$Remover,
    [string]$VoxPDF = 'C:\Programas\VoxPDF'
)
$ErrorActionPreference = 'Stop'
$python = Join-Path $VoxPDF '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Instale o VoxPDF primeiro.' }
$OutputEncoding = [Text.UTF8Encoding]::new($false)
Push-Location $PSScriptRoot
try {
    if ($Remover) {
        & $python -B -X utf8 -m concurseiro.accounts --email $Email --remover-gemini
    } else {
        $chaveConcurseiro = Read-Host 'Cole a chave do Google AI Studio' -AsSecureString
        if (!$chaveConcurseiro.Length) { throw 'Informe a chave da API do Gemini.' }
        $credencialConcurseiro = [System.Management.Automation.PSCredential]::new('gemini', $chaveConcurseiro)
        $credencialConcurseiro.GetNetworkCredential().Password |
            & $python -B -X utf8 -m concurseiro.accounts --email $Email --configurar-gemini
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    if ($chaveConcurseiro) { $chaveConcurseiro.Dispose() }
    Remove-Variable chaveConcurseiro,credencialConcurseiro -ErrorAction SilentlyContinue
    Pop-Location
}
