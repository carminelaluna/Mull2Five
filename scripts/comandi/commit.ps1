<#
.SYNOPSIS
  Salva le modifiche in un commit su develop, senza pubblicare niente.
.DESCRIPTION
  .\m2f commit "Cosa cambia"
  Prende i file già seguiti da git. Davanti a un file nuovo si ferma e chiede: -Nuovi lo
  include, -SenzaNuovi lo lascia fuori. Si ferma anche se vede una chiave o l'email di
  qualcuno: il repository è pubblico.
.PARAMETER Messaggio
  La prima riga del commit.
.PARAMETER Dettagli
  Il resto del messaggio, se serve.
.PARAMETER Solo
  Solo questi file o cartelle, separati da virgola: quando altri stanno lavorando qui.
.PARAMETER Nuovi
  Include i file nuovi.
.PARAMETER SenzaNuovi
  Lascia fuori i file nuovi.
.PARAMETER Comunque
  Va avanti anche se il controllo su chiavi ed email ha trovato qualcosa. Prima si guarda cosa.
#>
param([string]$Messaggio, [string]$Dettagli, [string]$Solo, [switch]$Nuovi, [switch]$SenzaNuovi, [switch]$Comunque)

if (-not $Messaggio) { throw 'manca il messaggio: .\m2f commit "Cosa cambia"' }
if ((Invoke-Git branch --show-current) -ne 'develop') { throw 'si lavora su develop, e questo è un altro ramo' }
$where = @(if ($Solo) { $Solo -split ',' | ForEach-Object { $_.Trim() } } else { '.' })

$new = @(Get-NewFiles $where)
if ($new -and -not $Nuovi -and -not $SenzaNuovi) {
    $new | ForEach-Object { Write-Note "nuovo: $_" }
    throw 'ci sono file nuovi: rilancia con -Nuovi per includerli, o -SenzaNuovi per lasciarli fuori'
}
# Quello che era già pronto per un altro commit non deve finire in questo.
if (@(Invoke-Git diff --cached --name-only)) { throw 'ci sono già file pronti per un altro commit: guardali con git diff --cached --stat' }
$tracked = @(Invoke-Git diff --name-only '--' @where)
if ($tracked) { Invoke-Git add -u '--' @tracked }
if ($Nuovi -and $new) { Invoke-Git add '--' @new }
if (-not @(Invoke-Git diff --cached --name-only)) { throw 'non c''è niente da salvare' }

$secrets = 'sk_live_\w{8}|rk_live_\w{8}|whsec_\w{8}|GOCSPX-\w{8}|AIza[\w-]{30}|gh[pousr]_\w{30}|\b\d{8,10}:AA[\w-]{30}|-----BEGIN [A-Z ]*PRIVATE KEY'
$emails = '[\w.+-]+@(?!([\w-]+\.)*(example\.(com|org|net|it)|mull2five\.it|anthropic\.com|github\.com)\b)[\w-]+(\.[\w-]+)*\.(com|it|net|org|eu|io)\b'
# Si dice in che file, mai il valore: quello che esce qui può finire in una chat.
$file = ''
$suspect = @(foreach ($line in Invoke-Git diff --cached -U0) {
    if ($line -match '^\+\+\+ b/(.+)') { $file = $Matches[1] }
    elseif ($line -match '^\+' -and $line -cmatch $secrets) { "${file}: una chiave" }
    elseif ($line -match '^\+' -and $line -match $emails) { "${file}: un'email" }
})
if ($suspect -and -not $Comunque) {
    $suspect | Select-Object -Unique -First 12 | ForEach-Object { Write-Note $_ }
    Invoke-Git reset -q
    throw 'qui sembra esserci una chiave o l''email di qualcuno, e il repository è pubblico. Se è un falso allarme: -Comunque'
}

$text = if ($Dettagli) { "$Messaggio`n`n$Dettagli`n" } else { "$Messaggio`n" }
$note = Join-Path $Logs 'commit.txt'   # da file: PowerShell perde le virgolette passate a git
[IO.File]::WriteAllText($note, $text, (New-Object Text.UTF8Encoding $false))
Invoke-Git commit -q -F $note
Invoke-Git show --stat '--format=%h %s' HEAD | ForEach-Object { Write-Host "  $_" }
