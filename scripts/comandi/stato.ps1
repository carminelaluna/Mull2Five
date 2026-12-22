<#
.SYNOPSIS
  A che punto siamo: file da salvare, rami, CI, cosa gira su staging e produzione.
#>
Invoke-Git fetch -q origin
$branch = Invoke-Git branch --show-current
$changed = @(Invoke-Git status --short)
Write-Host "`n  Ramo $branch, $($changed.Count) file non salvati"
$changed | Select-Object -First 20 | ForEach-Object { Write-Host "      $_" }
foreach ($pair in @(@('origin/develop', 'develop', 'da mandare su develop'), @('origin/main', 'origin/develop', 'su develop, non ancora in produzione'), @('origin/develop', 'origin/main', 'SU MAIN MA NON SU DEVELOP'))) {
    $commits = @(Invoke-Git log --oneline "$($pair[0])..$($pair[1])")
    if ($commits) { Write-Host "  $($commits.Count) commit $($pair[2])"; $commits | Select-Object -First 10 | ForEach-Object { Write-Host "      $_" } }
}
foreach ($where in 'staging', 'produzione') {
    $sha = Invoke-Git rev-parse "origin/$($Branches[$where])"
    $health = Get-Health $where
    $ci = Get-Runs $Branches[$where] $sha | Where-Object name -eq 'CI' | Select-Object -First 1
    $result = if (-not $ci) { 'nessuna' } elseif ($ci.status -ne 'completed') { 'in corso' } else { $ci.conclusion }
    if (-not $health) { Write-Bad "$where non risponde (CI: $result)"; continue }
    $line = "$where gira $($health.commit), stato $($health.status), CI dell'ultimo push: $result"
    if ($health.status -ne 'ok') { Write-Bad $line }
    elseif (-not $sha.StartsWith([string]$health.commit)) { Write-Note "$line, ma l'ultimo push è $($sha.Substring(0, 7))" }
    else { Write-Good $line }
}
