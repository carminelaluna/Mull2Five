<#
.SYNOPSIS
  Quando è stato fatto l'ultimo backup del database vero, o ne fa uno adesso.
.PARAMETER Adesso
  Lancia un backup su GitHub e aspetta che finisca. Legge il database, non lo cambia.
#>
param([switch]$Adesso)
$read = { @(gh run list --workflow backup.yml --limit 5 --json databaseId,status,conclusion,createdAt | ConvertFrom-Json | ForEach-Object { $_ }) }
if ($Adesso) {
    $old = @(& $read)[0].databaseId
    gh workflow run backup.yml --ref main
    if ($LASTEXITCODE -ne 0) { throw 'il backup non è partito' }
    foreach ($try in 1..60) {
        Start-Sleep -Seconds 10
        $run = @(& $read)[0]
        if ($run.databaseId -ne $old -and $run.status -eq 'completed') { break }
    }
    if ($run.databaseId -eq $old -or $run.status -ne 'completed') { throw 'dopo 10 minuti non è finito: gh run list --workflow backup.yml' }
}
$runs = @(& $read)
foreach ($run in $runs) {
    $line = '{0:dd/MM/yyyy HH:mm}' -f ([datetime]$run.createdAt).ToLocalTime()
    if ($run.status -ne 'completed') { Write-Note "$line in corso" } elseif ($run.conclusion -eq 'success') { Write-Good $line } else { Write-Bad "$line $($run.conclusion)" }
}
$good = $runs | Where-Object conclusion -eq 'success' | Select-Object -First 1
if (-not $good -or ((Get-Date).ToUniversalTime() - ([datetime]$good.createdAt).ToUniversalTime()).TotalHours -gt 48) { throw 'nessun backup riuscito negli ultimi due giorni: docs\comandi.md, sezione 7' }
