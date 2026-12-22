<#
.SYNOPSIS
  Avvia il sito sul PC, API e pagine, ognuna nella sua finestra.
.DESCRIPTION
  .\m2f avvia              con mull2five_dev.db, su http://localhost:5173
  .\m2f avvia -Riavvia     prima ferma quello che gira: serve dopo ogni modifica al backend
.PARAMETER Riavvia
  Ferma e riparte.
.PARAMETER Vuoto
  Con un database di prova in /tmp, invece di quello di sviluppo.
#>
param([switch]$Riavvia, [switch]$Vuoto)
if ($Riavvia) { & (Join-Path $PSScriptRoot 'ferma.ps1') }
$database = if ($Vuoto) { 'sqlite:////tmp/m2f_ui.db' } else { 'sqlite:///./mull2five_dev.db' }
if (Test-Port 8000) { Write-Note 'la porta 8000 è già occupata: uso quella che c''è (-Riavvia per ripartire)' }
else { Start-Process wsl "--cd `"$Root`" DATABASE_URL=$database ./.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000" -WindowStyle Minimized }
if (Test-Port 5173) { Write-Note 'la porta 5173 è già occupata: uso quella che c''è' }
else { Start-Process cmd '/c npx vite --port 5173 --strictPort --host 127.0.0.1' -WorkingDirectory (Join-Path $Root 'frontend') -WindowStyle Minimized }
Write-Host '  Aspetto che rispondano (la prima volta anche due minuti)...'
foreach ($try in 1..90) {
    try { $null = Invoke-RestMethod 'http://127.0.0.1:8000/health' -TimeoutSec 2; if (Test-Port 5173) { Write-Good 'http://localhost:5173 (si ferma con .\m2f ferma)'; return } } catch { }
    Start-Sleep -Seconds 2
}
throw 'non risponde: guarda le due finestre ridotte a icona'
