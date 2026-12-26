<#
.SYNOPSIS
  Quante persone insieme regge il sito, su una copia chiusa in questo computer.
.DESCRIPTION
  .\m2f carico                           da 100 a 10.000 giocatori su 10 tornei, con la CPU di Render
  .\m2f carico -Giocatori "300,400,500"  solo questi gradini
  .\m2f carico -Cpu 2 -Processi 2        un piano più grande
  .\m2f carico -Wifi                     tutta la sala su un indirizzo solo
  Costruisce l'immagine di produzione e accende sito e database in container suoi, senza internet
  e senza le chiavi del .env: produzione e staging non si toccano. Alla fine li toglie.
  Le altre prove (costi, picchi, database lontano) si lanciano da scripts/carico/carico.py.
#>
param([string]$Giocatori = '100,300,1000,3000,10000', [string]$Cpu = '0.5', [string]$Processi = '1', [switch]$Wifi)
$options = @('--giocatori', $Giocatori, '--cpu', $Cpu, '--processi', $Processi)
if ($Wifi) { $options += '--wifi' }
wsl --cd $Root -e ./.venv/bin/python scripts/carico/carico.py tutto @options
if ($LASTEXITCODE -ne 0) { throw 'prova non riuscita: per togliere i container, wsl ./.venv/bin/python scripts/carico/carico.py pulisci' }
