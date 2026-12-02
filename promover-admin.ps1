param(
    [Parameter(Mandatory)][string]$Email,
    [string]$Destino = 'C:\Programas\Concurseiro',
    [string]$VoxPDF = 'C:\Programas\VoxPDF'
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $VoxPDF '.venv\Scripts\python.exe'
$db = Join-Path $Destino 'data\contas.sqlite3'
if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Python do VoxPDF nao encontrado.'
}
if (!(Test-Path -LiteralPath $db -PathType Leaf)) {
    throw 'Banco de contas nao encontrado. Crie a conta de aluno primeiro.'
}

$promover = @'
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

database = Path(sys.argv[1]).resolve()
email = sys.argv[2].strip().lower()

with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=5)) as db, db:
    db.execute("BEGIN IMMEDIATE")
    account = db.execute("SELECT id, role FROM accounts WHERE email = ?", (email,)).fetchone()
    if account is None:
        raise SystemExit("Conta nao encontrada neste Concurseiro.")
    account_id, role = account
    if role == "admin":
        print("Esta conta ja e administradora.")
    else:
        db.execute("UPDATE accounts SET role = 'admin' WHERE id = ?", (account_id,))
        db.execute("DELETE FROM sessions WHERE account_id = ?", (account_id,))
        print("Conta promovida. Entre novamente no Concurseiro para acessar Administracao.")
'@
$promover | & $python -B - $db $Email
if ($LASTEXITCODE -ne 0) { throw 'A promocao da conta falhou.' }
