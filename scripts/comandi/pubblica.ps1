<#
.SYNOPSIS
  Pubblica su staging, in produzione o su tutti e due, e aspetta che sia davvero online.
.DESCRIPTION
  .\m2f pubblica staging                     manda develop, aspetta CI e staging, lo controlla
  .\m2f pubblica produzione                  porta su main quello che è già sullo staging
  .\m2f pubblica tutto                       prima l'uno e poi, se è verde, l'altra
  .\m2f pubblica staging "Cosa cambia"       fa anche il commit, con le regole di "m2f commit"
  In produzione va solo un commit con la CI verde e già provato sullo staging, mai con la
  forza. Prima chiede conferma.
.PARAMETER Dove
  staging, produzione o tutto.
.PARAMETER Messaggio
  Se c'è, prima salva le modifiche in un commit.
.PARAMETER Nuovi
  Nel commit include i file nuovi.
.PARAMETER SenzaNuovi
  Dal commit lascia fuori i file nuovi.
.PARAMETER Si
  Non chiede conferma. Un agente la usa solo dopo l'ok dell'utente.
#>
param([string]$Dove, [string]$Messaggio, [switch]$Nuovi, [switch]$SenzaNuovi, [switch]$Si)

if ($Dove -notin 'staging', 'produzione', 'tutto') { throw 'dove? .\m2f pubblica staging, produzione o tutto' }
if ($Messaggio -and $Dove -eq 'produzione') { throw 'un commit nuovo passa prima dallo staging: .\m2f pubblica tutto "Cosa cambia"' }
if ((Invoke-Git branch --show-current) -ne 'develop') { throw 'si pubblica da develop, e questo è un altro ramo' }
if ($Messaggio) { & (Join-Path $PSScriptRoot 'commit.ps1') -Messaggio $Messaggio -Nuovi:$Nuovi -SenzaNuovi:$SenzaNuovi }
Invoke-Git fetch -q origin

function Show-Commits([string]$Title, [string]$Range) {
    $commits = @(Invoke-Git log --oneline $Range)
    Write-Host "`n  $Title"
    if ($commits) { $commits | ForEach-Object { Write-Host "      $_" } } else { Write-Host '      niente di nuovo: controllo soltanto' }
}

if ($Dove -ne 'produzione') {
    if (@(Invoke-Git log --oneline develop..origin/develop)) { throw 'su GitHub develop è più avanti di qui: prima git pull --ff-only' }
    if (@(Invoke-Git diff --name-only HEAD)) { Write-Note 'ci sono modifiche non salvate: non vengono pubblicate' }
    Show-Commits 'Sullo staging:' 'origin/develop..develop'
    if ($Dove -eq 'tutto') { Show-Commits 'E poi in produzione, sul sito vero:' 'origin/main..develop' }
    Confirm-Yes 'Pubblico?' $Si
    $sha = Invoke-Git rev-parse develop
    Invoke-Git push -q origin "${sha}:refs/heads/develop"
    Wait-Published 'staging' $sha
    Test-Site 'staging'
}
if ($Dove -ne 'staging') {
    if ($Dove -eq 'produzione') {
        # origin/develop, non develop: solo quello che lo staging ha già.
        $sha = Invoke-Git rev-parse origin/develop
        Show-Commits 'In produzione, sul sito vero:' "origin/main..$sha"
        $ci = Get-Runs 'develop' $sha | Where-Object name -eq 'CI' | Select-Object -First 1
        if (-not $ci -or $ci.conclusion -ne 'success') { throw "la CI di $($sha.Substring(0, 7)) su develop non è verde: .\m2f ci" }
        $health = Get-Health 'staging'
        if (-not $health -or $health.status -ne 'ok' -or -not $sha.StartsWith([string]$health.commit)) { throw 'lo staging non ha ancora questo commit, o non sta bene: .\m2f sito staging' }
        Confirm-Yes 'Pubblico sul sito vero?' $Si
    }
    Invoke-Git fetch -q origin
    git merge-base --is-ancestor origin/main $sha
    if ($LASTEXITCODE -ne 0) { throw 'main ha commit che develop non ha: fermati e guarda' }
    Invoke-Git push -q origin "${sha}:refs/heads/main"
    Wait-Published 'produzione' $sha
    Test-Site 'produzione'
}
Write-Host "`n  PUBBLICATO: $($sha.Substring(0, 7))" -ForegroundColor Green
