# L'app Android

Un'**app nativa** in Kotlin e Jetpack Compose, che parla con la stessa API del
sito (`/api`). Dal 25/11/2026: la prima versione del 24/11 era il sito dentro
Chrome (TWA, con Bubblewrap), ma "è praticamente una pagina web", e l'utente ha
scelto l'app nativa.

I comandi sono per **PowerShell**, dalla cartella del progetto:

```powershell
cd "C:\Users\Zero\Documents\Project\Tournament Organizer"
```

**Niente chiavi né password qui**: il repository è pubblico. La chiave di
caricamento sta fuori dal progetto, la sua password nel password manager.

---

## Cosa fa

È il lato del **giocatore**, tutto dentro l'app (dal 25/11/2026 nessuna voce
rimanda al sito, tranne privacy e termini), in quattro schede:

- **Eventi** — la ricerca dei tornei, come `index.html`: per nome, periodo
  (da oggi a un anno), dal vivo od online, **vicino a me** con la distanza
  (la posizione la chiede il telefono, solo approssimativa), tipo di evento,
  formato e livello (REL), e i **conclusi**. Con il calendario vuoto e nessun
  filtro mostra gli ultimi tre giocati (dalla 2.2.2), come la home del sito. La pagina del torneo ha le
  informazioni, "Condividi", il calendario, la mappa, i collegamenti alla
  **manifestazione**, al **negozio** e al **circuito**, "Classifica e
  risultati" da quando è partito, e **l'iscrizione**: Wizards Account o nome
  in gioco se il gioco li vuole, le domande dell'organizzatore, il biglietto se il
  torneo ne vende oltre alla quota (dalla 2.2.9), il codice
  sconto e il modo di pagare. Se le domande o i biglietti non si caricano il modulo non si
  apre e lo dice (dalla 2.2.3), così nessuno si iscrive senza rispondere. Il pagamento online apre Stripe o PayPal in una
  scheda di Chrome dentro l'app; tornati, la pagina si ricarica da sola.
- **Scopri** — i **negozi** (cerca, vicino a me, Premium) con la loro pagina:
  sedi, tornei in programma e giocati; i **circuiti** con regole, classifica e
  tappe; il **Metagame**, cioè l'archivio delle liste (`decklists.html`; la
  scheda si chiamava "Liste" fino al 30/11/2026): filtri per formato (senza
  Sealed e Draft), piazzamento, periodo, archetipo e carta, il metagame del
  periodo con le carte più giocate da **toccare per vederle**
  (`ui/DeckView.kt`; l'immagine la scarica l'app da Scryfall con
  un User-Agent suo, perché quello di OkHttp Scryfall lo rifiuta con un 400,
  e resta sul telefono, fino a 50 MB, così una lista già vista non si riscarica
  nemmeno dopo un riavvio),
  la **matrice dei matchup**, e la lista aperta, con le immagini delle carte o
  in testo (toccandone una la si vede grande, con "Apri su Scryfall"), da copiare, salvare fra le
  proprie o seguire fino ai risultati. Il **nome del giocatore**, in verde se ha
  un account, apre il suo profilo pubblico (`PlayerScreen`, la stessa
  schermata delle proprie statistiche).
- **Iscrizioni** — i tornei a cui si è iscritti, da giocare e conclusi. Dentro
  ognuno, **il torneo dal vivo**: biglietto e quota ("Paga", o "Non pago: libera il posto"
  per chi aveva scelto di pagare online), check-in, lista (fra quelle salvate,
  incollata o da file; quella consegnata si rilegge per ogni segmento),
  Wizards Account negli eventi ufficiali e nome in gioco online, il turno con
  tavolo e avversario, quante partite mancano e tutti gli abbinamenti del turno, il risultato da
  mandare, confermare o contestare, «Chiama il judge» (dalla 2.2.9), la classifica, i risultati pubblici, e
  "Ritirati" o "Annulla l'iscrizione". Ai tavoli da tre e da quattro di Commander (dalla 2.2.9)
  ci sono tutti i nomi in ordine di posto, e al posto del punteggio si dice chi ha vinto, o che è patta. **Mentre
  si gioca il tavolo è in cima** (dalla 2.2.10): sopra ci sono solo il nome del torneo, la posizione, il turno e il
  conto alla rovescia, che comprende il tempo in più dato dal judge. Data, luogo e quota si leggono più in
  basso o nella pagina del torneo. La schermata si aggiorna ogni 30 secondi. Chi è nello staff di un torneo trova in
  cima **Tornei da gestire**: vedi "Gestire un torneo".
- **Profilo** — accesso con password o con Google, registrazione, password
  dimenticata, uscita, la **lingua** (dal 30/11/2026: come il telefono o una
  delle cinque del sito, `data/AppLanguage.kt`; da Android 13 è la lingua
  dell'app di sistema, prima la ricorda l'app e si riapre), e poi:
  - **Statistiche e storico**: quello che mostra `player.html` di sé, con il
    record per formato e per archetipo e i tornei giocati. Solo sul proprio,
    **Il tuo Elo** (dalla 2.2.9);
  - **Le mie liste**: l'editor, con la ricerca delle carte, il controllo di
    legalità, "Carica da file" e "Manda a un torneo" a cui si è iscritti;
  - **Segnalazioni**: all'organizzatore di un torneo o al sito, con la
    conversazione, chiudi e riapri;
  - **Account e privacy**: Google collegato o da collegare (anche da qui, con
    lo stesso giro PKCE dell'accesso: `POST /api/auth/google/app/link` dà un
    biglietto, la scheda di Chrome lo porta a Google, il ritorno passa da
    `/api/auth/google/app/link/finish`), **Cambia password** con quella di
    adesso e **Cambia email** col link di conferma alla casella nuova (dal
    01/12/2026, come sul sito: `docs/pubblico.md`), e per chi non ha una
    password l'email per sceglierla,
    i **profili dei figli** ("Usa" fa agire l'app come quel profilo, con
    l'intestazione `X-Act-As` come il sito; una fascia in alto lo ricorda),
    "Scarica i miei dati", "Esci da tutti i dispositivi" ed "Elimina
    l'account".

**La campanella** (dal 25/11/2026) sta in alto nelle quattro schede, col numero
da leggere: è lo stesso storico del sito (`GET /api/notifications`, vedi
`docs/pubblico.md`, "La campanella"), e aprirla le segna come viste. Toccarne
una porta alla schermata giusta: il torneo, il torneo dal vivo fra le
iscrizioni, le segnalazioni, il negozio seguito. «Segui» invece si preme solo dal sito.

Le stesse arrivano **fra le notifiche del telefono**, nel canale "Tornei", in
due modi che fanno la stessa cosa — chiedere al server quelle dopo l'ultima
mostrata e metterle sul telefono:

- **all'istante, con Firebase** (`notify/Push.kt`, `services/fcm.py`): appena
  il sito scrive una notifica, il server manda a Firebase un messaggio **senza
  testo** ("c'è qualcosa nella campanella") per i telefoni di chi la riceve e
  del genitore che ne gestisce il profilo, e Firebase sveglia l'app. A Google
  non passa niente di quello che c'è scritto: la frase la compone l'app. Per un tipo
  più nuovo dell'app usa quella che il server manda nell'elenco (`headline`), tradotta
  coi dizionari del sito (dalla 2.2.1, `serverHeadline` in `notify/Inbox.kt`). C'è
  solo se l'app è compilata con `google-services.json` e il server ha
  `FCM_SERVICE_ACCOUNT` (vedi "Firebase" più sotto);
- **ogni quindici minuti, sempre**: WorkManager sveglia `InboxWorker`
  (`notify/Inbox.kt`). Senza Firebase è l'unico modo, e le notifiche arrivano
  entro un quarto d'ora, di più se il telefono è in risparmio energetico; con
  Firebase recupera quello che si fosse perso.

La prima volta per un account si segna solo il punto da cui partire, così chi
installa l'app non riceve lo storico intero. Da Android 13 il permesso lo si
chiede una volta, appena si entra; negato, la campanella dentro l'app funziona
lo stesso. Il giro usa il token dell'app e lo rinnova come fa l'app aperta: si
ferma solo uscendo, o con "Esci da tutti i dispositivi".

**Il telefono registrato** (`POST /api/notifications/devices`, tabella
`device_tokens`) è dell'account, anche quando il genitore agisce per un figlio.
Lo stesso telefono con un altro account passa a quello; uscendo dall'app lo si
dimentica (`/devices/forget`). Vale finché vale la sessione con cui si è
registrato: "Esci da tutti i dispositivi", un reset della password o Google che
prende il posto della password lo spengono (`token_version`). Dieci telefoni al
massimo per account; i token che Google non riconosce più se ne vanno da soli.

**Gestire un torneo** (dal 03/12/2026, `ui/manage`): chi fa parte dello staff del
negozio, e chi è capojudge, scorekeeper o judge di un torneo, lo manda avanti dal
telefono. È la Regia del sito, con le stesse chiamate e gli stessi permessi (li
controlla il server a ogni chiamata, l'app nasconde solo i pulsanti):

- **Tavoli** — il turno col conto alla rovescia (avvia, riavvia, +5 minuti,
  ferma) e le partite ancora in gioco, i tavoli con filtri e ricerca, "Genera il
  turno", "Avvia il torneo" — che dalla 2.1.0 dice prima chi resterebbe fuori e
  perché (`GET /{id}/start-check`) — "Chiudi il torneo" e, a torneo chiuso,
  "Riapri il torneo" (solo l'organizzatore). Toccando un tavolo: risultato (o conferma di quello
  proposto), chi lo segue, tempo in più, stato del tavolo, e per ogni giocatore
  penalità, deck check e "Assente". Si aggiorna ogni dieci secondi.
  Ai tavoli da tre e da quattro (dalla 2.2.9) si segna chi ha vinto o la patta; a chi è assente va la
  sconfitta mentre gli altri continuano, e "Togli la sconfitta" la annulla. Gli abbinamenti a mano si fanno dal sito.
  "Genera il turno" nel tabellone dice cosa genera ("Genera le semifinali", "Genera
  la finale") e con la finale già abbinata sparisce: la regola è quella del sito,
  `nextBracketMatches` in `ManageModels.kt` come in `console.js`. Chi cambia una
  cambia anche l'altra.
  **"Rifai il turno"** (dalla 2.1.0) e l'avviso che compare
  quando un risultato è stato corretto a turno già abbinato sono quelli del sito:
  regole in `docs/regia.md`, "Rifare un turno". Quando l'avviso compare l'elenco
  torna su da solo, perché chi ha corretto un tavolo in fondo non lo vedrebbe.
- **Classifica**.
- **Giocatori**, solo per chi organizza: check-in, "Segna come pagato", ritira e
  rimetti in gioco, e dalla 2.2.6 **Rimuovi dal torneo**, con le regole del sito
  (`docs/back-office.md`).
- **Staff** — chi c'è; l'organizzatore e il capojudge aggiungono e tolgono.

L'elenco mostra i tornei in corso, in programma e conclusi da meno di una
settimana. **Creare o modificare un torneo dall'app non si può**: il back-office
resta sul sito, con gli abbinamenti a mano, le bozze e i rimborsi. Queste
chiamate partono sempre a nome dell'account (`staffApi`), anche con il profilo di
un figlio aperto.

**La scheda «Arbitra»** (dalla 2.2.9, `ui/manage/JudgeScreen.kt`) è la quinta in
basso, e c'è **solo mentre è in corso un torneo in cui si lavora**, da judge,
capojudge, scorekeeper o dal negozio. Finito l'ultimo sparisce, e chi la stava
guardando va alle sue iscrizioni; col profilo di un figlio aperto non si vede.
L'app lo controlla quando si apre, ogni due minuti e uscendo dalla gestione di un
torneo. «Tornei da gestire» resta in Iscrizioni: da lì si avvia un torneo in
programma. Dentro, di tutti i tornei in corso insieme:

- **Chiamano un judge**: chi ha premuto «Chiama il judge» e chi non è d'accordo sul
  risultato. L'avviso sul telefono apre direttamente quel tavolo (`tavolo` nell'indirizzo);
- **Tavoli che segui**, ancora aperti;
- **Tornei in corso**, che aprono la gestione di sempre.

Si aggiorna ogni dieci secondi. Se un giro non riesce lo dice, e non scrive che nessuno chiama.
Al tavolo, per ogni giocatore, ci sono anche **la lista** (non per lo scorekeeper),
**match loss** e **squalifica** (questa solo per capojudge e chi organizza) e, nella
finestra delle penalità, quelle prese **in altri tornei**.

**Le lingue** sono quelle del sito: italiano, inglese, spagnolo, francese e
tedesco, scelte da quella del telefono. I testi dell'app stanno in
`android/app/src/main/res/values*/strings.xml`; i messaggi d'errore del server,
che arrivano in italiano, l'app li traduce con gli stessi
`frontend/locales/*.json` del sito, copiati dentro a ogni compilazione.
Un numero davanti a un nome ("3 punti", "1 iscritto") sta in un `<plurals>`,
in tutte e cinque le lingue, e si legge con `pluralStringResource`: con una
`<string>` l'app scriveva "1 punti" e "1 vinti" (corretto il 01/12/2026).

**Il QR dell'iscrizione e i link al torneo** (`/event.html?id=…`) aprono l'app,
se è installata, sulla pagina del torneo (con `&iscriviti=1` apre anche
l'iscrizione). Dal 15/12/2026 nel link c'è un codice al posto del numero
(`docs/pubblico.md`, "Il torneo nei link"): l'app fino alla 2.0.1 non lo
conosce, e con un link nuovo si apre sulla schermata iniziale. Android lo fa solo se il sito la riconosce: vedi "Il legame col
sito".

## Come funziona

| | Produzione | Staging |
|---|---|---|
| Pacchetto | `it.mull2five.app` | `it.mull2five.app.staging` |
| Nome sul telefono | Mull2Five | M2F staging |
| Parla con | `https://mull2five.it` | `https://mull2five-staging.onrender.com` |
| Firmata con | la chiave di Google Play (Play App Signing) | la chiave di debug del PC che la compila |
| Si installa | da Google Play | a mano, dall'APK |

Le due app hanno pacchetti diversi, quindi stanno sullo stesso telefono. Serve
Android 8.0 o più recente (`minSdk` 26).

**La sessione** è la stessa del sito: lo stesso token, tenuto nelle preferenze
private dell'app. A ogni ritorno nell'app, passata mezza giornata, se ne chiede
uno nuovo; se il server risponde 401, l'app esce.

**L'accesso con Google** non può usare il giro del sito, che passa il risultato
con un cookie del browser: la scheda di Chrome il cookie non lo dà all'app.
Così l'app fa un giro suo, con PKCE (RFC 7636), in `routers/google_auth.py`:

1. l'app inventa un segreto e apre in una scheda di Chrome
   `GET /api/auth/google/app/start?app=<pacchetto>&challenge=<hash del segreto>`;
2. da lì si va da Google e si torna alla `/callback` di sempre, che invece di
   tornare al sito rimanda a `<pacchetto>://google?code=…` (o `?error=…`): un
   indirizzo che apre solo l'app;
3. l'app ritira il token con `POST /api/auth/google/app/finish`, mandando il
   `code` e il segreto; per un account nuovo, completa con
   `POST /api/auth/google/app/complete` (età e termini, come sul sito).

Il `code` da solo non serve a niente: un'altra app che lo intercettasse non ha
il segreto. I pacchetti accettati sono solo i due della tabella
(`APP_PACKAGES`). Su Google Cloud non cambia niente: l'indirizzo di ritorno che
Google conosce resta quello del sito.

## La grafica

È quella del sito (`docs/pubblico.md`, "La grafica"), dalla 2.2.4:

- **Un colore per parte**: lime per i tornei, verde i negozi, ambra i circuiti, verde acqua il
  metagame e i risultati, bianco le pagine proprie. Lo decide `suitOf` in `ui/AppRoot.kt`, e da lì
  lo prendono la barra (`PlateBar`), la testa della pagina (`Plate`), le schede (`PlateTabs`), la
  voce accesa in basso. La gestione resta nera.
- **Il colore sta in un riquadro tondo** in fila con le carte, dalla 2.2.5: la `PlateBar`, oppure la
  `Plate` di una pagina che ha un nome suo. In quel caso la barra sopra è nera (`plain = true`), sennò
  i riquadri sono due. Ora e batteria stanno quindi sempre sul nero.
- **Sul colore i ruoli si rovesciano** (`OnPlate` in `ui/theme/Theme.kt`): testi e pulsanti neri.
  Un pezzo nuovo prende i colori da `MaterialTheme.colorScheme`, non da `Brand`, sennò lì non si legge.
- **Un torneo è una carta** (`EventCard`, su `ui/GameCard.kt`), come un negozio o un circuito.
- Pulsanti e filtri sono `MainButton`, `SoftButton` e `Chip` (`ui/Controls.kt`), non quelli di Material.
- Il font è `res/font/archivo.ttf`: lo stesso file del sito passato da woff2 a ttf, senza altre
  modifiche. Se cambia là, va rifatto qui.

## Cosa c'è nel repository

| Percorso | A cosa serve |
|---|---|
| `android/app/src/main/java/it/mull2five/app/` | Il codice: `data/` (API, sessione, modelli), `ui/` (le schermate) |
| `android/app/src/main/res/` | Testi, icone, tema |
| `android/app/build.gradle.kts` | Versione, ambienti, firma, librerie |
| `android/app/src/test/` | I test che girano sul PC, senza telefono |
| `android/strumenti.ps1` | Installa JDK 17 e Android SDK, una volta per PC |
| `android/compila.ps1` | Compila, firma, stampa l'impronta, installa |
| `android/gradlew.bat`, `android/gradle/` | Gradle, a una versione fissa (8.11.1) |

`android/.gitignore` tiene fuori quello che Gradle rigenera, gli APK e gli AAB,
e ogni `*.jks` e `*.keystore`.

Per lavorarci con Android Studio si apre la cartella `android`.

## La prima volta su un PC

Servono circa 1,5 GB:

```powershell
powershell -ExecutionPolicy Bypass -File android\strumenti.ps1
```

Scarica il JDK 17 (Temurin, 64 bit) e l'Android SDK in
`%USERPROFILE%\.bubblewrap` (il nome viene dalla prima versione dell'app; non
serve più Bubblewrap), e scrive `%USERPROFILE%\.bubblewrap\config.json`, che
`compila.ps1` legge. **Chiede di accettare la licenza dell'Android SDK**
(https://developer.android.com/studio/terms): si risponde `y`. Con
`-AccettoLicenzeSdk` la accetta senza chiedere. Rilanciato, salta quello che
c'è già.

Gli strumenti dell'SDK sono fermi alla 19.0: dalla 23.0 `sdkmanager` è diventato
la "Android CLI", che non capisce i nomi dei pacchetti, scarica 300 MB in
`%USERPROFILE%\.android` ed esce con 0 anche quando non ha installato niente
(24/11/2026).

## L'app di prova (staging)

```powershell
powershell -ExecutionPolicy Bypass -File android\compila.ps1 -Ambiente staging
```

La prima volta Gradle scarica sé stesso e le sue librerie: qualche minuto. Esce
`android\mull2five-staging.apk`, e lo script stampa l'impronta della firma.

**Installarla sul telefono**, in uno di due modi:
- copiare l'APK sul telefono e aprirlo (Android chiede di permettere
  l'installazione da quell'app: si permette solo per questa volta);
- con il cavo e il *Debug USB* acceso (Impostazioni → Info sul telefono → sette
  tocchi su *Numero build* → Opzioni sviluppatore → Debug USB):
  ```powershell
  powershell -ExecutionPolicy Bypass -File android\compila.ps1 -Ambiente staging -Installa
  ```

Lo staging è sul piano gratuito e **si addormenta** dopo 15 minuti: dopo una
pausa la prima richiesta può non rispondere in tempo, e l'app dice "Nessuna
connessione". Un minuto, e "Riprova".

Perché i link allo staging aprano l'app, l'impronta va detta allo staging (la
prima volta su ogni PC): Render → `mull2five-staging` → *Environment* →
`ANDROID_CERT_FINGERPRINTS`, dopo una virgola se c'è già quella di un altro PC.

## L'app vera sul telefono, senza Google Play

Per provare l'app di produzione (`it.mull2five.app`, parla con `mull2five.it`)
prima che ci sia Google Play, la si firma con la chiave di debug come lo staging:

```powershell
powershell -ExecutionPolicy Bypass -File android\compila.ps1 -Ambiente produzione -ChiaveDebug
```

Esce `android\mull2five-produzione-debug.apk`. Quando arriverà quella di Google
Play, questa va **disinstallata** prima: la firma è diversa e Android non la
sovrascrive. Lo stesso vale per la prima versione (il sito dentro Chrome),
se è ancora sul telefono: si disinstalla, poi si installa questa.

## Con l'API di sviluppo, dall'emulatore

Con l'API accesa sul PC (`docs/comandi.md`, "Lavorare in locale") e un
emulatore di Android Studio:

```powershell
powershell -ExecutionPolicy Bypass -File android\compila.ps1 -Ambiente staging -Api http://10.0.2.2:8000 -Installa
```

`10.0.2.2` è il PC visto dall'emulatore. Solo con `-Api http://…` l'app accetta
indirizzi senza HTTPS. L'accesso con Google in locale non va: Google rimanda a
`localhost:5173`, che dall'emulatore non è il PC.

## Firebase: le notifiche all'istante

Senza Firebase l'app funziona e le notifiche arrivano ogni 15 minuti. Con
Firebase arrivano subito. Servono due cose dello stesso progetto Firebase, e
**le crea e le inserisce solo chi ha l'account Google del progetto**: non
entrano nel repository, che è pubblico.

Un progetto solo per le due app (produzione e staging): un solo
`google-services.json` le contiene tutte e due, e la stessa chiave va sui due
servizi di Render. Ogni server sveglia solo i telefoni registrati da lui, quindi
lo staging non tocca i telefoni della produzione.

1. [console.firebase.google.com](https://console.firebase.google.com) →
   *Aggiungi progetto* → si sceglie il progetto Google Cloud che c'è già,
   `mull2five` (quello dell'accesso con Google). Google Analytics non serve.
2. *Aggiungi app* → Android, due volte: pacchetto `it.mull2five.app`, poi
   `it.mull2five.app.staging`. L'impronta SHA-1 non serve.
3. *Impostazioni progetto* → *Generali* → **`google-services.json`**, scaricato
   dopo aver aggiunto tutte e due le app, va in `android\app\google-services.json`.
   `android/.gitignore` lo tiene fuori. Da lì in poi `compila.ps1` dice
   "Firebase: si".
4. *Impostazioni progetto* → *Cloud Messaging*: **API Firebase Cloud Messaging
   (V1)** dev'essere attivata (lo è, nei progetti nuovi).
5. *Impostazioni progetto* → *Account di servizio* → *Genera nuova chiave
   privata*: un file JSON. È **un segreto**: chi lo ha manda notifiche a nome
   del progetto. Su Render, servizio `mull2five` e `mull2five-staging` →
   *Environment* → **`FCM_SERVICE_ACCOUNT`**, con dentro il contenuto del file
   (va bene anche su più righe: è JSON). Poi il file si cancella dal PC, o si
   tiene dove si tengono le chiavi.
6. **Prova**: si ricompila e si installa l'app di prova, si entra, ci si
   iscrive a un torneo dello staging: "Iscrizione confermata" arriva subito sul
   telefono. Se non arriva, i log di Render dicono `FCM: risposta …` con il
   motivo, o `FCM_SERVICE_ACCOUNT non è il JSON di una chiave di servizio`.

**Stato**: acceso in produzione. Provato il 01/12/2026 con l'app di produzione
(`compila.ps1 -Ambiente produzione -ChiaveDebug`) sull'emulatore: un giocatore
apre una segnalazione al sito dall'app, l'admin risponde da mull2five.it, e
"Nuova risposta a una segnalazione" arriva sul telefono in un secondo, con
l'app in background. Per la prova servono **due account diversi**: chi scrive
non riceve la notifica del proprio messaggio.

L'informativa privacy (`frontend/privacy.html`, dal 01/12/2026) nomina Firebase
(Google) fra chi tratta i dati per conto del sito: il token del telefono e
l'identificativo d'installazione che Firebase crea, e quando il token si
cancella. Se cambia cosa si manda a Firebase, va cambiata anche lei.

## I test

```powershell
cd android; .\gradlew.bat testProduzioneDebugUnitTest; cd ..
```

Prima, `JAVA_HOME` e `ANDROID_HOME` come li mette `compila.ps1`:

```powershell
$c = Get-Content "$HOME\.bubblewrap\config.json" -Raw | ConvertFrom-Json; $env:JAVA_HOME = $c.jdkPath; $env:ANDROID_HOME = $c.androidSdkPath
```

**Il contratto con il backend** lo controlla `tests/test_app_contract.py`, nei
test del backend (quindi nella CI a ogni push): legge le chiamate di
`data/Api.kt` e i modelli `@Serializable` dell'app, e li confronta con lo schema
OpenAPI. Fallisce se una chiamata dell'app non c'è più, se un campo che l'app
legge manca dalla risposta, o se uno che manda non c'è nella richiesta. Un campo
che una risposta può non avere perché il modello serve a due chiamate va in
`ALLOWED_GAPS`, col perché.

**L'APK nella CI**: `.github/workflows/android.yml` fa girare i test dell'app e
compila gli APK di staging e di produzione quando cambia `android/` o
`frontend/locales/`, a ogni push su `develop` (non su `main`: Render pubblica la
produzione solo a check verdi, e un 429 di Maven Central ai runner di GitHub, il
02/12/2026, ha fermato il deploy due volte; se succede su develop, *Re-run failed
jobs*). Gli APK restano 14 giorni fra gli *Artifacts* del giro su
GitHub. Sono firmati con la chiave di debug della macchina di GitHub, che cambia
ogni volta: si installano su un telefono pulito, non sopra quelli compilati sul
PC. Quelli per Google Play li fa solo `compila.ps1`, con la chiave di caricamento.

Il giro dell'accesso con Google lato server lo provano i test del backend
(`tests/test_google_login.py`, quelli con `app`, anche il collegamento
dall'account). La lettura delle liste (`DeckLines`, la stessa regola di
`frontend/js/deck-view.js`) ha i suoi test nell'app.

**Un endpoint che l'app usa si allarga, non si cambia**: l'app installata resta
indietro finché non si aggiorna. Se un campo di una risposta cambia nome, i
modelli in `data/*Models.kt` lo leggono come assente (prendono il valore di
partenza) senza errori: quando si tocca una risposta usata dall'app, si
controlla che il nome in `@SerialName` sia ancora quello.

## Pubblicare su Google Play

### Una volta sola: l'account

1. **Account sviluppatore** su https://play.google.com/console/signup: 25 $ una
   tantum e la verifica dell'identità.
   - Un account **personale** nuovo, prima di poter pubblicare, deve fare un
     **test chiuso con almeno 12 tester per 14 giorni di fila**. Solo dopo si
     chiede l'accesso alla produzione.
   - Un account **organizzazione** salta il test, ma vuole il numero D-U-N-S
     dell'azienda.
2. **La privacy policy**: Google Play vuole il suo indirizzo
   (`https://mull2five.it/privacy.html`). Oggi è una bozza in attesa del legale
   (`CLAUDE.md`, "Cosa resta", punto 1).

### Una volta sola: la chiave di caricamento

Firma i pacchetti che si caricano su Google Play. Google li rifirma con la sua
chiave (*Play App Signing*), quindi se questa si perde si può farla
sostituire dall'assistenza di Google Play, senza perdere l'app. Si crea fuori dal
progetto, e la password la sceglie chi la crea:

```powershell
New-Item -ItemType Directory -Force "$HOME\.mull2five" | Out-Null
```
```powershell
& "$((Get-Content "$HOME\.bubblewrap\config.json" -Raw | ConvertFrom-Json).jdkPath)\bin\keytool.exe" -genkeypair -v -keystore "$HOME\.mull2five\mull2five-upload.jks" -alias upload -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Mull2Five"
```

`keytool` chiede la password due volte. Il file
`%USERPROFILE%\.mull2five\mull2five-upload.jks` va copiato nel backup, la
password nel password manager. Percorso e alias sono quelli che
`compila.ps1` e `android/app/build.gradle.kts` si aspettano; per usarne altri,
prima di compilare: `$env:M2F_KEYSTORE = "…"` e `$env:M2F_KEY_ALIAS = "…"`.

### Compilare

```powershell
powershell -ExecutionPolicy Bypass -File android\compila.ps1 -Ambiente produzione
```

Lo script chiede la password della chiave (una volta: con il `keytool` di oggi
*keystore* e *key* hanno la stessa) e la passa a Gradle solo per quella
compilazione. Escono, in `android\`:
- `mull2five-produzione.aab` — quello da caricare su Google Play;
- `mull2five-produzione.apk` — per provarlo sul telefono prima di caricarlo.

**Ogni caricamento vuole una versione più alta.** Prima di compilare un
aggiornamento si alzano `versionCode` (2, 3, 4…: l'1 era la prima versione) e
`versionName` ("2.0.1"…) in `android/app/build.gradle.kts`, e si fa il commit.
Le note di rilascio, nelle cinque lingue, stanno in `android/play/scheda.md`.

### Il primo caricamento

1. Play Console → *Crea app*: nome **Mull2Five**, pacchetto
   **`it.mull2five.app`**, lingua predefinita italiano, app, gratuita. Il
   pacchetto si sceglie qui e non si cambia più: un'app creata con quello
   sbagliato va rifatta da capo (successo il 02/12/2026), dichiarazioni e
   immagini comprese.
2. *Test e rilascio* → *Test chiuso* (con l'account personale) → nuova versione
   → carica `mull2five-produzione.aab`. La firma la lascia gestire a Google Play
   (è la scelta proposta).
3. I tester: una lista di email o un gruppo Google, e il link di adesione da
   mandare loro. Servono 12 tester che restino iscritti per 14 giorni.
   Il link da mandare è **`https://mull2five.it/tester.html`**: spiega i passaggi
   (gruppo, adesione, installazione) e ha i tre pulsanti. Il gruppo
   `mull2five-tester@googlegroups.com` è aperto a chiunque abbia il link: nessuno
   va aggiunto a mano, e Google non dà un'API per farlo. Quanti hanno aderito lo
   dice solo la Dashboard di Play Console, e Google non avvisa quando ne arriva
   uno. Avvisa il sito: al primo accesso di un account dall'app scrive 📱 su
   Telegram (`register_device` in `routers/notifications.py`). Non è lo stesso
   conto: chi aderisce e non entra non si vede, chi esce e rientra può contare
   due volte. Uscita l'app per tutti, si tolgono la pagina
   (`frontend/tester.html`, `vite.config.js`) e l'avviso.
4. Le schede da compilare prima di uscire. Testi e risposte pronti da
   incollare sono in **`android/play/scheda.md`**, con l'immagine in evidenza
   (`android/play/grafica-1024x500.png`) e cinque schermate
   (`android/play/schermate/`, **1080×1920**: Google Play vuole le schermate del
   telefono in 9:16, e una 1080×2160 la segna "Richiede taglio". Si fanno con lo
   schermo dell'emulatore portato a quella misura, `adb shell wm size 1080x1920`,
   e poi `wm size reset`). Le immagini si caricano con la **lingua predefinita**
   (italiano) scelta in cima alla scheda: caricate su un'altra lingua valgono
   solo per quella, e l'italiano resta "senza asset":
   - **Accesso all'app**: alcune parti vogliono un account; si dà a Google un
     account di prova creato apposta sul sito di produzione;
   - **Sicurezza dei dati**: coerente con `privacy.html`. Come URL per
     eliminare l'account si dà `https://mull2five.it/elimina-account.html?app=android`:
     dice cosa fa `delete_my_account`, e va cambiata con lui. Il `?app=android`
     c'è perché la prima volta l'URL era stato salvato quando la pagina non era
     ancora in produzione: Google si è tenuto il 404 e ha bloccato l'invio anche
     a pagina online, finché l'URL non è cambiato (02/12/2026). La pagina va
     pubblicata **prima** di scriverne l'indirizzo. L'app **raccoglie la
     posizione approssimativa** quando si tocca «vicino a me»: parte verso il
     server dentro la ricerca;
   - **Pubblico di destinazione**: dai 14 anni in su, come i termini (sotto i 13
     scattano le regole per le famiglie);
   - classificazione dei contenuti, pubblicità (nessuna), scheda dello store:
     descrizione breve e lunga, icona 512×512 (`frontend/public/icon-512.png`),
     immagine in evidenza 1024×500, almeno due schermate del telefono.

   Le schermate sono fatte con l'app di prova sull'API locale e dati inventati
   (`scripts/seed_bulk_staging.py` e `seed_meta_staging.py` con `--force`, poi
   nomi italiani al posto di `Bulk Player` e dei codici `[BULK27]`/`[META27]`):
   mai giocatori o negozi veri, e niente marchi di Wizards nei nomi dei tornei
   né nei tipi di evento ("Store Championship", "RCQ"). Lo staging non va bene
   per le schermate: i suoi dati di prova portano quei codici nei nomi. Il
   telefono in tema scuro, perché l'app lascia le icone della barra di stato al
   tema del sistema.
5. Dopo i 14 giorni: *Richiedi l'accesso alla produzione*.

### Il legame col sito

Perché i link a `/event.html` (e i QR dell'iscrizione) aprano l'app, Android
controlla `/.well-known/assetlinks.json` del sito: deve nominare il pacchetto e
l'impronta SHA-256 del certificato con cui l'app è firmata. Lo scrive il backend
(`routers/site.py`, `asset_links`) da due variabili su Render:

- `ANDROID_PACKAGE` — il pacchetto: vuota in produzione (vale
  `it.mull2five.app`), `it.mull2five.app.staging` sullo staging;
- `ANDROID_CERT_FINGERPRINTS` — le impronte, separate da virgola.

Senza, i link si aprono nel browser come sempre: l'app funziona lo stesso.

L'app scaricata da Google Play è firmata con la chiave di Google, non con la
nostra: è quella che il sito deve conoscere.

1. Play Console → *Test e rilascio* → *Integrità dell'app* → *Firma dell'app*:
   ci sono due impronte SHA-256, quella del **certificato della chiave di firma
   dell'app** (di Google) e quella del **certificato della chiave di
   caricamento** (la nostra).
2. Render → `mull2five` → *Environment* → `ANDROID_CERT_FINGERPRINTS`: tutte e
   due, separate da una virgola (più quelle di debug finché servono). Salvato,
   il servizio riparte.
3. Controllo:
   ```powershell
   Invoke-RestMethod https://mull2five.it/.well-known/assetlinks.json | ConvertTo-Json -Depth 5
   ```
   Deve comparire `it.mull2five.app` con le impronte. In Play Console,
   *Deep link* dice se il dominio risulta verificato.

## Aggiornare

**Ogni anno, ad agosto**, Google Play chiede un `targetSdk` più recente. Si
alzano `compileSdk` e `targetSdk` in `android/app/build.gradle.kts`, la
piattaforma in `android/strumenti.ps1` (`$platform`), e di solito il plugin
Android in `android/build.gradle.kts` (e Gradle in
`android/gradle/wrapper/gradle-wrapper.properties`, alla versione che il plugin
vuole). Si rilancia `strumenti.ps1`, si compila lo staging e lo si prova sul
telefono, poi la produzione con la versione alzata.

**Quando cambia l'API.** L'app è un client come il sito: se un endpoint che usa
cambia forma (`android/app/src/main/java/it/mull2five/app/data/Api.kt` e
`Models.kt`), l'app installata smette di capirlo finché non si aggiorna. Si
aggiungono campi, non si tolgono né si rinominano; i campi nuovi l'app li
ignora.

## Quando qualcosa non va

| Sintomo | Perché | Cosa fare |
|---|---|---|
| Il link a un torneo apre il browser, non l'app | Il sito non riconosce la firma dell'app | `assetlinks.json` (comando sopra): pacchetto giusto? Impronta giusta? L'APK compilato su un altro PC ha un'altra chiave di debug; quella di Google Play ha l'impronta della *chiave di firma dell'app*. Corretto Render, Android ricontrolla quando l'app si reinstalla o si aggiorna |
| "Nessuna connessione" sullo staging | Lo staging dormiva | Un minuto, poi "Riprova" |
| Le notifiche non arrivano sul telefono, ma la campanella nell'app sì | Permesso negato, canale "Tornei" spento, o il risparmio energetico ferma il giro | Impostazioni di Android → App → Mull2Five → Notifiche; per la batteria, "Senza restrizioni". Senza Firebase il giro passa ogni 15 minuti, non subito |
| Arrivano, ma dopo un quarto d'ora invece che subito | Firebase manca nell'app o sul server | `compila.ps1` dice "Firebase: no"? Manca `android\app\google-services.json`. Sul server: `FCM_SERVICE_ACCOUNT` su Render, e i log `FCM: …` ("Firebase", sopra) |
| *Accesso con Google non è attivo* | Il servizio non ha `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` | `docs/hosting.md`, "Accesso con Google" |
| Manca "Continua con Google" nella schermata d'accesso | L'app non ha ancora ricevuto `GET /api/auth/rules` (`google_login`): all'avvio non c'era rete | Si riapre la schermata d'accesso: le regole si richiedono finché non arrivano (dal 01/12/2026; prima solo all'avvio, e serviva chiudere l'app). Sul sito `/api/auth/rules` deve dire `"google_login": true` |
| Sull'emulatore non si scrive nei campi | Il profilo dell'emulatore ha `hw.keyboard = no`: la tastiera del PC non arriva ad Android | `hw.keyboard = yes` in `%USERPROFILE%\.android\avd\<nome>.avd\config.ini`, poi si riavvia l'emulatore |
| `compila.ps1`: *Manca …config.json* | Strumenti mai installati su questo PC | `android\strumenti.ps1` |
| `compila.ps1`: *Manca la chiave di caricamento* | La chiave non è in `%USERPROFILE%\.mull2five` | Si ripristina dal backup, o si indica con `$env:M2F_KEYSTORE` |
| `adb install` fallisce con `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | Sul telefono c'è la stessa app firmata con un'altra chiave (un altro PC, Google Play, o la prima versione) | Si disinstalla quella e si riprova |
