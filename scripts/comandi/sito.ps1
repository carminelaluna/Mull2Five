<#
.SYNOPSIS
  Controlla che il sito vero e lo staging rispondano: stato, tutte le pagine, le API.
.DESCRIPTION
  .\m2f sito               tutti e due
  .\m2f sito produzione    solo uno
  Legge e basta.
#>
param([string]$Dove)
if ($Dove -and -not $Sites[$Dove]) { throw 'staging o produzione?' }
$failed = $false
foreach ($where in $(if ($Dove) { $Dove } else { 'staging', 'produzione' })) {
    try { Test-Site $where } catch { Write-Bad $_.Exception.Message; $failed = $true }
}
if ($failed) { throw 'qualcosa non va: docs\comandi.md, sezione 3' }
