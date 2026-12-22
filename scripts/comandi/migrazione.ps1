<#
.SYNOPSIS
  Crea una migrazione, o senza nome dice cosa cambia nello schema rispetto al sito vero.
.DESCRIPTION
  .\m2f migrazione                    modelli e migrazioni cambiati da quello che è online
  .\m2f migrazione "cosa cambia"      scrive il file in migrations\versions, da rileggere
#>
param([string]$Nome)
if (-not $Nome) {
    $health = Get-Health 'produzione'
    if (-not $health) { throw 'il sito vero non risponde: non so che schema ha' }
    Write-Host "  In produzione: commit $($health.commit), schema $($health.schema.applicata)"
    $diff = @(Invoke-Git diff --stat $health.commit '--' backend/app/models.py migrations/versions) + @(Invoke-Git ls-files --others --exclude-standard '--' migrations/versions)
    if ($diff) { $diff | ForEach-Object { Write-Host "      $_" } } else { Write-Good 'nessuna differenza di schema' }
    return
}
$ErrorActionPreference = 'Continue'
# Un database nuovo, solo con le migrazioni: quello di sviluppo ha differenze sue, e finirebbero
# nel file. -e: senza passare da una shell, che si fermerebbe su un apostrofo nel nome.
$database = "DATABASE_URL=sqlite:////tmp/m2f_migrazione_$PID.db"
wsl --cd $Root -e env $database ./.venv/bin/alembic upgrade head 2>$null
if ($LASTEXITCODE -ne 0) { throw 'le migrazioni che ci sono già non passano: .\m2f test' }
wsl --cd $Root -e env $database ./.venv/bin/alembic revision --autogenerate -m $Nome 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'alembic non ha scritto la migrazione' }
wsl -e rm -f "/tmp/m2f_migrazione_$PID.db"
$file = Get-ChildItem (Join-Path $Root 'migrations\versions') -Filter *.py | Sort-Object LastWriteTime | Select-Object -Last 1
Write-Good "migrations\versions\$($file.Name)"
$upgrade = [regex]::Match((Get-Content $file.FullName -Raw -Encoding UTF8), '(?s)def upgrade.*?(?=\r?\ndef |\z)').Value.Trim() -split '\r?\n'
$upgrade | Select-Object -First 40 | ForEach-Object { Write-Host "      $_" }
Write-Note 'rileggila, e provala su un database con molte righe (docs\comandi.md, sezione 6)'
