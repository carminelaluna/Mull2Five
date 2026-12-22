<#
.SYNOPSIS
  Le ultime CI, e di quella rossa solo le righe dell'errore.
.PARAMETER Rilancia
  Rilancia la parte fallita dell'ultima CI rossa. Serve se è caduta la rete, non il codice.
#>
param([switch]$Rilancia)
$runs = @((gh run list --limit 40 --json databaseId,name,status,conclusion,headBranch,headSha,displayTitle,event | ConvertFrom-Json) | Where-Object event -eq 'push')
foreach ($run in $runs | Select-Object -First 6) {
    $line = '{0,-8} {1} {2,-14} {3}' -f $run.headBranch, $run.headSha.Substring(0, 7), $run.name, $run.displayTitle
    if ($run.status -ne 'completed') { Write-Note "$line (in corso)" } elseif ($run.conclusion -eq 'success') { Write-Good $line } else { Write-Bad "$line ($($run.conclusion))" }
}
# Conta l'ultima di ogni lavoro e ramo: un rosso già corretto non interessa più.
$red = $runs | Group-Object headBranch, name | ForEach-Object { $_.Group[0] } | Where-Object { $_.conclusion -eq 'failure' } | Select-Object -First 1
if (-not $red) { return }
Write-Host "`n  Rossa, $($red.headBranch) $($red.headSha.Substring(0, 7)):"
Show-RunErrors $red.databaseId
if ($Rilancia) { gh run rerun $red.databaseId --failed; if ($LASTEXITCODE -ne 0) { throw 'non rilanciata' }; Write-Good 'rilanciata' }
