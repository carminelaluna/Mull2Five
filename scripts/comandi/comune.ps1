# comune.ps1 — I pezzi che usano più comandi. Lo carica m2f.ps1, non si lancia da solo.

$Root = Split-Path (Split-Path $PSScriptRoot)
$Sites = @{ staging = 'https://mull2five-staging.onrender.com'; produzione = 'https://mull2five.it' }
$Branches = @{ staging = 'develop'; produzione = 'main' }
$Logs = Join-Path $env:TEMP 'm2f'
New-Item -ItemType Directory -Force $Logs | Out-Null

function Write-Good([string]$Text) { Write-Host "  ok  $Text" -ForegroundColor Green }
function Write-Bad([string]$Text) { Write-Host "  NO  $Text" -ForegroundColor Red }
function Write-Note([string]$Text) { Write-Host "  !   $Text" -ForegroundColor Yellow }

# git con gli accenti giusti; un errore ferma tutto. Scrive gli avvisi su stderr: conta l'esito.
function Invoke-Git {
    $ErrorActionPreference = 'Continue'
    $out = & git -c core.quotepath=off -c core.safecrlf=false @args
    if ($LASTEXITCODE -ne 0) { throw "git $($args -join ' ') non è riuscito" }
    $out
}

# I file che git non conosce ancora, senza la cartella dei mockup che resta sempre fuori.
function Get-NewFiles([string[]]$Where = '.') {
    Invoke-Git ls-files --others --exclude-standard '--' @Where | Where-Object { $_ -notlike 'mockup di esempio/*' }
}

function Confirm-Yes([string]$Question, [bool]$Already) {
    if ($Already) { return }
    if ((Read-Host "$Question Scrivi si") -notmatch '^s[iì]$') { throw 'Non confermato: non ho pubblicato niente.' }
}

function Test-Port([int]$Port) {
    $client = New-Object Net.Sockets.TcpClient
    try { $client.ConnectAsync('127.0.0.1', $Port).Wait(400) -and $client.Connected } catch { $false } finally { $client.Dispose() }
}

function Get-Health([string]$Where) {
    try { Invoke-RestMethod "$($Sites[$Where])/health" -TimeoutSec 15 } catch { $null }
}

# Solo i lavori partiti dal push: su main girano anche quelli a orario, con lo stesso commit.
function Get-Runs([string]$Branch, [string]$Sha) {
    $json = gh run list --branch $Branch --commit $Sha --json databaseId,name,status,conclusion,event
    if ($LASTEXITCODE -ne 0 -or -not $json) { return @() }
    @(($json | ConvertFrom-Json) | Where-Object { $_.event -eq 'push' })
}

function Show-RunErrors([string]$Id) {
    $ErrorActionPreference = 'Continue'
    $lines = gh run view $Id --log-failed | ForEach-Object { ($_ -split "`t")[-1] -replace '^\S+Z ', '' -replace '\x1b\[[\d;]*m', '' }
    $found = @($lines | Where-Object { $_ -cmatch '^(FAILED|ERROR|E  )|Error:|##\[error\]| FAIL |✘|Found \d+ error' })
    if (-not $found) { $found = @($lines | Select-Object -Last 15) }
    $found | Select-Object -Unique -First 25 | ForEach-Object { Write-Host "      $($_.Substring(0, [Math]::Min(180, $_.Length)))" }
    Write-Host "      Tutto il log: gh run view $Id --log-failed"
}

# Aspetta che la CI sia verde e che il sito risponda con quel commit, due volte di fila:
# mentre Render cambia versione rispondono un po' l'una e un po' l'altra.
function Wait-Published([string]$Where, [string]$Sha) {
    $short = $Sha.Substring(0, 7); $clock = [Diagnostics.Stopwatch]::StartNew(); $seen = 0; $last = ''
    Write-Host "  Aspetto la CI e $Where su $short (di solito 10-12 minuti)."
    while ($clock.Elapsed.TotalMinutes -lt 30) {
        $runs = @(Get-Runs $Branches[$Where] $Sha)
        $broken = $runs | Where-Object { $_.status -eq 'completed' -and $_.conclusion -notin 'success', 'skipped', 'neutral' } | Select-Object -First 1
        if ($broken) {
            Write-Bad "$($broken.name): $($broken.conclusion)"
            Show-RunErrors $broken.databaseId
            throw "la CI di $short non è verde"
        }
        $green = [bool]($runs | Where-Object { $_.name -eq 'CI' -and $_.conclusion -eq 'success' }) -and -not ($runs | Where-Object { $_.status -ne 'completed' })
        $health = Get-Health $Where
        $live = $health -and $health.commit -and $Sha.StartsWith($health.commit)
        $seen = if ($live) { $seen + 1 } else { 0 }
        $now = 'CI {0}, sul sito {1}' -f $(if ($green) { 'verde' } else { 'in corso' }), $(if ($health) { $health.commit } else { 'nessuna risposta' })
        if ($now -ne $last) { Write-Host ('  {0,5:n1} min  {1}' -f $clock.Elapsed.TotalMinutes, $now); $last = $now }
        if ($green -and $seen -ge 2) { return }
        Start-Sleep -Seconds 15
    }
    throw "dopo 30 minuti $Where non è ancora su $short. Vedi docs\comandi.md, 'Il deploy non arriva'"
}

# Solo letture: stato, tutte le pagine, le API pubbliche.
function Test-Site([string]$Where) {
    $base = $Sites[$Where]; $health = Get-Health $Where
    if (-not $health) { throw "$Where non risponde: docs\comandi.md, sezione 3" }
    $bad = @()
    if ($health.status -ne 'ok') { $bad += "stato $($health.status), database $($health.database)" }
    if ($health.schema.indietro) { $bad += "schema indietro: $($health.schema.applicata) invece di $($health.schema.attesa)" }
    $paths = @('') + @(Get-ChildItem (Join-Path $Root 'frontend') -Filter *.html | Where-Object Name -ne 'index.html' | ForEach-Object Name)
    $paths += 'api/games', 'api/tournaments?limit=1', 'api/decklists/meta?days=30', 'sw.js', 'sitemap.xml'
    $slow = 0; $slowest = ''
    foreach ($path in $paths) {
        $code, $time = (curl.exe -s -m 20 -o NUL -w '%{http_code} %{time_total}' "$base/$path") -split ' '
        if ($code -ne '200') { $bad += "/$path risponde $code" }
        $seconds = [double]::Parse($time, [Globalization.CultureInfo]::InvariantCulture)
        if ($seconds -gt $slow) { $slow = $seconds; $slowest = "/$path" }
    }
    if ($bad) { $bad | ForEach-Object { Write-Bad $_ }; throw "$Where ha $($bad.Count) problemi" }
    Write-Good ('{0}: {1}, schema {2}, {3} indirizzi a posto, il più lento {4} in {5:n1}s' -f $Where, $health.commit, $health.schema.applicata, $paths.Count, $slowest, $slow)
}
