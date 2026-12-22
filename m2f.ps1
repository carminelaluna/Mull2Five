<#
.SYNOPSIS
  Le operazioni di tutti i giorni, un comando per ognuna: .\m2f <comando>
.DESCRIPTION
  Senza niente apre il menu guidato; con un comando lo esegue e basta. "commit" e
  "pubblica" da soli fanno le loro domande. L'elenco: .\m2f aiuto.
  Ogni comando è un file in scripts\comandi: uno nuovo si aggiunge mettendo lì il
  suo .ps1. Guida: docs\script.md.
#>
$ErrorActionPreference = 'Stop'
$encoding = [Console]::OutputEncoding
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$folder = Join-Path $PSScriptRoot 'scripts\comandi'
$words = @($args | ForEach-Object { $_ })
# Il menu solo per chi è davanti alla tastiera: a un agente o a uno script resta l'elenco.
$someone = [Environment]::UserInteractive -and -not [Console]::IsInputRedirected
if (-not $words.Count) { $words = @(if ($someone) { 'menu' } else { 'aiuto' }) }
elseif ($someone -and $words.Count -eq 1 -and $words[0] -in 'commit', 'pubblica') { $words = @('menu') + $words }
$name = [string]$words[0]
$rest = @($words | Select-Object -Skip 1)
$commands = @(Get-ChildItem $folder -Filter *.ps1 | Where-Object { $_.BaseName -ne 'comune' })

if ($name -in 'aiuto', 'help', '-h', '--help', '?') {
    if ($rest.Count) { Get-Help (Join-Path $folder "$($rest[0]).ps1") -Detailed; exit 0 }
    Write-Host "`n  .\m2f            il menu guidato`n  .\m2f <comando>  lo esegue; le opzioni: .\m2f aiuto <comando>`n"
    foreach ($c in $commands) { Write-Host ('  {0,-12} {1}' -f $c.BaseName, ((Get-Help $c.FullName).Synopsis -replace '\s+', ' ').Trim()) }
    Write-Host "`n  Guida: docs\script.md`n"
    exit 0
}
$file = ($commands | Where-Object { $_.BaseName -eq $name }).FullName
if (-not $file) { Write-Host "Non conosco '$name'. I comandi: $($commands.BaseName -join ', ')" -ForegroundColor Red; exit 2 }

# Le opzioni si leggono qui, così valgono uguali da PowerShell e da "powershell -File".
$known = (Get-Command $file).Parameters
$named = @{}; $plain = @()
for ($i = 0; $i -lt $rest.Count; $i++) {
    $word = [string]$rest[$i]
    if ($word -notmatch '^--?([A-Za-z]\w*)$') { $plain += $word; continue }
    $key = $known.Keys | Where-Object { $_ -eq $Matches[1] }
    if (-not $key) { Write-Host "'$name' non ha l'opzione $word. Prova: .\m2f aiuto $name" -ForegroundColor Red; exit 2 }
    if ($known[$key].SwitchParameter) { $named[$key] = $true } else { $i++; $named[$key] = $rest[$i] }
}

$code = 0
Push-Location $PSScriptRoot
try {
    . (Join-Path $folder 'comune.ps1')
    & $file @named @plain
} catch {
    Write-Host "`nFERMO: $($_.Exception.Message)" -ForegroundColor Red
    $code = 1
} finally {
    Pop-Location
    [Console]::OutputEncoding = $encoding
}
exit $code
