param(
    [string]$Destino = 'C:\Programas\Concurseiro',
    [switch]$Iniciar
)
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$target = [IO.Path]::GetFullPath($Destino)
if ($target.TrimEnd('\') -ieq $source.TrimEnd('\')) {
    throw 'Escolha uma pasta de destino diferente da pasta do instalador.'
}
if (Test-Path -LiteralPath $target) {
    $item = Get-Item -LiteralPath $target
    if (!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'O destino precisa ser uma pasta regular.'
    }
    $hasFiles = Get-ChildItem -LiteralPath $target -Force | Select-Object -First 1
    if ($hasFiles -and !(Test-Path -LiteralPath (Join-Path $target 'concurseiro\app.py'))) {
        throw 'A pasta de destino contem outros arquivos. Escolha uma pasta vazia.'
    }
}
$files = @(
    '.gitignore', 'README.md', 'ESCALA.md', 'start.ps1', 'ver-sugestoes.ps1', 'criar-admin.ps1', 'configurar-gemini.ps1', 'conteudo.json', 'materiais.json', 'simulado.json', 'certificacoes.json',
    'concurseiro\app.py', 'concurseiro\documents.py', 'concurseiro\feedback.py', 'concurseiro\notices.py', 'concurseiro\study.py', 'concurseiro\banescor-aulas.json', 'concurseiro\banestes-ti-aulas.json', 'concurseiro\daily.py', 'concurseiro\local_key.py', 'concurseiro\question_generator.py', 'concurseiro\banestes-cronograma.json', 'concurseiro\accounts.py', 'web\index.html',
    'web\styles.css', 'web\app.js', 'web\layout.js', 'web\termos.html', 'web\privacidade.html', 'web\legal.js'
)
foreach ($file in $files) {
    if (!(Test-Path -LiteralPath (Join-Path $source $file) -PathType Leaf)) {
        throw "Arquivo da instalacao ausente: $file"
    }
}
foreach ($file in $files) {
    $destination = Join-Path $target $file
    $parent = Split-Path -Parent $destination
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $source $file) -Destination $destination -Force
}
Write-Host "Concurseiro instalado em $target"
if ($Iniciar) {
    & (Join-Path $target 'start.ps1')
}
