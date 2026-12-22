<#
.SYNOPSIS
  I controlli prima di pubblicare, tutti insieme; oppure solo i test che gli dici.
.DESCRIPTION
  .\m2f test                          tutto: ruff, ESLint, test del server su SQLite e
                                      PostgreSQL, migrazioni, test del sito, build, prove
                                      nel browser
  .\m2f test -Veloce                  senza PostgreSQL e senza prove nel browser
  .\m2f test tests/test_x.py          solo quello; vale anche per frontend/tests/x.test.js
  Mentre gira non si toccano i file: se succede lo dice, e il risultato non vale.
.PARAMETER Veloce
  Salta PostgreSQL e le prove nel browser. Per il commit di mezzo, non per pubblicare.
#>
param([switch]$Veloce, [Parameter(ValueFromRemainingArguments)][string[]]$File)

$front = Join-Path $Root 'frontend'

if ($File) {
    $ErrorActionPreference = 'Continue'
    $File = $File | ForEach-Object { $_ -replace '\\', '/' }
    $site = @($File | Where-Object { $_ -match '\.test\.js' } | ForEach-Object { $_ -replace '^frontend/', '' })
    $server = @($File | Where-Object { $_ -notmatch '\.test\.js' })
    $failed = $false
    if ($server) { wsl --cd $Root -e ./.venv/bin/python -m pytest -q --tb=short @server | Select-Object -Last 40; $failed = $LASTEXITCODE -ne 0 }
    if ($site) { Push-Location $front; npx vitest run @site | Select-Object -Last 40; $failed = $failed -or $LASTEXITCODE -ne 0; Pop-Location }
    if ($failed) { throw 'test falliti' }
    return
}

function Get-Fingerprint { (@(Invoke-Git status --short) + @(Invoke-Git diff HEAD) | Out-String).GetHashCode() }
function Start-Check([string]$Name, [string]$Program, [string]$Arguments, [string]$Folder = $Root) {
    $log = Join-Path $Logs (($Name -replace '\W+', '-') + '.log')
    $process = Start-Process $Program $Arguments -WorkingDirectory $Folder -NoNewWindow -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    $null = $process.Handle   # senza, Windows PowerShell perde il codice d'uscita
    [pscustomobject]@{ Name = $Name; Process = $process; Log = $log }
}
function Wait-Checks($Checks) {
    foreach ($check in $Checks) {
        $check.Process.WaitForExit()
        $seconds = [int]($check.Process.ExitTime - $check.Process.StartTime).TotalSeconds
        $lines = @(Get-Content $check.Log, "$($check.Log).err" -Encoding UTF8 | ForEach-Object { $_ -replace '\x1b\[[\d;]*[A-Za-z]', '' } | Where-Object { $_.Trim() })
        if ($check.Process.ExitCode -eq 0) {
            $summary = $lines | Where-Object { $_ -match '\d+ (passed|passati)' } | Select-Object -Last 1
            Write-Good "$($check.Name) (${seconds}s) $(if ($summary) { $summary.Trim() })"
        } else {
            $script:failures += $check.Name
            Write-Bad "$($check.Name) (${seconds}s)"
            $lines | Select-Object -Last 30 | ForEach-Object { Write-Host "      $($_.Substring(0, [Math]::Min(180, $_.Length)))" }
            Write-Host "      Tutto il log: $($check.Log)"
        }
    }
}

$script:failures = @(); $skipped = @(); $before = Get-Fingerprint; $clock = [Diagnostics.Stopwatch]::StartNew()
Wait-Checks @(
    Start-Check 'ruff' 'wsl' "--cd `"$Root`" ./.venv/bin/ruff check backend tests migrations scripts"
    Start-Check 'ESLint' 'cmd' '/c npm run -s lint' $front
    Start-Check 'test del sito' 'cmd' '/c npx vitest run' $front
    Start-Check 'build' 'cmd' "/c npx vite build --emptyOutDir --outDir `"$(Join-Path $Logs 'dist')`"" $front
    Start-Check 'server su SQLite' 'wsl' "--cd `"$Root`" bash scripts/comandi/suite.sh sqlite"
)
if ($Veloce) { $skipped += 'PostgreSQL', 'prove nel browser' } else {
    # Docker si cerca dentro WSL, dove gira la suite.
    cmd /c 'wsl -e docker info >NUL 2>&1'
    if ($LASTEXITCODE -eq 0) { Wait-Checks @(Start-Check 'server su PostgreSQL' 'wsl' "--cd `"$Root`" bash scripts/comandi/suite.sh postgres") }
    else { $skipped += 'PostgreSQL (Docker è spento)' }
    # Se la 8000 è occupata Playwright userebbe quell'API, con il suo database.
    if (Test-Port 8000) { $skipped += 'prove nel browser (la porta 8000 è occupata: .\m2f ferma)' }
    else { $env:E2E_PORT = '5180'; Wait-Checks @(Start-Check 'prove nel browser' 'cmd' '/c npx playwright test --reporter=line' $front); $env:E2E_PORT = $null }
}
if ((Get-Fingerprint) -ne $before) { $script:failures += 'file cambiati mentre girava: da rifare' ; Write-Bad 'dei file sono cambiati mentre girava: il risultato non vale' }
$skipped | ForEach-Object { Write-Note "saltato: $_" }
if ($script:failures) { throw "non è verde: $($script:failures -join ', ')" }
Write-Host ("`n  VERDE in {0:n1} minuti{1}" -f $clock.Elapsed.TotalMinutes, $(if ($skipped) { ', ma non è tutto: vedi i saltati' })) -ForegroundColor Green
