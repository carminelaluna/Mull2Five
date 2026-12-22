<#
.SYNOPSIS
  Ferma quello che gira sul PC: API, pagine e i pytest rimasti appesi.
.DESCRIPTION
  Chiudere la finestra non ferma quello che gira dentro WSL. Tocca solo i programmi di
  questo progetto.
#>
$ErrorActionPreference = 'Continue'
foreach ($pattern in 'uvicorn backend[.]app[.]main', '[.]venv/bin/python -m pytest') {
    $found = @(wsl pgrep -f $pattern)
    if ($found) { wsl pkill -f $pattern; Write-Good "fermato: $($pattern -replace '[\[\]]', '')" }
}
Get-NetTCPConnection -State Listen -LocalPort 5173, 5180 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$_"
    if ($process.CommandLine -like "*$Root*vite*") { Stop-Process -Id $_ -Force; Write-Good 'fermato: Vite' }
    else { Write-Note "sulla porta di Vite c'è un altro programma ($($process.Name)): non lo tocco" }
}
