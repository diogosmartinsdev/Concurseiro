param(
    [string]$VoxPDF = 'C:\Programas\VoxPDF',
    [string]$Edital = 'C:\Concursos - Editais\Edital-INB-2026.pdf',
    [string]$Retificacao = 'C:\Concursos - Editais\concurso-inb-retificacao-do-edital.pdf',
    [ValidateRange(1024,65535)][int]$Port = 8090,
    [switch]$Rapido,
    [switch]$GeminiQuestoes,
    [ValidatePattern('^[a-z0-9-]+:[A-Z0-9]+$')][string]$PrioridadeEstudo,
    [switch]$Lan,
    [string]$Ip
)
$ErrorActionPreference = 'Stop'
$VoxPDF = (Resolve-Path -LiteralPath $VoxPDF).Path
$python = Join-Path $VoxPDF '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Conclua a instalacao do VoxPDF primeiro.' }
foreach ($file in @($Edital,$Retificacao)) {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Arquivo nao encontrado: $file" }
}
$env:VOXPDF_HOME = $VoxPDF
$env:CONCURSEIRO_EDITAL = (Resolve-Path -LiteralPath $Edital).Path
$env:CONCURSEIRO_RETIFICACAO = (Resolve-Path -LiteralPath $Retificacao).Path
$env:CONCURSEIRO_ALLOWED_HOSTS = 'localhost,127.0.0.1,[::1]'
$env:CONCURSEIRO_AUTH = ''
$bind = '127.0.0.1'
if ($Lan) {
    $address = $null
    if (!$Ip -or ![System.Net.IPAddress]::TryParse($Ip,[ref]$address) -or
        $address.AddressFamily -ne 'InterNetwork') { throw 'Informe o IPv4 do Wi-Fi com -Lan -Ip.' }
    $secret = Read-Host 'Digite uma senha para o Concurseiro com 12 caracteres ou mais' -AsSecureString
    if ($secret.Length -lt 12) { throw 'Use pelo menos 12 caracteres.' }
    $credential = [System.Management.Automation.PSCredential]::new('concurseiro',$secret)
    $env:CONCURSEIRO_AUTH = 'concurseiro:' + $credential.GetNetworkCredential().Password
    $env:CONCURSEIRO_ALLOWED_HOSTS += ",$address"
    $bind = '0.0.0.0'
    Write-Host ('No celular, na mesma rede: http://{0}:{1} (usuario concurseiro)' -f $address,$Port)
}
$previousGeminiMode = $env:CONCURSEIRO_QUESTOES_GEMINI
$previousGeminiKey = $env:GEMINI_API_KEY
if ($GeminiQuestoes -and !$env:GEMINI_API_KEY) {
    $geminiSecret = Read-Host 'Cole a chave da API do Google AI Studio' -AsSecureString
    if (!$geminiSecret.Length) { throw 'A chave do Gemini nao pode ficar vazia.' }
    $env:GEMINI_API_KEY = [System.Management.Automation.PSCredential]::new('gemini', $geminiSecret).GetNetworkCredential().Password
}
Push-Location $PSScriptRoot
$previousFastMode = $env:CONCURSEIRO_ESTUDO_RAPIDO
$previousPriority = $env:CONCURSEIRO_PRIORIDADE_ESTUDO
try {
    $env:CONCURSEIRO_QUESTOES_GEMINI = if ($GeminiQuestoes) { '1' } else { '0' }
    $env:CONCURSEIRO_PRIORIDADE_ESTUDO = $PrioridadeEstudo
    $env:CONCURSEIRO_ESTUDO_RAPIDO = if ($Rapido) { '1' } else { '0' }
    if ($Rapido) { Write-Host 'Modo rapido do Ollama para aulas e questoes: qwen2.5:1.5b' }
    Write-Host "No PC: http://localhost:$Port"
    & $python -B -m uvicorn concurseiro.app:app --host $bind --port $Port
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
} finally {
    $env:CONCURSEIRO_ESTUDO_RAPIDO = $previousFastMode
    $env:CONCURSEIRO_PRIORIDADE_ESTUDO = $previousPriority
    $env:CONCURSEIRO_QUESTOES_GEMINI = $previousGeminiMode
    $env:GEMINI_API_KEY = $previousGeminiKey
    Pop-Location
    Remove-Item Env:CONCURSEIRO_AUTH -ErrorAction SilentlyContinue
}
