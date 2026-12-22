<#
.SYNOPSIS
  Prova o compila l'app Android, e controlla versione e firma del pacchetto.
.DESCRIPTION
  .\m2f app                 i test dell'app
  .\m2f app staging         l'app di prova; con -Installa la mette sul telefono collegato
  .\m2f app produzione      quella per Google Play: chiede la password della chiave
  Il caricamento su Google Play resta a mano.
.PARAMETER Installa
  Installa l'APK sul telefono collegato o sull'emulatore.
#>
param([string]$Cosa = 'test', [switch]$Installa)
if ($Cosa -notin 'test', 'staging', 'produzione') { throw 'test, staging o produzione?' }
$android = Join-Path $Root 'android'
$gradle = Get-Content (Join-Path $android 'app\build.gradle.kts') -Raw
$version = [regex]::Match($gradle, 'versionName\s*=\s*"([^"]+)"').Groups[1].Value
$number = [regex]::Match($gradle, 'versionCode\s*=\s*(\d+)').Groups[1].Value
Write-Host "  App $version (versionCode $number)"

if ($Cosa -eq 'test') {
    $config = Get-Content (Join-Path $HOME '.bubblewrap\config.json') -Raw | ConvertFrom-Json
    $env:JAVA_HOME = $config.jdkPath; $env:ANDROID_HOME = $config.androidSdkPath
    $log = Join-Path $Logs 'app-test.log'
    Push-Location $android
    try { cmd /c ".\gradlew.bat testProduzioneDebugUnitTest --no-daemon --console=plain > `"$log`" 2>&1" } finally { Pop-Location }
    $ok = $LASTEXITCODE -eq 0
    $sum = @{ tests = 0; failures = 0; errors = 0 }
    Get-ChildItem (Join-Path $android 'app\build\test-results\testProduzioneDebugUnitTest') -Filter *.xml -ErrorAction SilentlyContinue | ForEach-Object {
        $suite = ([xml](Get-Content $_.FullName -Raw -Encoding UTF8)).testsuite
        foreach ($key in @($sum.Keys)) { $sum[$key] += [int]$suite.$key }
    }
    if ($ok) { Write-Good "$($sum.tests) test dell'app passati"; return }
    Get-Content $log | Where-Object { $_ -match 'FAILED|^e: |What went wrong|error:' } | Select-Object -First 20 | ForEach-Object { Write-Host "      $_" }
    throw "test dell'app: $($sum.failures + $sum.errors) falliti. Il log: $log"
}

if ($Cosa -eq 'produzione') { Write-Note "Google Play rifiuta un versionCode già caricato: $number è nuovo?" }
& (Join-Path $android 'compila.ps1') -Ambiente $Cosa -Installa:$Installa
$config = Get-Content (Join-Path $HOME '.bubblewrap\config.json') -Raw | ConvertFrom-Json
$tools = Get-ChildItem (Join-Path $config.androidSdkPath 'build-tools') -Directory | Sort-Object { [version]$_.Name } | Select-Object -Last 1
$badge = & (Join-Path $tools.FullName 'aapt2.exe') dump badging (Join-Path $android "mull2five-$Cosa.apk") | Select-Object -First 1
if ($badge -notmatch "versionCode='$number' versionName='$([regex]::Escape($version))") { throw "il pacchetto non è la ${version}: $badge" }
Write-Good "il pacchetto è la $version ($number)"
if ($Cosa -eq 'produzione') { Write-Host '  Da caricare: android\mull2five-produzione.aab. Le note: android\play\scheda.md' }
