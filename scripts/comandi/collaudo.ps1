<#
.SYNOPSIS
  Il collaudo di tutto: ogni prova che c'è, e un report con cosa fallisce.
.DESCRIPTION
  .\m2f collaudo            tutto: server (SQLite e PostgreSQL, dati ostili compresi), migrazioni,
                            sito, prove nel browser di ogni pagina, ruolo e lingua
  .\m2f collaudo -Veloce    senza PostgreSQL
  .\m2f collaudo -App       anche i test dell'app Android
  .\m2f collaudo -Online    guarda anche staging e sito vero, in sola lettura
  Va avanti anche se qualcosa fallisce. Il report va in reports\ (che non finisce su GitHub).
  Prima di pubblicare basta "m2f test"; questo serve prima di un'apertura, dopo un lavoro
  grosso, o una volta ogni tanto. Guida: docs\collaudo.md.
#>
param([switch]$Veloce, [switch]$App, [switch]$Online)

$front = Join-Path $Root 'frontend'
$out = Join-Path $Logs 'collaudo'
New-Item -ItemType Directory -Force $out | Out-Null
# Gli esiti di prima non devono sembrare di oggi.
Get-ChildItem $out -File | Where-Object { $_.Extension -in '.xml', '.json', '.log', '.err' } | Remove-Item
$inWsl = (wsl wslpath -a ($out -replace '\\', '/')).Trim()

function Start-Part([string]$Name, [string]$Program, [string]$Arguments, [string]$Folder = $Root) {
    $log = Join-Path $out "$Name.log"
    $process = Start-Process $Program $Arguments -WorkingDirectory $Folder -NoNewWindow -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    $null = $process.Handle
    [pscustomobject]@{ Name = $Name; Process = $process }
}
$results = @()
function Wait-Parts($Parts) {
    foreach ($part in $Parts) {
        $part.Process.WaitForExit()
        $seconds = [int]($part.Process.ExitTime - $part.Process.StartTime).TotalSeconds
        if ($part.Process.ExitCode -eq 0) { Write-Good "$($part.Name) (${seconds}s)" } else { Write-Bad "$($part.Name) (${seconds}s)" }
        $script:results += [pscustomobject]@{ name = $part.Name; seconds = $seconds; code = $part.Process.ExitCode }
    }
}

$clock = [Diagnostics.Stopwatch]::StartNew()
# Prima quello che usa il processore, poi il browser: insieme si rallentano, e una prova lenta sembra rotta.
Wait-Parts @(
    Start-Part 'ruff' 'wsl' "--cd `"$Root`" ./.venv/bin/ruff check backend tests migrations scripts"
    Start-Part 'eslint' 'cmd' '/c npm run -s lint' $front
    Start-Part 'sito' 'cmd' "/c npx vitest run --reporter=json --outputFile=`"$out\sito.json`" --coverage --coverage.reporter=json-summary --coverage.reportsDirectory=`"$out\copertura`"" $front
    Start-Part 'server-sqlite' 'wsl' "--cd `"$Root`" env REPORT=`"$inWsl`" bash scripts/comandi/suite.sh sqlite"
)
$skipped = @()
if ($Veloce) { $skipped += 'PostgreSQL (-Veloce)' } else {
    cmd /c 'wsl -e docker info >NUL 2>&1'
    if ($LASTEXITCODE -eq 0) { Wait-Parts @(Start-Part 'server-postgres' 'wsl' "--cd `"$Root`" env REPORT=`"$inWsl`" bash scripts/comandi/suite.sh postgres") }
    else { $skipped += 'PostgreSQL (Docker è spento)' }
}
if ((Test-Port 8010) -or (Test-Port 5181)) { $skipped += 'browser (porta 8010 o 5181 occupata)' }
else { $env:SUITE_OUT = $out; Wait-Parts @(Start-Part 'browser' 'cmd' '/c npx playwright test -c playwright.suite.config.js' $front); $env:SUITE_OUT = $null }
if (Test-Port 8000) { $skipped += 'browser, prove della CI (porta 8000 occupata: .\m2f ferma)' }
else {
    $env:E2E_PORT = '5180'; $env:PLAYWRIGHT_JSON_OUTPUT_NAME = "$out\e2e.json"
    Wait-Parts @(Start-Part 'e2e' 'cmd' '/c npx playwright test --reporter=json' $front)
    $env:E2E_PORT = $null; $env:PLAYWRIGHT_JSON_OUTPUT_NAME = $null
}
if ($App) { Wait-Parts @(Start-Part 'app' 'powershell' "-NoProfile -File `"$Root\m2f.ps1`" app test") } else { $skipped += 'app Android (serve -App)' }
# Lo staging gratuito dorme: la prima visita lo sveglia e può volerci un minuto.
if ($Online) { curl.exe -s -m 90 -o NUL "$($Sites['staging'])/health"; Wait-Parts @(Start-Part 'online' 'powershell' "-NoProfile -File `"$Root\m2f.ps1`" sito") } else { $skipped += 'siti online (serve -Online)' }

@{ parts = $results; skipped = $skipped; minutes = [math]::Round($clock.Elapsed.TotalMinutes, 1); commit = "$(Invoke-Git log -1 --format=%h)"; changed = @(Invoke-Git status --short).Count } |
    ConvertTo-Json -Depth 4 | Out-File "$out\giro.json" -Encoding utf8
$report = Join-Path $Root "reports\collaudo-$(Get-Date -Format yyyy-MM-dd-HHmm).md"
New-Item -ItemType Directory -Force (Split-Path $report) | Out-Null
node (Join-Path $PSScriptRoot 'collaudo-report.mjs') $out $report
$bad = @($results | Where-Object code -ne 0)
if ($bad) { throw "qualcosa non va in: $($bad.name -join ', '). Il report: $report" }
Write-Host ("`n  TUTTO VERDE in {0:n1} minuti. Il report: {1}" -f $clock.Elapsed.TotalMinutes, $report) -ForegroundColor Green
