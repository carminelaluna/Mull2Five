<#
.SYNOPSIS
  Misura quanto ci mettono le pagine, su una rete da telefono, e le confronta con l'ultima volta.
.DESCRIPTION
  .\m2f velocita              il sito vero
  .\m2f velocita staging      lo staging; anche "locale", con .\m2f avvia
  Circa un minuto. Non si conta nelle visite. Le misure restano in reports\, fuori da git.
#>
param([string]$Dove = 'produzione')
$base = if ($Dove -eq 'locale') { 'http://localhost:5173' } else { $Sites[$Dove] }
if (-not $base) { throw 'produzione, staging o locale?' }
node (Join-Path $PSScriptRoot 'velocita.mjs') $base $Dove
if ($LASTEXITCODE -ne 0) { throw 'misura non riuscita' }
