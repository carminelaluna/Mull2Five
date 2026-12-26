<#
.SYNOPSIS
  Il menu guidato: si sceglie un numero, fa le domande che servono e lancia il comando.
.DESCRIPTION
  Si apre con .\m2f senza parametri. Prima di partire mostra il comando scelto, così la
  volta dopo si può scrivere direttamente. Invio a vuoto torna indietro.
.PARAMETER Solo
  commit o pubblica: fa solo le domande di quel comando, senza menu.
#>
param([string]$Solo)

# Il numero scelto; 0, o niente, vuol dire tornare indietro.
function Read-Choice([string]$Title, [string[]]$Options, [string]$Back = 'Indietro') {
    Write-Host "`n  $Title" -ForegroundColor Cyan
    $number = 0
    foreach ($option in $Options) {
        if ($option.StartsWith('#')) { Write-Host "`n  $($option.Substring(1))" -ForegroundColor DarkGray; continue }
        $number++
        Write-Host ('   {0,2}  {1}' -f $number, $option)
    }
    Write-Host ('   {0,2}  {1}' -f 0, $Back)
    while ($true) {
        $answer = "$(Read-Host '  Scegli')".Trim()
        if (-not $answer) { return 0 }
        if ($answer -match '^\d{1,2}$' -and [int]$answer -le $number) { return [int]$answer }
        Write-Note "un numero da 0 a $number"
    }
}

# Le parole da aggiungere al comando per salvare, o $null se ci si ripensa.
function Read-Commit {
    $changed = @(Invoke-Git diff --name-only HEAD); $new = @(Get-NewFiles)
    if (-not $changed -and -not $new) { Write-Note 'non c''è niente da salvare'; return $null }
    Write-Host "`n  Da salvare: $($changed.Count) file cambiati, $($new.Count) nuovi"
    $changed | Select-Object -First 12 | ForEach-Object { Write-Host "      $_" }
    $new | Select-Object -First 12 | ForEach-Object { Write-Host "      $_ (nuovo)" }
    $extra = @()
    if ($new) {
        switch (Read-Choice 'E i file nuovi?' 'Includili', 'Lasciali fuori' -Back 'Annulla') {
            1 { $extra = @('-Nuovi') }
            2 { $extra = @('-SenzaNuovi') }
            default { return $null }
        }
    }
    $message = "$(Read-Host '  Cosa cambia, in una riga')".Trim()
    if (-not $message) { return $null }
    return @($message) + $extra
}

function Read-Publish {
    $where = switch (Read-Choice 'Dove?' 'Sullo staging, per provarlo', 'In produzione, sul sito vero: quello che è già sullo staging', 'Tutto: staging e poi, se è verde, produzione') {
        1 { 'staging' }
        2 { 'produzione' }
        3 { 'tutto' }
        default { return $null }
    }
    if ($where -eq 'produzione' -or -not (@(Invoke-Git diff --name-only HEAD) + @(Get-NewFiles))) { return @('pubblica', $where) }
    switch (Read-Choice 'Ci sono modifiche non salvate.' 'Salvale adesso, e pubblica anche quelle', 'Pubblica solo quello che è già salvato' -Back 'Annulla') {
        1 { $save = Read-Commit; if ($save) { return @('pubblica', $where) + $save } }
        2 { return @('pubblica', $where) }
    }
    return $null
}

# Mostra il comando com'è da scrivere a mano, e lo lancia.
function Invoke-Words([string[]]$Words) {
    $shown = $Words | ForEach-Object { if ($_ -match '[^\w./:\\-]') { "'" + ($_ -replace "'", "''") + "'" } else { $_ } }
    Write-Host "`n  > .\m2f $($shown -join ' ')`n" -ForegroundColor DarkGray
    & (Join-Path $Root 'm2f.ps1') @Words
    $script:last = $LASTEXITCODE
}

$script:last = 0
if ($Solo) {
    $words = switch ($Solo) {
        'commit' { $save = Read-Commit; if ($save) { @('commit') + $save } }
        'pubblica' { Read-Publish }
        default { throw 'il menu di un comando solo c''è per commit e pubblica' }
    }
    if (-not $words) { Write-Host '  Niente di fatto.'; return }
    Invoke-Words $words
    if ($script:last) { throw 'non è andato a buon fine: il motivo è qui sopra' }
    return
}

while ($true) {
    $choice = Read-Choice 'Cosa vuoi fare?' @(
        '#OGNI GIORNO'
        'Vedere a che punto siamo'
        'Controllare che sia tutto verde'
        'Salvare le modifiche, senza pubblicare'
        'Pubblicare'
        'Vedere quali pagine toccano le modifiche'
        '#IL SITO ONLINE'
        'Controllare che risponda'
        'Vedere le CI, e perché una è rossa'
        'Misurare la velocità'
        'Backup del database'
        '#SUL PC'
        'Avviare o fermare il sito in locale'
        'Database: migrazioni'
        'Librerie Python da aggiornare'
        'App Android'
    ) -Back 'Esci'
    $words = $null
    switch ($choice) {
        0 { return }
        1 { $words = 'stato' }
        2 {
            switch (Read-Choice 'Quali controlli?' 'Tutti, prima di pubblicare (circa 7 minuti)', 'Veloci, senza PostgreSQL e senza browser (circa 2 minuti)', 'Solo un file di test', 'Il collaudo di tutto, con il report (circa 25 minuti)', 'Quante persone insieme regge il sito, su una copia (circa 12 minuti)') {
                1 { $words = 'test' }
                2 { $words = 'test', '-Veloce' }
                3 { $file = "$(Read-Host '  Quale file (per esempio tests/test_payments.py)')".Trim().Trim('"'); if ($file) { $words = 'test', $file } }
                4 { $words = 'collaudo' }
                5 { $words = 'carico' }
            }
        }
        3 { $save = Read-Commit; if ($save) { $words = @('commit') + $save } }
        4 { $words = Read-Publish }
        5 {
            switch (Read-Choice 'Quali modifiche?' 'Quelle non ancora salvate', 'Tutte quelle non ancora in produzione') {
                1 { $words = 'tocca' }
                2 { $words = 'tocca', 'origin/main' }
            }
        }
        6 {
            switch (Read-Choice 'Quale sito?' 'Tutti e due', 'Staging', 'Produzione') {
                1 { $words = 'sito' }
                2 { $words = 'sito', 'staging' }
                3 { $words = 'sito', 'produzione' }
            }
        }
        7 {
            switch (Read-Choice 'La CI' 'Vedere le ultime', 'Rilanciare quella rossa: se era caduta la rete, non il codice') {
                1 { $words = 'ci' }
                2 { $words = 'ci', '-Rilancia' }
            }
        }
        8 {
            switch (Read-Choice 'Di quale sito?' 'Produzione', 'Staging', 'Quello avviato sul PC') {
                1 { $words = 'velocita' }
                2 { $words = 'velocita', 'staging' }
                3 { $words = 'velocita', 'locale' }
            }
        }
        9 {
            switch (Read-Choice 'Backup' 'Vedere gli ultimi', 'Farne uno adesso (qualche minuto)') {
                1 { $words = 'backup' }
                2 { $words = 'backup', '-Adesso' }
            }
        }
        10 {
            switch (Read-Choice 'Il sito in locale' 'Avviarlo', 'Riavviarlo, dopo una modifica al backend', 'Avviarlo con un database di prova', 'Fermarlo') {
                1 { $words = 'avvia' }
                2 { $words = 'avvia', '-Riavvia' }
                3 { $words = 'avvia', '-Vuoto' }
                4 { $words = 'ferma' }
            }
        }
        11 {
            switch (Read-Choice 'Database' 'Vedere cosa cambia rispetto al sito vero', 'Scrivere una migrazione nuova') {
                1 { $words = 'migrazione' }
                2 { $title = "$(Read-Host '  Cosa cambia, in poche parole')".Trim(); if ($title) { $words = 'migrazione', $title } }
            }
        }
        12 {
            switch (Read-Choice 'Librerie Python' 'Vedere quali sono da aggiornare', 'Aggiornarle') {
                1 { $words = 'librerie' }
                2 { $words = 'librerie', '-Applica' }
            }
        }
        13 {
            switch (Read-Choice 'App Android' 'Lanciare i test', 'Compilare quella di prova', 'Compilare quella di prova e metterla sul telefono collegato', 'Compilare quella per Google Play (chiede la password della chiave)') {
                1 { $words = 'app' }
                2 { $words = 'app', 'staging' }
                3 { $words = 'app', 'staging', '-Installa' }
                4 { $words = 'app', 'produzione' }
            }
        }
    }
    if ($words) {
        Invoke-Words $words
        $null = Read-Host "`n  Invio per tornare al menu"
    }
}
