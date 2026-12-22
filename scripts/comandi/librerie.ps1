<#
.SYNOPSIS
  Le librerie Python da aggiornare, una volta al mese; con -Applica riscrive i due elenchi.
.DESCRIPTION
  .\m2f librerie             dice cosa cambierebbe, senza toccare niente
  .\m2f librerie -Applica    riscrive requirements.lock e requirements-dev.lock e le
                             installa in .venv. Poi: .\m2f test
.PARAMETER Applica
  Riscrive gli elenchi e installa.
#>
param([switch]$Applica)
$ErrorActionPreference = 'Continue'
wsl --cd $Root bash scripts/comandi/librerie.sh $(if ($Applica) { 'applica' } else { 'guarda' })
if ($LASTEXITCODE -ne 0) { throw 'elenco non rifatto: docs\hosting.md, "Aggiornare le librerie"' }
