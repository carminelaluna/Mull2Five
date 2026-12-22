<#
.SYNOPSIS
  Cosa toccano le modifiche: per ogni file le pagine e i file che lo usano (per lo schemino).
.DESCRIPTION
  .\m2f tocca              le modifiche non ancora salvate
  .\m2f tocca origin/main  tutto quello che è cambiato da lì
#>
param([string]$Da = 'HEAD')
node (Join-Path $PSScriptRoot 'tocca.mjs') $Da
if ($LASTEXITCODE -ne 0) { throw 'non riesco a leggere le modifiche' }
