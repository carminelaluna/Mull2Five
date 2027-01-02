# La storia del progetto

Il perché delle regole di `CLAUDE.md`: incidenti, date e dettagli di ogni parte. Non si legge
intero: si cerca la parola (`grep -n`) e si legge quel pezzo. Le voci descrivono il giorno in cui
sono state scritte: se il codice dice altro, vale il codice.

## Trappole che sono già costate tempo

- **La produzione gira l'ultimo commit *pubblicato*, non `main`.** Il 23/09/2026
  togliere le migrazioni a mano ha rotto il sito perché la colonna
  `users.public_id` era in un commit mai pushato. Prima di toccare lo schema:
  ricostruisci il database com'è in produzione (`git diff <sha-live>..HEAD --
  backend/app/models.py` per il delta) e mettici **più righe**, o gli errori di
  unicità non si vedono.
- **Una migrazione fallita sembrava un deploy riuscito** (23/09/2026):
  `sync_alembic` catturava l'errore e il sito partiva lo stesso, dando 500 sugli
  endpoint interessati. Adesso l'errore risale, e le migrazioni girano in un
  passo a sé prima di uvicorn (`backend/app/prepara_database.py`, chiamato dal
  `CMD` del Dockerfile): se falliscono il contenitore esce con un errore, il
  deploy si ferma e resta su la versione di prima. In più `/health` dice se lo
  schema è rimasto indietro, e in quel caso lo stato è `degraded`.
- **Il deploy non aspettava la CI**: fino al 24/11/2026 un push con la CI rossa
  andava in produzione lo stesso. Ora Render pubblica solo a CI verde
  (`autoDeployTrigger: checksPass`, e nel cruscotto *After CI Checks Pass*);
  *Manual Deploy* invece non la guarda. Lo staging si aggiorna a ogni push.
- **Pubblicare durava mezz'ora** (22/12/2026): gli stessi test giravano sul PC, su `develop`
  e su `main`, e su PostgreSQL in fila, fino a undici minuti. Ora la CI li divide in parti
  (`scripts/comandi/suite.sh`, la stessa di `m2f test`) e su `main` il job `gia-verde` salta
  quello che su `develop` è già verde per lo stesso commit; se non lo sa, prova tutto. Un
  branch in più non aiuterebbe: il merge fa un commit nuovo, da provare un'altra volta.
- **Un `ALTER TABLE` che aspetta un lock bloccava il deploy per sempre**
  (29/09/2026, con `0006_tag_author`): l'istanza vecchia è ancora viva e serve
  traffico, la porta non si apriva mai e Render diceva `Timed Out / no open
  ports`. Tre difese, tutte in piedi: le connessioni hanno
  `idle_in_transaction_session_timeout` a un minuto, così una transazione
  dimenticata smette di tenere i lock; `migrations/env.py` mette
  `lock_timeout` a cinque secondi, così la DDL fallisce dicendo cosa aspetta; e
  le migrazioni stanno fuori dall'avvio. Se ricapita: *Restart* del servizio e
  subito *Manual Deploy* — l'istanza vecchia molla le connessioni.
- **Lo staging che non parte di solito ha solo il database in pausa** (23/11/2026):
  il progetto Supabase gratuito si ferma dopo una settimana senza richieste,
  `prepara_database.py` non lo trova e Render dice *Failed service*. Supabase →
  *Resume project*, poi *Manual Deploy*. Ora lo tiene sveglio
  `.github/workflows/staging-keepalive.yml`, che se fallisce manda un'email.
- **`/assets/` è in cache per un anno, immutabile** (`main.py`): lì ci vanno solo i
  file con l'hash che crea Vite. Un file messo a mano in `frontend/public/assets/`
  resterebbe vecchio nei browser anche dopo averlo cambiato.
- **I log si spegnevano dopo le migrazioni** (22/12/2026): il `fileConfig` di Alembic
  disattiva ogni logger già creato. Ora gira solo da riga di comando. A log accesi:
  `httpx` resta a WARNING (scrive gli indirizzi interi, col token di Telegram), uvicorn
  parte con `--no-access-log`, il database con `hide_parameters`. Nei log mai email né
  segreti. Test in `tests/test_startup.py`.
- SQLite su `/mnt/c` è inaffidabile: il database dei test sta in `/tmp`, uno per
  processo (`tests/conftest.py`).
- **Un orologio che si corregge all'indietro buttava fuori chi era appena
  entrato**: PyJWT rifiuta un token il cui `iat` sia anche solo un millesimo
  avanti. Erano i rossi intermittenti della suite — sempre un 401, ogni volta su
  un test diverso. `SCARTO_OROLOGIO` in `backend/app/security.py` concede
  sessanta secondi.
- **L'indirizzo di chi visita si chiede solo a `visitor_ip`** (`core/visitor.py`),
  mai a `request.client` né a `X-Forwarded-For`: quell'intestazione comincia con
  quello che manda il visitatore (03/12/2026). Su Render vale `CF-Connecting-IP`.
  Un limite nuovo con una `key_func` sua passa da lì (`tests/test_visitor_address.py`).
  Il Wi-Fi di un negozio è **un indirizzo solo**: chi è già entrato si conta con
  `account_or_ip`, chi deve entrare con le costanti di `core/limiter.py`, larghe nel
  minuto e strette su dieci. Accesso e registrazione mai per account.
- **ID e secret Google scambiati su Render** (24/11/2026): il bottone compare lo
  stesso, ma Google rifiuta l'accesso e il secret finisce nell'URL pubblico che
  restituisce `/api/auth/google/start`. Controllo: lì il `client_id` deve finire
  con `.apps.googleusercontent.com`; se comincia con `GOCSPX-` è il secret.

## Dov'è arrivato

Parità con Melee completata (26 passi), checklist di lancio fatta, revisione
critica chiusa tranne tre punti. Le rotte dei tornei hanno un file per argomento
(23/12/2026, più sotto), più i servizi.
**Il back-office ha un file per schermata** (22/12/2026), in `frontend/js/`:
- `organizer.js`: avvio, navigazione, elenco degli eventi, i tornei caricati;
- le sezioni: `organizer-manifestations.js`, `organizer-circuits.js`,
  `organizer-community.js` (tag e sospensioni), `organizer-store.js` (con i pannelli
  dell'admin in `organizer-admin.js`);
- le schede di un torneo: `organizer-players.js` (con `organizer-teams.js`, squadre e
  pod), `organizer-announcements.js`, `organizer-staff.js`, `organizer-settings.js`
  (con i codici sconto e `organizer-fields.js`), `organizer-results.js`;
- creare tornei: `organizer-new-event.js` (modulo, modelli, serie),
  `organizer-import.js` (calendario e iscritti da file), `organizer-place.js` (sede o online);
- `organizer-common.js`: i pezzi comuni. Una schermata non importa mai `organizer.js`:
  i tornei, quello aperto e `render` li prende da qui, dove li mette `setOffice`.

ESLint sul frontend, Alembic sullo schema. Test: 1125 backend (SQLite e
PostgreSQL), 214 frontend, 51 dell'app Android, 12 end-to-end. `/health` dice quale commit sta girando
e se lo schema è allineato al codice.

Il 5 ottobre 2026 sono state chiuse le ultime idee in coda al TODO: promemoria
del giorno prima e link di pagamento nell'email della lista d'attesa, calendario
mensile nella ricerca, modelli di torneo, codici sconto, win rate per
formato e archetipo sul profilo. **Il prezzo lo decide un posto solo**:
la quota del torneo per la vetrina, e `amount_due()` (quota meno codice sconto) per
chi è già iscritto, in `backend/app/services/payments.py` — se una pagina mostra una cifra e il banco
ne incassa un'altra, è perché qualcuno ha ricalcolato il prezzo altrove.

Il 23 novembre 2026 è stata fatta una passata sulle prestazioni, in produzione
con lo schema `0011`. Le pagine arrivano compresse (Gzip). Gli elenchi pubblici,
admin e dell'API v1 si paginano con `limit`/`offset`, 500 righe di default. La
ricerca pubblica carica in blocco i dati collegati, invece di una query per
torneo. Le chiavi esterne su cui le pagine cercano hanno un indice. Infine
`tests/test_query_counts.py` fallisce se le query tornano a crescere con il
numero di righe: un elenco nuovo va scritto allo stesso modo, con
`tournament_with_counts` o una query raggruppata, mai `len(relazione)` in un
ciclo.

Dal 24 novembre 2026 **si entra anche con Google**, in produzione con lo schema
`0013` (tabella `user_identities`). Il giro è lato server
(`routers/google_auth.py`, `services/google_login.py`): il token di accesso non
passa mai dall'URL, lo si ritira con `POST /api/auth/google/finish`, e il cookie
`m2f_google` vale solo durante l'accesso. **Un'email verificata da Google uguale
a quella di un account esistente è lo stesso account**: Google gli si collega, e
se l'account aveva una password questa si spegne, insieme alle sessioni e ai
link di reset (`_merge_by_email`). Il motivo: un account con password
si apre anche con l'email di un altro. Collegare Google dal profilo, da dentro
l'account, la password la lascia. L'unione di due account con email diverse l'utente l'ha scartata:
basta "Collega Google". Credenziali: progetto Google Cloud `mull2five`, due
client (produzione e staging+localhost), `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET`
su Render; senza, il bottone non compare. Dettagli in `docs/hosting.md` e
`docs/pubblico.md`.

Sempre dal 24 novembre c'è il **QR dell'iscrizione**. Porta a
`event.html?id=<codice>&iscriviti=1`, dove la finestra d'iscrizione si apre da sola
(dopo il login, se serve). Lo disegna il server con `segno`
(`services/registration_qr.py`, `GET /api/tournaments/{id}/registration-qr.svg|png`,
pubblico come la pagina) sull'indirizzo di `SITE_URL`: un QR preso dallo staging
punta allo staging. Si apre in due punti: nel back-office, dentro il torneo,
"▦ QR iscrizione" porta al foglio A4 da stampare (`qr.html`); sulla pagina
pubblica, sotto "Iscriviti", lo stesso pulsante apre una finestra col QR, "Copia
link" e il foglio. Il ritorno dal login passa da `safeNext` in `session.js`:
toglie una barra davanti (`/event.html?…`, da `location.pathname`) e rifiuta
`//altro.sito`. Quando la barra veniva rifiutata, "Accedi per iscriverti"
finiva su "Le mie iscrizioni".

Sempre dal 24 novembre c'è la **lega, cioè i Circuiti** (nel codice `Season`,
"stagione"). Nel back-office la sezione **Circuiti** (`organizer-circuits.js`)
crea il circuito e ne sceglie i tornei fra quelli che si gestiscono, già giocati
o in calendario, tutti insieme o uno alla volta man mano che si giocano; "Togli"
ne toglie uno, e il torneo resta. **Un torneo sta in un circuito solo**
(`tournaments.season_id`): sceglierlo in un altro lo sposta, e il back-office
chiede conferma. Un circuito chiuso non prende tornei; lo gestisce chi l'ha creato
e lo staff del suo negozio. API in `routers/seasons.py`: `/mine`, `POST
/{id}/tournaments` (più tornei, o tutti o nessuno), `DELETE
/{id}/tournaments/{tid}`, `DELETE /{id}`. La pagina pubblica è
`series.html?c=<slug>`.

**La classifica** la calcola `season_leaderboard`, in blocco con query costanti
(c'è il test che lo controlla), con 30 secondi di cache che si svuota quando
cambiano tornei o regole. Ogni tappa dà a ogni giocatore un punteggio, e il
totale somma le tappe:
- vittorie e pareggi (un bye è una vittoria) e i **punti presenza**, per ogni
  torneo in cui si è giocato almeno un turno: chi è solo iscritto a una tappa
  futura non compare;
- il **bonus vincitore**: chi vince la finale se c'è un taglio, altrimenti il
  primo con gli spareggi del gioco;
- il **bonus imbattuto**, a chi vince *tutti* i match di un torneo concluso;
  basta un pareggio per perderlo;
- gli **scarti**, che il back-office **non offre più** dal 24/11/2026 ("non
  serve al momento"): con più di `drop_above_tournaments` tornei *giocati* nel
  circuito, a ognuno si tolgono i suoi `drop_worst_scores` punteggi di tappa
  peggiori, e una tappa saltata vale 0. Il calcolo e le colonne restano, ma il
  modulo manda sempre `drop_worst_scores: 0`: un circuito salvato da lì somma
  tutto. Per riaccenderli basta rimettere i due campi in `organizer-circuits.js`.

**Le regole della lega del negozio** sono quelle con cui parte un circuito
nuovo dal back-office (`NEW_CIRCUIT`): vittorie e pareggi come sempre (3 e 1),
**1 punto presenza, 1 punto bonus imbattuto, nient'altro** (bonus vincitore a
zero, niente scarti). Bonus imbattuto e scarti sono colonne dello schema
`0014`; sui circuiti nati prima valgono zero, e la loro classifica non è
cambiata. Dettagli in `docs/back-office.md`, test in `tests/test_circuits.py`.

Sempre il 24 novembre, una passata per l'uso di tutti i giorni:
- **I posti di un torneo li conta una richiesta alla volta**: `lock_seats` in
  `services/registrations.py` blocca la riga del torneo (`FOR UPDATE`) prima di
  contare. Senza, due iscrizioni insieme sull'ultimo posto entravano tutte e
  due. Ogni punto nuovo che conta i posti e poi iscrive va dopo `lock_seats`.
  Su SQLite non fa niente: il test (`tests/test_concurrency.py`) gira solo su
  PostgreSQL.
- **Un doppio clic è un 409, non un 500**: un vincolo di unicità violato passa
  da `integrity_error_handler` in `main.py`, senza avviso su Telegram.
- **Tutto quello che chiama Stripe o PayPal è `def`, mai `async def`** (chiuso
  davvero il 17/12/2026: prima le chiamate giravano ancora nel ciclo del server, e
  con Stripe lento il sito si bloccava del tutto). Prima di chiamare si fa
  `db.commit()`, così non restano fermi né il lock dei posti né una connessione;
  un'iscrizione pagata online si scrive prima, e se il fornitore rifiuta si toglie.
  Si passa da `stripe_call` e `paypal_client` (`services/payments.py`): dieci
  secondi al massimo, e un rifiuto è un `ProviderError` (502) col motivo, non un 500.
  "Pagato" online lo scrive solo `_mark_paid` (`routers/payments.py`): una notifica
  ripetuta non annulla un rimborso. Test in `tests/test_slow_providers.py`.
- `/metrics` fuori dallo sviluppo vuole `METRICS_TOKEN`, sennò è un 404; il sito
  non parte con la `SECRET_KEY` scritta nel repository (`secret_key_problem` in
  `core/config.py`, controllata anche da `prepara_database.py`).
- **Il battito**: ogni cinque minuti il sito chiama il proprio `/health` dal
  dominio e, se è `ok`, lo dice a Healthchecks.io (`HEARTBEAT_URL`). Se smette,
  è Healthchecks.io ad avvisare su Telegram: l'unico avviso che non dipende né
  dal sito né da GitHub. **Acceso il 25/11/2026**: controllo `mull2five.it`,
  ogni 5 minuti più 10 di tolleranza, avvisi su Telegram e per email
  all'indirizzo dell'account Healthchecks.io. Il valore di
  `HEARTBEAT_URL` va incollato **senza a capo**: con l'a capo httpx rifiuta
  l'indirizzo e il battito tace, senza che Healthchecks.io veda niente.
- Sulle pagine di ricerca, da telefono, i filtri stanno dietro un pulsante
  (`js/facets-toggle.js`). DMARC del dominio acceso (`p=none`), DKIM c'era già.

Il 24 novembre è nata **l'app Android**, il 25 rifatta **nativa** (Kotlin e
Jetpack Compose, in `android/`): la prima, il sito dentro Chrome (TWA), "è
praticamente una pagina web". È **tutto il lato del giocatore**, senza rimandi
al sito (solo privacy e termini): ricerca con tutti i filtri e "vicino a me",
pagina del torneo e iscrizione, Scopri (negozi, circuiti, archivio delle liste
e metagame), risultati pubblici, le mie iscrizioni con il torneo dal vivo
(check-in, pagamento, lista, turno e tutti gli abbinamenti, risultato,
classifica, ritiro, ID Wizards), statistiche, le mie liste con l'editor,
segnalazioni, account (Google, profili dei figli con `X-Act-As`, esporta,
elimina) — sulla stessa API del sito. Dal 3 dicembre chi è nello staff ci
gestisce i tornei (`ui/manage`, la Regia sul telefono); crearli no, il back-office resta sul sito. Pacchetto `it.mull2five.app`, e `it.mull2five.app.staging` che parla
con lo staging. **L'accesso con Google dell'app** è un giro a sé con PKCE
(`/api/auth/google/app/start|finish|complete` in `routers/google_auth.py`):
Chrome non passa il cookie all'app, quindi la `/callback` rimanda a
`<pacchetto>://google?code=…` e il `code` si ritira solo col segreto dell'app.
"Collega Google" dall'account fa lo stesso giro con un biglietto
(`/api/auth/google/app/link` e `/link/finish`). I testi sono in `res/values*/strings.xml`; gli errori del server l'app li
traduce con `frontend/locales`, copiati a ogni compilazione. Un endpoint che
l'app usa (`data/Api.kt`, `Models.kt`) si allarga, non si cambia: l'app
installata resta indietro finché non si aggiorna. I link a `/event.html` (e i
QR) aprono l'app se `/.well-known/assetlinks.json` (`routers/site.py`) nomina
pacchetto e impronta: `ANDROID_PACKAGE` e `ANDROID_CERT_FINGERPRINTS` su Render.
Si compila con `android\compila.ps1` (JDK 17 e SDK da `android\strumenti.ps1`,
in `%USERPROFILE%\.bubblewrap`); gli strumenti dell'SDK restano alla 19.0,
perché dalla 23.0 `sdkmanager` è la "Android CLI", che non installa i pacchetti
ed esce con 0. Tutto in `docs/android.md`.

Il 25 novembre, tre richieste:
- **Ogni organizzatore ha il suo negozio.** Un torneo creato da chi non faceva
  parte di un negozio finiva in quello di default e usciva "a nome di
  Mull2Five". Ora `working_store` (`services/stores.py`) gliene apre uno col
  nome dell'account al primo torneo, evento o circuito; chi aveva già creato
  qualcosa lo riceve all'avvio da `seed_own_stores` (`db.py`), una volta, con
  tornei, eventi, circuiti, modelli e tag (`_OWN_ROWS`). Organizzatore lo si
  sceglie alla registrazione (tolto il 2/12, rimesso il 14/12/2026), e senza
  negozio il back-office si apre sul nome da dargli. Il negozio di default
  non è più di nessuno e non compare fra i Negozi. Test in
  `tests/test_own_store.py`. **Quando l'ultimo dello staff elimina
  l'account il negozio chiude** (`close_store`, schema `0017`): niente nome,
  profilo e sedi, fuori da elenco e sitemap, e i tornei in calendario si
  annullano con rimborsi e avvisi (`cancel_closed_store_tournaments`, anche
  nel giro dei dieci minuti). Dettagli in `docs/back-office.md`, "Negozio".
- **Le liste si guardano come su Melee** (`js/deck-view.js`): immagini ordinate
  per tipo e costo col sideboard a lato, testo per tipo, e una **grafica** 16:9
  o 1:1 da scaricare, disegnata su un canvas. Le carte le chiede **il server** a
  Scryfall (`POST /api/cards/lookup`, pubblico): la CSP non lascia al browser
  `api.scryfall.com`, ed è per questo che prima le immagini non comparivano.
- **La campanella**: lo storico delle notifiche (tabella `notifications`, schema
  `0015`), in un menu a tendina in alto (`js/inbox.js`) e nell'app. Ci finisce
  tutto quello che il sito dice da solo, **anche con le email spente**:
  quell'interruttore spegne le email, non la campanella. Il server salva il
  tipo e i pezzi della frase (`services/inbox.py`), la frase la scrive chi la
  mostra: un tipo nuovo vuole la sua frase in `phrase()` di `js/inbox.js` e di
  `notify/Inbox.kt`; l'app installata intanto usa `headline`, la frase del server.
  Dopo 90 giorni se ne vanno (`prune`, nel giro dei
  promemoria). **L'app** le mette fra le notifiche del telefono: WorkManager
  chiede ogni 15 minuti quelle nuove (`GET /api/notifications?after_id=`), e
  **con Firebase** il server la sveglia subito (`services/fcm.py`, schema
  `0016`, tabella `device_tokens`). Il messaggio di Firebase **non ha testo**,
  solo "c'è qualcosa": l'app scarica la campanella e scrive lei la frase, così
  a Google non passa niente. Il telefono si sveglia finché vale la sessione con
  cui si è registrato (`token_version`). Si accende con
  `android/app/google-services.json` (fuori dal repository) e
  `FCM_SERVICE_ACCOUNT` su Render; senza, resta il giro dei 15 minuti.
  **Acceso in produzione, provato il 01/12/2026**: la risposta a una
  segnalazione data dal sito è arrivata sul telefono in un secondo, con l'app
  chiusa.
  Firebase BoM 35.2: porta `kotlin-stdlib` 2.1.21, il Kotlin dell'app — una più
  nuova va provata prima.

Il 2 dicembre, dalla bacheca Trello:
- **Il risultato da confermare suona**: quando un giocatore segna il risultato,
  l'avversario riceve `result_to_confirm` nella campanella e sul telefono (solo
  lì, niente email). Il test del sito legge i tipi da `KINDS`: un tipo nuovo
  senza frase fallisce.
- **Il contratto app-backend è nella CI**: `tests/test_app_contract.py` legge
  `data/Api.kt` e i modelli dell'app e li confronta con lo schema OpenAPI. Una
  chiamata sparita o un campo rinominato rompono i test del backend, non l'app
  installata. Eccezioni volute in `ALLOWED_GAPS`, col perché.
- **L'APK si compila su GitHub** (`.github/workflows/android.yml`), solo quando
  cambiano `android/` o `frontend/locales/`: test dell'app e APK firmati con una
  chiave di debug usa e getta, fra gli *Artifacts* per 14 giorni. Google Play
  resta a `compila.ps1`. Gira su `develop`, **non su `main`**: Render pubblica a
  check verdi, e un 429 di Maven Central ai runner ha fermato il deploy.

Il 3 dicembre, privacy e classifiche:
- **Classifica finale e tabellone**: con una Top cut il piazzamento lo decide il
  tabellone (`rank_by_bracket` in `services/standings.py`), punti e spareggi sono
  quelli della svizzera, e `record` conta tutte le partite. `services/bracket.py`
  fa il tabellone classico (1 e 2 solo in finale, bye solo al primo turno): l'ordine
  degli incontri **si ricava dal tabellone, mai dal numero del tavolo**, e
  `/bracket` risponde già in ordine. Pagine e app non lo riordinano.
- **Abbinamenti svizzeri** (`services/swiss.py`): il turno che costa meno, con le
  ripetizioni evitate se si può e il caso a pari punti. Il sorteggio è riproducibile
  (`draw`): l'anteprima a mano è il turno che poi si crea, quindi le query da cui
  parte hanno sempre un `order_by`. I turni previsti contano anche i ritirati.
- **Account eliminato**: `leave_tournaments` annulla le iscrizioni future (anche dei
  figli) con le regole di `cancel_before_start`, e spariscono risposte, ID e tag.
  Un dato personale nuovo va tolto lì, aggiunto all'esportazione e scritto in
  `elimina-account.html` e `privacy.html`.
- **Liste pubbliche solo a torneo concluso**; tag e sospensioni per id solo per chi
  si è iscritto a un torneo del negozio (`known_players`). Test in
  `test_privacy.py`, `test_top_cut.py`, `test_swiss.py`, `test_bracket.py`.

Il 15 dicembre **nei link del torneo c'è un codice casuale**, non il numero:
`tournaments.public_id`, schema `0018`. Un link nuovo si scrive con
`Tournament.ref` (server), `tournamentRef` (`js/tournament-link.js`) o `publicId`
(app), mai con l'`id`; chi lo legge passa da `tournament_by_ref` e
`tournamentFromUrl`, che accettano anche il numero dei link vecchi. Col numero
restano i percorsi dell'API e gli `url` della campanella: l'app fino alla 2.0.1
legge solo quello. Test in `tests/test_tournament_links.py`.

Sempre il 15 dicembre, **correggere un risultato non rifà il turno dopo, ma lo
segna**: `rounds.outdated`, schema `0019`. La Regia, sul sito e nell'app, mostra
l'avviso e "Rifai il turno" (`rounds/regenerate`); con dei risultati non si rifà
più. Regole in `docs/regia.md`, "Rifare un turno"; test in
`tests/test_round_redo.py` e, per l'app, `RedoRoundTest.kt`.

Sempre il 15 dicembre, **i nomi delle carte diventano inglesi quando la lista si
salva**: `english_deck` in `services/card_names.py`, da cui passa ogni strada (giocatore,
staff, liste salvate, app). Legge i nomi stampati in ogni lingua e gli errori di
battitura; nel dubbio la riga resta com'è, e senza Scryfall la lista si salva lo
stesso. Un punto nuovo che salva una lista passa da lì. Scryfall tronca le ricerche
oltre i mille caratteri, e `/cards/collection` non trova "Fire // Ice" intero: si
chiede la prima metà. Nei test Scryfall è spento (`scryfall_spento` in
`conftest.py`). Regole in `docs/pubblico.md`, "Le mie liste"; test in
`tests/test_card_names.py`.

Sempre il 15 dicembre, una passata sul giorno del torneo:
- **Chi gioca lo decide `eligible_registrations`** (`services/pairings.py`): pagamento
  (`is_settled`: pagato, o niente da pagare), check-in e lista contano per entrare; chi
  ha già avuto un tavolo resta. `missing_to_play` dice chi resta fuori e perché, e
  l'avvio lo mostra prima (`GET /{id}/start-check`, `js/start-check.js`).
- **"Iscritti" si conta in un modo solo**: `counts_as_registered` / `registered_count`;
  i posti occupati sono `taken_seats` (`services/registrations.py`). Niente `count`
  nuovi sulle iscrizioni.
- **Una bozza è un 404** per chi non ci lavora (`visible_tournament`). Un torneo chiuso
  si riapre (`POST /{id}/reopen`), e lì i risultati li corregge solo l'organizzatore.
- Avvisi nuovi nella campanella: `changed` (data, ora o luogo) e `removed`.
- Una richiesta sopra i 2 MB è un 413 (`core/body_limit.py`); un errore senza testo lo
  scrive `statusMessage` in `session.js`, perché su HTTP/2 `statusText` è vuoto.
- **Con carta incassa il negozio, sul suo conto Stripe** (30/12/2026). Prima il
  pagamento passava dal conto della piattaforma (*destination charge*, conti Express) e
  le commissioni di Stripe le pagava lei: col 5% su una quota da 5 € ci rimetteva 8
  centesimi. Ora è un *direct charge*: ogni chiamata porta `stripe_account`, letto da
  `payment.payee` e non dal negozio, che intanto può averlo scollegato. Le notifiche
  arrivano dai conti di tutti i negozi: il pagamento si cerca anche per conto, o uno
  potrebbe dire pagata l'iscrizione di un altro, e all'indirizzo vero arrivano pure
  quelle di prova (`livemode`). La percentuale si chiede indietro solo se c'era: dove
  manca, Stripe può rifiutare tutto il rimborso. Senza conto collegato si paga al banco: la
  piattaforma non incassa per altri. I modi chiusi li dice `closed_methods`. PayPal è
  spento, perché trattiene una quota solo per i partner approvati.
  Il conto si apre con **Accounts v2** (`_stripe_v2`): con `stripe.Account.create` lo Stripe vero
  rispondeva di no, e quello finto dei test diceva sì. Un conto v2 si legge e si paga con le
  chiamate di prima, e manda lo stesso `account.updated`.
- **Un pagamento lento tiene il posto** (30/12/2026). Con SEPA o Multibanco Stripe chiude la
  pagina (`checkout.session.completed`, `unpaid`) e i soldi arrivano giorni dopo; il giro dei
  posti scaduti intanto cancellava iscrizione e pagamento, e l'incasso arrivava a vuoto, senza
  una riga nei log. Ora il pagamento diventa `processing`: lo salta chi libera i posti, chi
  rimette in lista d'attesa e "Togli chi non ha pagato", e il torneo si annulla invece di
  cancellarsi. `async_payment_failed` libera il posto e avvisa (`payment_failed`). Se i soldi
  arrivano per un'iscrizione annullata diventano un rimborso da decidere; se l'iscrizione non
  c'è più resta un errore nei log col conto e la pagina. I metodi offerti li decide Stripe,
  non il codice: l'utente li ha voluti tutti.
- **Gli oggetti di Stripe non sono dizionari**: niente `.get`, si legge con `_field`
  (`routers/payments.py`). I test con un dizionario al loro posto non lo vedono.
Test in `tests/test_tournament_day.py`.

Sempre il 15 dicembre, **le partite che mancano alla fine del turno** ("Partite ancora in
gioco: 3 su 8") in Regia, sugli schermi in sala, nelle Iscrizioni e nell'app: il conto è
`js/tables-left.js`, `Round.tablesLeft` nell'app, `matches_left` in `public-display`. Un bye
non conta, un risultato solo proposto sì. `public-display` dà turno, timer e conto anche con
gli abbinamenti privati, mai i nomi. L'app è alla **2.2.3** (`versionCode` 8; note di
rilascio in `android/play/scheda.md`); dalla 2.2.0 le liste con le immagini delle carte
(`ui/DeckView.kt`) e il link a Scryfall, che il server dà in `url` di `/api/cards/lookup`.
**EventLink non si automatizza** senza il permesso di Wizards: il perché è in `TODO.md`. Gli
iscritti passano da un file, in fondo a questa pagina.

Il 16 dicembre, dopo una simulazione di tornei veri, le regole nuove:
- **Chi arbitra un torneo non ci gioca**: `ensure_not_judge` ed `ensure_not_player`
  (`services/tournament_access.py`). Ogni strada nuova che iscrive, o che nomina un
  judge, passa da lì. Squalificare toglie dal torneo (`docs/regia.md`).
- **Una copia porta la struttura, mai i giocatori**: `_add_copies` in `tournaments.py`
  copia anche le domande. Un'impostazione tenuta in un'altra tabella va aggiunta lì.
- Gli slug nascono solo da `unique_slug` (`services/slugs.py`): tagliati, senza accenti.
- **Gli avvisi e gli errori dei moduli il sito li traduce a pezzi**: il server manda
  `text` e `params` (`services/warnings.py`, `core/validation.py`) oltre alla frase
  italiana intera, che è quella dell'app. Una frase nuova va nei quattro dizionari:
  lo controlla `tests/test_judges_and_copies.py`. Un errore con dentro un numero o un
  nome si alza con `Problem` (`core/problems.py`; `FieldProblem` nei validatori), mai
  con una f-string in `detail`: `tests/test_error_translations.py` le trova tutte.
- **I pagamenti li segna solo chi gestisce il torneo** (`mark-paid`), non i judge. Chi
  torna dopo un rimborso: "Reintegra", poi "Segna pagato", che riparte da un incasso al
  banco (`_collect_again`) e lascia nel registro quello vecchio.
- **`public-display` sta in cache nel processo** anche senza Redis (`in_process=True` in
  `core/cache.py`). Chi cambia quello che gli schermi mostrano chiama
  `cache_invalidate(f"public-display:{id}")`. Le altre cache restano spente senza Redis.
- Nei moduli: `OneLine` per i nomi, `Prose` per i testi, `Day` per le date, `WebAddress`
  per i siti (`schemas.py`). Test in `tests/test_desk_and_inputs.py`.

Sempre il 16 dicembre, **il sito sull'iPhone**: `iphone.html` spiega come aggiungerlo
alla schermata Home, e la campanella accende le notifiche a sito chiuso
(`js/push.js`, `services/browser_push.py`, schema `0020`). Ci arriva tutto quello che
finisce nella campanella, con la frase già scritta dal server: un tipo nuovo vuole la
sua anche in `headline()`. Il server chiama solo i servizi di notifica veri
(`PUSH_HOSTS` in `core/webpush.py`), perché l'indirizzo lo scrive il browser. Servono
`VAPID_PUBLIC_KEY` e `VAPID_PRIVATE_KEY` su Render: senza, il pulsante non c'è
(`docs/hosting.md`). Da `public/sw.js` non passano né l'API né gli altri siti.

Sempre il 16 dicembre, **un giocatore chiede di organizzare dal profilo** (Account →
"Chiedi di organizzare"): la richiesta è una segnalazione con `tickets.kind` =
`organizer` (schema `0021`), e l'admin la accetta da Segnalazioni → Ricevute. Chi
abilita un account passa da `enable_organizer` (`services/organizer_requests.py`), che
chiude la richiesta e avvisa. Il ruolo sta nel token: dopo un cambio lo rinnova
`syncRole` (`session.js`). Test in `tests/test_organizer_accounts.py`.

Il 17 dicembre, tre punti della verifica del codice:
- **Chi chiama Scryfall salvando una lista passa da `read_deck`**
  (`services/deck_check.py`), dopo un `db.commit()`: aspettando il proprio turno si
  teneva occupata una connessione, e con sedici liste insieme il sito si fermava per
  tutti. Quello che non si fa in tempo a tradurre lo finisce un thread dopo la risposta.
- **Un torneo mai avviato non si annulla più da solo se ha iscritti**: dopo tre
  giorni va fra i conclusi, senza rimborsi né avvisi ai giocatori, e il giorno prima
  chi lo gestisce lo sa (`services/never_started.py`, tipo `not_started`). Da quel
  giro i soldi non si muovono mai. Un concluso senza turni ha la classifica vuota.
- **Una domanda d'iscrizione con delle risposte si cancella solo se la pagina la
  nomina** in `removed` (`PUT /{id}/fields`). Un caricamento fallito non è un elenco
  vuoto: mai `.catch(() => [])` su quello che poi si salva.
- **Una lista coi nomi a metà lo dice il database**: `names_pending` su `decklists` e
  `saved_decks` (schema `0022`). Il thread che la finisce muore a ogni deploy, e anche
  Scryfall giù lasciava la lista in italiano per sempre: la riprende `finish_pending`
  (`services/deck_check.py`), dal giro di `main.py` un minuto dopo l'avvio e poi ogni
  dieci, per i tornei degli ultimi sette giorni.
- **La frase di un avviso la manda anche il server**: `headline` e `headline_params` in
  `GET /api/notifications`. L'app (dalla 2.2.1, `versionCode` 6) la usa per i tipi che
  non conosce, tradotta coi dizionari del sito: un tipo nuovo vuole sempre la sua frase
  in `phrase()`, ma l'app installata non resta più su "Notifica" finché non si aggiorna.

Il 21 dicembre, **home e pagina di accesso nuove**, in produzione dallo stesso giorno. La home sono carte, ognuna una frase con le parole da cambiare
(`js/hand.js`, `js/home-text.js`, `js/home-play.js`, `home.css`). Chi non è entrato vede
solo Gioca e Metagame, "Organizza" solo chi organizza. Una frase nuova è un `t()` intero
coi segnaposto, mai pezzi incollati: nelle altre lingue l'ordine delle parole cambia.
Dettagli in `docs/pubblico.md`, "Home".
Le tendine di tutto il sito aperte hanno il tema del sito (`appearance: base-select`,
in `styles.css`), dove il browser lo permette. Restano `<select>`, con due differenze: da
aperta il fuoco sta sull'`<option>` (si chiede con `closest('select')`, mai `matches`), e
la larghezza segue la voce scelta, quindi in una fila di righe serve un `min-width`.

Sempre il 21 dicembre, una passata sulle incongruenze. **Le
stesse cose si scrivono in un posto solo**: le date con `dayText`/`whenText` (`js/when.js`,
"ven 25 dic"), i posti con `seatsText`, le percentuali con `fmtPercent` (`js/catalog.js`).
Nell'interfaccia si dice "turno", mai "round", e le etichette non hanno emoji. Le tabelle
pubbliche da telefono diventano schede (`.events-table`, `.decks-table`, `.history-table`).
Le pagine della password sono in `js/password.js`, con lo stile dell'accesso.

**Nel back-office chi disegna una schermata comincia da `startDraw`** (`organizer-common.js`)
e dopo ogni `await` chiede se tocca ancora a lui: con la rete lenta la scheda lasciata a
metà si disegnava sopra quella nuova. Un riquadro caricato a parte guarda `isConnected`.
Test in `frontend/tests/organizer-events.test.js`.

Il 22 dicembre, tre regole:
- **Dei tornei si scrive per email solo a chi ha confermato l'indirizzo**
  (`services/recipients.py`, `users.email_confirmed_at`, schema `0023`): chi organizza ne
  iscrive di mai verificati, e chi si registra può scrivere quello di un altro. Un'email
  nuova ai giocatori passa da `reachable`; la campanella è per tutti. La conferma è
  morbida: l'account funziona subito, e il link lo manda `send_confirmation`
  (`services/email_confirmation.py`). Un'altra strada che passa dalla casella chiama
  `mark_confirmed`; un'email a chi non ha confermato comincia con `greeting`, senza il
  nome, che è un testo a piacere. Nei test chi si registra è già confermato: chi prova la
  conferma chiede `email_da_confermare`. Annunci per email: 10 al giorno a persona. Test
  in `tests/test_email_confirmation.py` e `tests/test_mail_recipients.py`.
- **Una rotta pubblica sul torneo passa da `visible_tournament`**
  (`services/tournament_access.py`), o risponde anche sulle bozze:
  `tests/test_draft_privacy.py` le trova da solo.
- **La RLS si accende solo dove manca**, con un `lock_timeout`: rifarla su tutte le
  tabelle a ogni avvio voleva il blocco di ognuna mentre il sito vecchio serviva.

Sempre il 22 dicembre, la stessa regola in ogni punto (`tests/test_same_rule_everywhere.py`):
- **Un caricamento fallito si dice con `showFailure`** (`js/load-failed.js`), con "Riprova":
  mai `.catch(() => [])` su un elenco che si mostra o da cui si decide. Dove "non c'è" è una
  risposta (401, 403, 404) c'è `orWhenMissing`.
- **Quello che cambia un torneo passa da `ensure_tournament_live`**: a torneo chiuso è un 409,
  e il pulsante non si mostra.
- **Il sorteggio parte da `draw(tournament, …)`**, col seme segreto `draw_seed` (schema `0024`),
  mai dal solo `id`. Nei test il seme è zero; chi lo prova chiede `sorteggio_vero`.
- Un CSV si scrive con `SafeWriter` (`core/csv_text.py`) o `csvCell` nel sito.
- **Le librerie Python stanno in `requirements.lock`** (Docker) e `requirements-dev.lock` (CI):
  una dipendenza nuova va in `pyproject.toml` e i due elenchi si rifanno (`docs/hosting.md`).

Sempre il 22 dicembre, **la velocità delle pagine**. I file erano già leggeri (50-100 KB): il
tempo se ne andava in richieste una dopo l'altra e in pagine che si spostavano mentre si
riempivano. Misurato con una rete da telefono sui dati veri: il torneo si completa in 1,2 secondi
invece di 1,8, e lo spostamento (CLS) nei Negozi passa da 0,99 a 0,01.
- La pagina di un torneo lo chiede intero con `GET /api/tournaments/by-ref/{ref}/detail`, che il
  server annuncia nell'intestazione `Link` di `event.html`. Classifica, tabellone e metagame
  partono insieme.
- Home e Metagame chiedono i primi dati dal `<head>` (`FIRST_DATA` in `vite.config.js`). Solo
  risposte uguali per tutti: la richiesta parte prima di sapere chi è entrato. Indirizzi diversi
  fra lì e gli script vogliono dire scaricare due volte: lo controlla `tests/test_page_speed.py`.
- **Il font in anticipo è stato provato e tolto**: su una rete lenta ruba il posto al CSS, e la
  pagina si vede più tardi.
- Font (30 giorni), logo (un'ora) e `/api/games` (un'ora) restano nel browser: prima si
  richiedevano a ogni pagina. Chi cambia `ENABLED_GAMES` lo vede dopo un'ora al massimo.
- `public/speculation-rules.json`: Chrome prepara l'HTML della pagina quando il puntatore si
  ferma su un link. Dal 24/12/2026 le pagine pubbliche le prepara intere (vedi in fondo).
- Da telefono il menu in alto sparisce già nel CSS, non quando arriva `site.js`: la testata si
  stringeva a pagina disegnata e tirava su tutto.

## Tabelle che scorrevano di lato (22/12/2026)

`styles.css` dava a ogni tabella `min-width: 760px`: su telefono e tablet i pulsanti in fondo alla riga
restavano fuori dallo schermo, e fuori da un `.table-scroll` si allargava la pagina intera. Il minimo è
stato tolto. Nel back-office le righe si impilano: `people` per persone, tappe, sedi, squadre e chiavi,
`slim` per classifiche e incassi, `players` per gli iscritti, che hanno sette colonne (fino a 1000px).
L'intestazione sparisce, quindi il nome della colonna sta in `data-label`. Scorre ancora, apposta, solo
la griglia dei matchup.

## Trenta persone insieme, e il back-office nel browser (23/12/2026)

- `tests/test_thirty_players.py`, solo su PostgreSQL: un server vero con 5 connessioni al database
  (più 5), come in produzione, e i limiti di richieste accesi con un indirizzo solo, come il Wi-Fi di
  un negozio. Trenta persone si registrano, si iscrivono a 28 posti, fanno il check-in, guardano il
  tavolo e scrivono i risultati, ogni volta tutte nello stesso istante. Non misura i tempi: cadrebbe a
  caso su un computer carico.
- `frontend/e2e/back-office.spec.js`: la giornata di un organizzatore, la correzione di un risultato,
  annunci e impostazioni, e i pulsanti dentro lo schermo da telefono. Le prove nel browser girano una
  alla volta (`workers: 1`), perché il database è un file SQLite solo.
- La prima ha trovato un errore: cambiando scheda subito dopo un risultato, la Regia si ridisegnava
  su una pagina che non c'era più. Chi disegna dopo un'attesa guarda `alive`.
- I test del sito hanno 20 secondi, non 5: il primo di un file ne carica tutti i moduli.

## File grandi divisi, solo spostando il codice (23/12/2026)

- `routers/tournaments.py` (da 1.994 righe a circa 700) tiene il torneo in sé. Fuori: `my_tournaments.py`
  (elenchi e storico di una persona), `tournament_copies.py` (copie, ripetizioni, modelli, calendario),
  `tournament_announcements.py`, `tournament_exports.py`, `tournament_staff.py`. Annullare e far
  scorrere la lista d'attesa, che chiama anche `main.py`, sta in `services/tournament_closing.py`.
- `routers/tournament_registrations.py` (da 1.721 a circa 750) tiene l'iscrizione e l'elenco. Fuori:
  `my_registration.py`, `tournament_desk.py` (banco, importazione, quote), `tournament_decklists.py`,
  `tournament_teams.py`, `tournament_penalties.py`; i controlli comuni in `services/signup_checks.py`.
- Nel sito: `organizer-admin.js` da `organizer-store.js`; `my-history.js`, `my-profiles.js`,
  `my-push.js` e `my-common.js` da `my-registrations.js`. Non in `organizer-common.js`: è una pagina
  del giocatore.
- Prima e dopo si sono confrontati rotte, schema OpenAPI e **chi risponde** a quasi 10.000 indirizzi:
  uguali. È l'ordine in `main.py` che conta, perché `/{tournament_id}` prende qualunque parola.
- Lasciati interi, apposta: `models.py`; `schemas.py`, che importano quasi tutti;
  `tournament_rounds.py`; `console.js`, che è quasi tutto dentro `mountConsole` con uno stato solo.

## La Regia a schede, e il risultato con un tocco (23/12/2026)

L'elenco dei tavoli è diventato un tabellone: una scheda per tavolo (`console-tables.js`) e il
punteggio sulla riga di chi vince. Prima si sceglieva e poi si salvava; ora il primo tocco scrive,
quindi una scheda che si muove sotto il dito segna il tavolo sbagliato. Le protezioni sono cinque:

- **Altezza costante**: una scheda segnata è alta come una da segnare, anche coi nomi lunghi.
- **Niente sparisce sopra o fra le schede**: "Cambia gli abbinamenti" e "Rifai il turno" si toglievano
  al primo risultato, e tutti i tavoli salivano di 50 pixel; nella vista judge spariva il tavolo intero.
  Ora si spengono, e il tavolo resta. Le prove guardavano solo l'altezza: va guardata la posizione.
- **Niente ridisegno a dito giù** (`pressing`, `drawLater`): si aspetta che il tocco finisca. Se
  l'HTML dei tavoli non è cambiato non si riscrive, e il fuoco della tastiera torna dov'era.
- **Pulsanti spenti** su quel tavolo mentre il risultato parte: un secondo tocco non conta.
- **Dalla risposta si prende solo quel tavolo**, e un elenco dei turni chiesto prima dell'invio si
  butta (`sending`, `sent`): una risposta in ritardo riapriva un tavolo già segnato.

"Genera il turno successivo" resta spento finché manca un risultato. Il tempo extra (+2′, +5′) sta
sotto ⚑ con gli altri strumenti dei judge. Un diario di ogni risultato non c'è: il sito registra le
correzioni, non ogni risultato scritto. Lo provano `console-board.test.js` e `back-office.spec.js`.

## La testata definitiva dal primo disegno (24/12/2026)

Aprendo una pagina si vedeva per un attimo la testata scritta nell'HTML: niente striscia, niente
"Accedi", "Organizza" per tutti, il menu su una riga. Poi arrivavano `site.js` e `catalog.js` e
cambiava tutto; con una finestra media la pagina scendeva di 47 pixel.

- `js/early.js` sta nel `<head>` e il browser lo aspetta. Disegna la testata appena è arrivata, con le
  funzioni di `js/page-frame.js`, le stesse che usano dopo `site.js`, `catalog.js` e `inbox.js`: due
  copie si sarebbero allontanate. Per restare piccolo (3 KB) importa solo `token.js`, `languages.js`
  e `page-frame.js`, mai `i18n.js` o `session.js`.
- Le parole nelle altre lingue le prende dai dizionari la compilazione (`FRAME_WORDS` in
  `vite.config.js`): una che manca ferma la build. Il testo della pagina sotto si traduce ancora dopo.
- Vite scrive solo moduli, che girano a pagina già vista: `early.js` si compila a parte, come script
  normale con il suo hash. Non è scritto dentro l'HTML perché la CSP non ammette script in pagina.
- Sta prima dei fogli di stile, e misura nel primo `requestAnimationFrame`, a stili pronti.
- Misurato con un telefono lento simulato, prima visita: qualcosa si vede 0,4 secondi dopo (1,6 contro
  1,2), ma la pagina vera 0,2 prima. Alla pagina dopo, sul computer, 83 ms invece di 142.
- Lo prova `online-smoke.spec.js`, tenendo fermi gli altri script.

## La pagina di accesso ferma mentre si carica (24/12/2026)

Il modulo scendeva di 118 pixel a pagina già disegnata, e da "Registrati" si vedeva prima quello per
accedere. Le cause erano quattro:

- **"Accedi con Google"** compariva alla risposta di `/api/auth/rules`. Ora c'è da subito e si toglie se
  il server non ha le credenziali: in produzione e sullo staging ci sono, quindi non si muove niente.
- **`login.html#registrati`** apriva la scheda giusta solo quando arrivava lo script. Ora lo fa
  `early.js`, con `js/auth-tabs.js`, lo stesso che usa `login-public.js`.
- **Il font di riserva** aveva due misure sole. Archivo si allarga col peso e Arial no: ora ogni fascia
  di pesi ha la sua, misurata su sei frasi (da 95,6% a 104,5%). Vale per tutto il sito.
- **Le immagini da condividere** (risultati e lista del mazzo) uscivano col font del dispositivo: una
  chiedeva «Inter», che il sito non ha mai avuto, l'altra `system-ui` (02/01/2027). Un canvas non si
  ridisegna quando il font arriva: ora prendono tutte e due `CANVAS_FONT` e aspettano `canvasFontReady`.
- **Un campo sotto i 16 pixel** fa ingrandire la pagina all'iPhone quando lo si tocca: lo era la lingua
  nelle pagine di accesso. Ora lo misura il collaudo (`suite/sizes.js`).
- **Le larghezze in `ch`** dipendono dallo zero del font: cambiavano all'arrivo di quello vero, e il
  testo andava a capo altrove. In quella pagina ora sono in `em`.

Resta, alla prima visita da computer, il titolo di "Registrati" che prende una riga in più: il modulo a
destra non si sposta. Nelle altre lingue il testo passa ancora dall'italiano, e può cambiare altezza.
Lo prova `online-smoke.spec.js`.

## Le altre lingue si vedono già tradotte (24/12/2026)

Il testo delle pagine è scritto in italiano e lo traduce `lang.js` quando arriva il dizionario, che
partiva per ultimo: per 0,1-0,4 secondi si leggeva l'italiano, poi il testo cambiava altezza.

- `early.js` mette `translating` su `<html>` e il contenuto resta nascosto (la testata no, è già
  tradotta). `lang.js` la toglie appena ha tradotto. Dopo 3 secondi si toglie comunque.
- Dizionario e font si chiedono subito: gli indirizzi li scrive `vite.config.js` sullo script
  (`data-en`, `data-font`). Così la pagina vera arriva prima di quando si vedeva quella in italiano
  cambiare, e il testo ha già il suo font.
- In italiano il font **non** si anticipa: provato, la pagina usciva 0,1 secondi dopo senza guadagno.

## Gli elenchi arrivano con la pagina (24/12/2026)

Tolta l'anteprima della testata si vedeva bene il resto: "Caricamento…" per 0,1-0,4 secondi su Circuiti,
Negozi, Eventi e sulle pagine di un negozio e di un circuito. I dati si chiedevano per ultimi.

- `FIRST_DATA` copre anche Circuiti e Negozi. Dove l'indirizzo dipende dalla pagina (`store.html?s=…`)
  lo compone `first-data.js`, chiamato da `early.js`. Il torneo lo anticipa già il server.
- **Chrome prepara la pagina intera, dati compresi**, quando il puntatore si ferma sul link
  (`prerender` in `speculation-rules.json`): al clic è pronta. Safari e Firefox lo ignorano.
- Una pagina preparata gira prima che qualcuno la guardi. In `site.js` visita, avvisi, rinnovo del
  token e notifiche passano da `whenOpened`. Pagine che fanno qualcosa da sole non si preparano:
  accesso, back-office, `event.html` con `iscriviti` o `pagamento`. Oltre un minuto si ricarica,
  perché i posti di un torneo cambiano.
- Playwright e gli strumenti di Chrome spengono la preparazione (`PrerenderingDisabledByDevTools`):
  per misurarla si lancia Chrome da solo e i tempi li manda la pagina.

## Una schermata sola, non due (24/12/2026)

Chiesti prima i dati, il cambio si vedeva ancora. Due cause, trovate solo passando **da un link** e da
collegati: le prove aprivano la pagina dall'indirizzo, da visitatore.

- **La testata saltava di 48 pixel** fra 761 e 1023 (menu su una riga, poi su due). `early.js` la misurava
  in `requestAnimationFrame`, ma il passaggio animato fra le pagine disegna un fotogramma prima. Ora si
  misura in `pagereveal`; dove non c'è, resta l'altro.
- **"Caricamento…" si vedeva** da collegati in quasi tutte le pagine (60-650 ms) e a ogni scheda del
  back-office. Anticipare non basta: i dati di chi è collegato vogliono il token.

**Resta a schermo la pagina di prima finché la nuova ha i suoi dati.** `early.js` mette `waiting` su
`<html>`; `styles.css` tiene ferma l'immagine della pagina vecchia dentro il passaggio animato;
`first-view.js` conta le richieste che passano da `request()` e toglie `waiting` quando sono finite. La
testata è già quella nuova, quindi la voce del menu si accende al clic. Oltre 0,7 secondi si apre comunque.

- **Nascondere la pagina nuova non funziona**: con `opacity: 0` si vede il vuoto. L'hanno detto i
  fotogrammi (`Page.startScreencast`), non i numeri presi dentro la pagina, che sembravano a posto.
- `early.js` è compilato a parte: se importa `first-view.js` ne ha una copia sua, sempre a zero richieste.
- Senza passaggio animato (Firefox, animazioni spente, pagina aperta da fuori) il segnaposto con la
  classe `arriving` si vede solo dopo 0,8 secondi, le schede finte dopo 0,4.
- **Il permesso (`@view-transition`) sta anche in testa a ogni pagina** (`vite.config.js`). Solo in `styles.css`
  non bastava: col foglio in ritardo di 0,3 secondi Chrome annullava 3 passaggi su 6 («opt-in disabled»),
  e sul sito vero 2-3 su 10. Con la riga nella pagina, nessuno.
- Back-office: `panelWaits` lascia la scheda di prima, che non si può toccare, e scrive "Caricamento…"
  dopo 0,4 secondi. La Regia chiede le sue sei cose insieme, non più una dopo l'altra.
- **Due filtri premuti in fretta** (Metagame ed Eventi): la risposta del primo, arrivata per ultima, copriva
  quella del secondo. Ogni `run()` ha il suo numero (`_runs`) e chi non è l'ultimo non disegna niente.
- **Frasi rimaste in italiano nelle altre lingue** (24/12/2026): il test guardava solo `t()` e `tr()`. Quelle
  mostrate senza (`toast`, `placeholder`, `Error`, i pezzi di pagina) le traduce `i18n.js` da sé, ma solo se
  sono intere e nei dizionari: `Lista di ${nome}` non lo è mai. Ora `tests/translations.test.js` legge anche
  quelle, e chi ha un valore in mezzo deve passare da `t()` col segnaposto.
- "Risultato inviato … in attesa di conferma" era un'etichetta che non va a capo, e da telefono allargava la
  pagina: una frase in un'etichetta vuole anche `phrase`.

## Le email nella lingua di chi le legge (24/12/2026)

Partivano in italiano per tutti, anche a chi usa il sito in tedesco. Ora l'account ha `language`
(migrazione 0026), vuota finché il sito o l'app non la dicono: vuota vale italiano, come prima.

- La dice `tellLanguage` (session.js, e `AppContainer` nell'app): una volta sola per browser e account,
  finché lì non cambia. Vince l'ultima scelta: se ogni pagina la ripetesse, il computer in italiano
  rimetterebbe l'italiano a chi sul telefono ha appena scelto un'altra lingua.
- La registrazione la manda col modulo, perché l'email di conferma parte subito; «Password dimenticata»
  pure, ma vale solo se l'account non ha ancora la sua.
- I testi stanno in `say("…")` (services/email_texts.py), con dizionari a parte da quelli del sito: quelli
  li scarica ogni browser, e queste frasi non le mostra mai. `tests/test_email_languages.py` le raccoglie
  dal codice: una frase nuova senza traduzione, o una traduzione che non serve più, rompe il test.
- Gli annunci restano come li ha scritti chi organizza. Gli avvisi tecnici su Telegram sono in italiano.

## Il codice minimo, da ponytail (25/12/2026)

La scala di `AGENTS.md` viene da ponytail 5.4: è il suo testo di regole, tradotto e adattato. Fuori sono
rimasti i livelli e la chiusura dei messaggi, perché qui c'è già lo schemino. Il plugin non è installato:
aggiunge script che girano a ogni sessione e un registro dei consumi, e le regole funzionano senza.

## Tre repo lette, e cosa ne è rimasto (25/12/2026)

- **unslop**: l'elenco dei difetti, in `docs/pubblico.md`. Fuori i toni grigi, i pesi leggeri e i colori usati
  poco: qui il colore pieno per parte del sito è una scelta. Fuori anche le immagini generate e i video.
- **Elephant-Goldfish**: il piano riletto a mente fresca, in `AGENTS.md`. Fuori i revisori in fila: sono
  subagenti, consumano dallo stesso limite e si usano solo se li chiede l'utente.
- **Agent Reach**: due regole per leggere dal web. Il programma non è installato: legge i social con gli
  accessi di chi lo usa, da un browser suo, e al progetto non serve.

## Quattordici plugin letti, e cosa ne è rimasto (25/12/2026)

Qui sono entrate solo le regole che mancavano; l'agente universale, che lavora su qualunque progetto, le ha tutte.

- **Superpowers, Code Review, Security Guidance**: «Un difetto comincia dalla causa», in `AGENTS.md`. Fuori
  l'obbligo di scrivere sempre prima il test e i revisori in fila, che sono subagenti. Security Guidance non è
  installato: a fine turno manda le modifiche a un altro modello, e consuma dallo stesso limite.
- **Design**: la riga sui messaggi, in `docs/pubblico.md`. L'accessibilità c'era già, e più precisa.
- **Già coperti**: Feature Dev dal piano, Code Simplifier dal codice minimo, Frontend Design dalla grafica
  scelta, CLAUDE.md Management dalla regola delle 200 righe, Playwright da `frontend/e2e/`, GitHub da `gh`.
- **Non servono qui**: Context7 è un servizio esterno (basta la documentazione ufficiale), vidIQ è per
  YouTube, Marketing e Finance non riguardano il codice.

## Le regole nuove provate su lavoro vero (25/12/2026)

Un controllo su back-office, Regia, Iscrizioni e profilo. Le misure automatiche non hanno trovato niente;
guardare le immagini due difetti, e riaprire le pagine **col server in errore** gli altri tre: «Le mie liste»
diceva «Nessuna lista salvata» a chi ne aveva. Da qui la riga in `AGENTS.md`.

- **Un "codice 0" che non aveva provato niente**: le prove nel browser non erano partite, perché con tre suite
  insieme il loro server non si accendeva in tempo. Si guarda quanti test sono girati.
- **La prova della testata cadeva a caso**: misurava prima del primo disegno, quando `early.js` non aveva ancora
  misurato. Ora aspetta un `requestAnimationFrame`. Il sito era giusto.
- **Lo stesso per il salto della testata** (30/12/2026): guardava quanto si muove tutta la pagina, e su Negozi i
  filtri spingono giù il resto mentre è ancora nascosta. Ora conta solo se è la testata a cambiare riga.
- **X e "Annulla" inviavano** (30/12/2026): nelle tre finestre dell'account erano pulsanti d'invio, e il modulo
  ascolta `submit`. Coi campi pieni "Annulla" cambiava la password. Dove si ascolta `submit`, chi chiude è
  `type="button"` con `data-close`; così Invio preme il pulsante giusto.

## Il sito chiuso per lavori (25/12/2026)

`MAINTENANCE=true` su Render: `closed_for_maintenance` (`main.py`) risponde 503 a pagine e API, `maintenance.html`
è la pagina. Quello che deve restare raggiungibile sta in `OPEN_IN_MAINTENANCE`. La procedura è in
`docs/comandi.md`, sezione 3.

- **Non la modalità di Render come strada normale**: chiude anche i webhook e `/health`, e vuole la pagina
  ospitata su un altro servizio. Resta per quando sono giù server o database: lì la variabile non arriva,
  perché il riavvio aspetta il database (`prepara_database.py`).
- **Non un interruttore nel back-office**: vorrebbe una tabella, una schermata e il database acceso.
- **Nessun ingresso per l'admin**: la sessione sta nel browser e non viaggia con l'apertura di una pagina.
- **I giri automatici sulle iscrizioni stanno fermi**: a sito chiuso si perderebbe il posto senza poter pagare.
- La pagina non carica `site.js`: chiede dati all'API, che è chiusa. La campanella che `early.js` disegna a chi
  è entrato lì non risponderebbe, e `app.css` la nasconde.

## Il blocco con tante persone insieme (26/12/2026)

La prova di carico (`.\m2f carico`) ha visto il sito fermarsi a 300 telefoni con la CPU a riposo. Ogni passo di
una richiesta `def` gira in uno dei 40 lavoratori di anyio. Una richiesta prendeva la connessione per riconoscere
chi la fa, la teneva e tornava in fila per un lavoratore; ma i 40 erano tutti fermi ad aspettare una delle 10
connessioni. Nessuno si muoveva fino all'errore dopo 30 secondi, e poi ricominciava.

- `get_db` passa da `_turn`, con `max_concurrency` di FastAPI: chi aspetta il turno non occupa un lavoratore. Sta lì
  e non in un middleware, perché FastAPI legge il corpo prima: chi spedisce piano non occupa un posto.
- **30 e non 10**: basta stare sotto i 40 lavoratori. Con 10 posti dieci pagamenti lenti fermerebbero tutti, e sotto
  carico 30 e 10 rendono uguale.
- Dopo 15 secondi in fila, 503. Senza, a fine assalto il sito lavorava ancora un minuto e mezzo per telefoni che
  avevano già rinunciato. `request.is_disconnected()` è stato provato e tolto: dal vivo non cambiava niente
  (dal codice di Starlette sembra che i middleware `http` nascondano la disconnessione: non misurato), e su un `POST` può mangiare
  il corpo che la notifica di Stripe legge dopo.
- **La capienza non cambia**, resta la CPU: con 0,5 CPU circa 100 persone. A 200 si passa da 0 a 15-17 risposte al secondo.
- `tests/test_many_people.py`: 300 richieste insieme su 10 connessioni. Senza il limite, 270 errori.

## Il limite generale era spento (26/12/2026)

Uscito dalla prova di carico: 700 richieste su 700 accettate, con 600 al minuto scritto nel codice. `slowapi` 0.1.10
cerca la rotta nell'elenco dell'app, ma FastAPI 0.168 tiene ogni router incluso in un involucro (`_IncludedRouter`);
non trovandola, lasciava passare tutto. I limiti col decoratore funzionavano, e nessun test guardava quello generale.

- Ora è `within_general_limit` (`security.py`), una dipendenza di tutta l'app: gira dopo la scelta della rotta e non
  dipende da come FastAPI le tiene. `SlowAPIMiddleware` e `default_limits` sono tolti; i decoratori restano.
- **Per account in tutto, per rete e per modello di rotta**: solo per rete avrebbe fermato una sala da 300 telefoni. Il
  modello (`/tournaments/{id}`) e non l'indirizzo, sennò chi prova tutti i numeri avrebbe un conto nuovo ogni volta.
- Chi usa tante reti insieme passa lo stesso: lì serve Cloudflare, non questo.

Il 29 dicembre, i tornei mai avviati:
- **Tre giorni dopo la data si cancellano** (`services/never_started.py`), come ha
  chiesto chi gestisce il sito. Dal 17 dicembre quelli con iscritti andavano fra i
  conclusi, e un torneo di prova con un iscritto e nessun turno è finito in home fra
  gli ultimi giocati; da concluso non si poteva più eliminare. Resta la regola di
  allora sui soldi: con una quota pagata si annulla, senza rimborsi automatici e senza
  scrivere ai giocatori. Chi ha giocato altrove lo chiude a mano. La cancellazione è
  una sola, `erase_tournament`, usata anche da "Elimina".
- **Mai senza l'avviso del giorno prima**: la data si può cambiare in una passata, e con l'anno
  sbagliato il torneo spariva con gli iscritti entro dieci minuti.

Il 31 dicembre, due risultati scritti insieme:
- **Il tavolo si blocca prima di leggerlo** (`with_for_update`). Una prova su PostgreSQL era caduta una volta
  sola; cercando il perché è uscito di peggio: il banco scrive 2-0 mentre un giocatore conferma 0-2, ognuno
  salva solo il numero che ha cambiato, e resta **2-2 vince A**, con due risposte 200. Ora il secondo aspetta
  il commit del primo e rilegge. Vale anche per ritardi, sconfitte a tavolino e correzioni.
- Le proposte aperte si leggono **dopo** il tavolo: `confirm-report` faceva il contrario, e poteva confermare
  un referto già superato. SQLite non se ne accorge: lì le scritture vanno già in fila.

## Le fondamenta dei tavoli da quattro (31/12/2026)

Commander si gioca in quattro, e tutto il codice dava per scontati due posti. Questa è la prima parte: chi usa il
sito non vede niente di diverso, e nessuno può ancora creare un torneo a quattro.

- **Lo schema** (`0027`): terzo e quarto posto e `winner_seat` sul tavolo, `table_size` e i punti sul torneo. I tornei
  che c'erano restano a due posti e a 3 punti. `D` in `result` vuol dire patta, quindi chi vince non si scrive `C` o `D`.
- **Un posto solo per chi siede al tavolo**: `Pairing.seated`, `seated_ids`, `has_seat` nelle query e `with_players` per
  caricarli. Prima ogni file scriveva a mano le due colonne; `tests/test_tables_of_four.py` cerca chi lo rifà.
- **I conti** stanno in `services/multiplayer.py`, e per ora li usano solo i test. Regole dal «Multiplayer Tournament
  Addendum» di TopDeck: 5 punti la vittoria, 1 la patta, percentuali mai sotto il 20%, una finale patta la vince chi
  è messo meglio. Più tavoli da tre invece di lasciare qualcuno fermo è una scelta nostra.

**La seconda parte, il server** (31/12/2026): un torneo a quattro si crea, si gioca e si chiude dall'API. Regia, pagine e
app non lo mostrano ancora, quindi `COMMANDER_TABLES_ENABLED` è acceso solo sullo staging.

- **Il risultato** è `winner_seat`: il posto di chi ha vinto, 0 se è patta. Sul tavolo diventa `W` (o `D`). L'app di
  oggi manderebbe un 2-0 fra i primi due: si rifiuta con un 409 che dice di aggiornarla.
- **Chi legge un risultato** usa `Pairing.winner_id` e `outcomes`. I circuiti contavano come pareggio tutto quello che
  non era `A` o `B`: una vittoria a quattro sarebbe stata una patta per tutti.
- **Sconfitta a tavolino**: esce uno solo e gli altri continuano, quindi non è un risultato. Sta in `lost_seats`
  (`0028`): in caso di patta a lui va la sconfitta, e se resta uno solo ha vinto.
- **Una finale patta** si scrive subito come vittoria del meglio classificato, così piazzamento, tabellone e circuiti
  non devono ricalcolare chi era.
- **Il tabellone** è la finale a quattro, o i primi 16 in quattro tavoli: non passa da `bracket.py`, che è a due.
- La matrice dei matchup salta questi tavoli: non è un mazzo contro un altro.

**La terza parte, la Regia** (31/12/2026): il tavolo da quattro si vede e si segna in Regia, negli abbinamenti a mano,
nel tabellone e sullo schermo in sala. Mancano le pagine del giocatore e l'app.

- **Chi siede e chi ha vinto**, nel sito, lo dice `table-seats.js`. Il risultato è una parola sola, `2-1` in due e `w3` in
  quattro: così conferma, correzione e secondo tocco passano dallo stesso codice.
- **Annullare una sconfitta a tavolino** (`DELETE …/lost-seats/{id}`) non riammette chi era stato ritirato: in una
  prima versione lo faceva, ma avrebbe rimesso in gara anche chi si era ritirato da solo. C'è già «Reintegra».
- **L'opzione** nel modulo la accende `tables_of_four` di `/api/games`: dove l'interruttore è spento non compare.

**La quarta parte, il giocatore** (01/01/2027): home, «Le mie iscrizioni», storico e tabellone pubblico. Manca l'app.

- **Chi ha vinto si sceglie nella finestra di sempre**, non con un tocco: il risultato inviato non si modifica, e un dito
  sbagliato varrebbe per quattro. Lo conferma uno qualunque degli altri.
- **La home dice il posto**, non i tre nomi, nella frase grande: a quel corpo tre cognomi non ci stanno. I nomi sono sotto.
- Il tabellone pubblico aveva i suoi stili in `office.css`, che quella pagina non carica: ora sono in `app.css`.

**La quinta parte, l'app** (01/01/2027, nella 2.2.9): il giocatore, chi arbitra e il tabellone. L'interruttore in
produzione si accende quando i giocatori l'hanno installata: la 2.2.8 mostra due nomi e il server le rifiuta il 2-0.

- **Chi siede e chi ha vinto**, nell'app, lo dicono `seated`, `seatOf` e `savedResult` di `Pairing`, come `table-seats.js`.
- A due, un risultato scritto dal banco diceva «Risultato confermato: A»: ora è il punteggio, dal proprio lato.

## I tornei sul sito del negozio (01/01/2027)

Dal confronto con TopDeck: un calendario `.ics` per negozio e un riquadro da incollare nel suo sito.

- **Il riquadro è una pagina scritta dal server, senza script.** Una pagina fatta come le altre avrebbe portato
  `localStorage`, sessione e `sw.js` dentro il sito di un altro, e alcuni browser lì li bloccano. Così non
  legge e non salva niente, e la sua CSP (`default-src 'none'`) glielo vieta comunque.
- **È l'unica pagina incorniciabile.** `security_headers` mette `frame-ancestors 'none'` e `X-Frame-Options` a
  chi non porta una CSP sua: un 404 o un errore del riquadro restano chiusi come tutto il resto.
- Google Calendar non mostra il campo `URL` di un evento: il link al torneo sta anche nella descrizione.

## Chi segue un negozio (01/01/2027)

Dal confronto con TopDeck. Un avviso nella campanella, e basta: l'email settimanale può valere come promozione,
e aspetta il legale.

- **Al negozio si dice quanti, mai chi.** I nomi non gli servono, e sarebbero un dato personale in più da spiegare.
- **Si aspetta che il negozio abbia finito** (`QUIET`, venti minuti): chi crea cinque tornei di fila mandava cinque
  avvisi, e uno sbagliato e annullato subito ne mandava uno per niente.
- `followers_told_at` sta sul torneo: l'avviso parte una volta sola anche dopo un riavvio. La migrazione 0029 la
  riempie per i tornei già pubblicati, che non sono una novità.

## Il canale Discord del negozio (01/01/2027)

Dal confronto con TopDeck. Il webhook del canale e non un bot: il bot va tenuto acceso e chiede permessi sul server.

- **Si accetta solo `discord.com`**, e si salva "id/token", non l'indirizzo: così il server non può essere mandato a
  chiamare un altro sito.
- **Chi ha l'indirizzo scrive nel canale**: non torna al browser, e nei log va il tipo dell'errore, mai il testo, che
  in httpx può contenere l'indirizzo.
- **Dopo un 404 non si richiama** (`GONE`): la documentazione di Discord dice che insistere porta a un blocco, che
  sarebbe del nostro server, quindi di tutti i negozi.
- **`allowed_mentions` vuoto**: un torneo chiamato "@everyone" avrebbe avvisato tutto il server del negozio.
- **Niente nomi di giocatori**: un canale lo legge chiunque, e a Discord non servono.

## I link del negozio con il canale (01/01/2027)

Dal confronto con TopDeck: il negozio sa quante visite e quante iscrizioni porta Instagram e quante il volantino.

- **Il canale resta nell'indirizzo** (`&da=`), dalla pagina del negozio al torneo e oltre l'accesso col `next`. Niente
  cookie né `sessionStorage`: salvare qualcosa per le statistiche vorrebbe il consenso.
- **Mai sull'iscrizione**: il canale accanto a una persona sarebbe un dato personale. Per questo chi paga online
  conta quando prende il posto, e chi poi annulla non si toglie.
- **Elenco fisso di canali** (`store_channels.py` e `store-channels.js`, un test li confronta): l'indirizzo lo scrive
  chiunque, e con un testo libero chiunque avrebbe scritto nel back-office di un negozio.
- **L'app Android apre i link dei tornei e non manda il canale**: quelle visite e iscrizioni non si contano.

## Il girone (01/01/2027)

Dal confronto con TopDeck, per le serate piccole. L'utente ha scelto cosa succede a chi si ritira: le partite giocate
restano, e chi doveva ancora incontrarlo vince.

- **Il calendario non è salvato**: si ricalcola a ogni turno da chi sedeva al primo, col seme del torneo. Per questo
  nessuno entra dopo e gli abbinamenti non si scrivono a mano: cambierebbero anche i turni già giocati.
- **La fase del turno resta `swiss`**: classifica, circuiti, app e API non hanno niente di nuovo da imparare.
- **Un girone già iniziato va avanti anche in due**, o due ritiri bloccherebbero chi è rimasto.

## I modelli che perdevano le impostazioni, e la top cut automatica (01/01/2027)

- **La causa**: il modulo di un evento nuovo mandava solo i campi che mostra. Il modello salvava tutto, e struttura,
  turni, check-in, rimborsi e descrizione restavano indietro senza dirlo. Ora il modello sta sotto e il modulo sopra
  (`keptFromTemplate`): un campo nuovo in `TEMPLATE_FIELDS` arriva da solo.
- **Top 4 fino a 16 giocatori, Top 8 da 17**, chiesto dall'utente. Nel database è `top_cut_size = 0`; l'API manda
  sempre un numero vero, sennò l'app già installata avrebbe letto zero, e accanto `top_cut_auto`.
- **I tornei già creati** con una Top 8 la tengono: non si distingue quella scelta da quella di partenza di allora.

## Le liste incollate da Moxfield (01/01/2027)

- **Le etichette** in fondo alla riga (`1 Sol Ring (CMR) 472 #Ramp`) finivano nel nome, e la carta risultava
  sconosciuta. Si tolgono nei tre punti che leggono una lista: `decklists.py`, `deck-view.js`, `DeckLines.kt`.
- **L'import dal link non c'è**: non risulta un'API pubblica di Moxfield. Si fa solo col loro permesso.

## I biglietti (01/01/2027)

- **Un biglietto per iscritto**, non un carrello di extra: il pagamento resta uno, e il rimborso intero. La quota è
  il biglietto di base, così un torneo senza biglietti e l'app già installata non cambiano.
- **Lo sconto è sulla quota**, non sulla cena: lo decide `amount_due`, con tutto il resto del prezzo.
- **Il prezzo non si modifica**, e un biglietto preso si chiude invece di cancellarsi: il conto di chi si è iscritto
  si rifà ogni volta da lì.
- **Cambiare biglietto** chiude prima la pagina di pagamento aperta, che ha la cifra di prima. Se non si riesce a
  chiuderla non si cambia.
- **Chi aspetta in lista conta** fra i presi: quando entra, il biglietto che ha scelto c'è.
- Nel codice sono `EntryOption`: «ticket» sono già le segnalazioni.

## Il file per EventLink (01/01/2027)

- **Nessuno script**: il sito prepara un CSV e lo carica una persona con la funzione di EventLink, *Invite List
  Import* (guida del WPN). Entrare in EventLink con uno script resta vietato.
- **Il formato è quello provato dall'utente** su EventLink: una colonna, senza intestazione, UTF-8 senza BOM, nomi
  senza virgolette. Per questo non passa da `csvCell`: virgole e segni da formula si tolgono dal nome.
- **I doppioni li rifiuta EventLink**: una seconda email uguale va col nome, due nomi uguali prendono un numero.
- **L'email di Mull2Five non si usa mai** al posto di quella Wizards: l'hanno data a noi, non a loro.
- Da provare: se EventLink accetta il file anche in un evento già creato. Finché non si sa, la finestra dice di
  caricarlo mentre lo si crea.

## L'Elo personale (01/01/2027)

- **Non si salva, si rifà da capo** (`services/elo.py`) dalle partite dei tornei chiusi: una correzione o un torneo
  riaperto cambiano tutto quello che viene dopo, e una tabella sarebbe da rifare ogni volta. Resta in memoria cinque
  minuti. Regge circa 50.000 partite, poi serve una tabella.
- **Ognuno vede solo il suo**: sta in `/me/elo`, mai in `public-history`, che legge chiunque. Niente variazione partita
  per partita: da quella si risale al punteggio dell'avversario. Una classifica pubblica aspetta il legale.
- **Lo 0-0 è una patta concordata** e non conta; l'1-1 a tempo scaduto sì. Una sconfitta a tavolino scritta in Regia
  come un 2-0 normale, senza la penalità, non si distingue e conta.
- **Gli ospiti contano come avversari**, sennò al banco sparirebbero tante partite. I profili dei minori non hanno un
  Elo da leggere finché il legale non risponde.
- **Da 10 partite** perché con meno il numero sbaglia di oltre 100 punti.

## La scheda «Arbitra» nell'app (01/01/2027)

- **Si vede solo con un torneo in corso** in cui si lavora: lo ha chiesto l'utente. A chi gioca e basta una quinta
  scheda ruberebbe posto alle altre quattro. Per questo «Tornei da gestire» resta in Iscrizioni.
- **La squalifica è di capojudge e organizzatore**, e lo decide il server: prima la rotta l'accettava da tutto lo
  staff, e solo le schermate non la offrivano.
- **Le liste chi arbitra le legge a torneo in corso**, non prima: fino all'inizio un judge saprebbe cosa giocano tutti.
  Lo scorekeeper conferma risultati e non le legge.
- **Chi arbitra una manifestazione** aveva i permessi su ogni tappa ma non le trovava nell'elenco: `/tournaments/mine`
  guardava solo le nomine sul singolo torneo.
- **Una chiamata resta una chiamata** anche se intanto qualcuno propone un risultato (`callsJudge`): lo stato del
  tavolo mostra il risultato proposto, e la chiamata si perdeva.

## La privacy dice quello che il sito fa (02/01/2027)

La revisione dell'informativa prometteva cose che il codice non faceva. Da allora:

- **Il profilo di un figlio si elimina sempre**, anche a torneo in corso. Prima con un'iscrizione
  rispondeva 409. Account e profilo passano dalla stessa `_erase` (`routers/auth.py`).
- **Una segnalazione chiusa si cancella dopo due anni** (`services/tickets.py`). Il giorno di chiusura è
  `updated_at`: una chiusa non si tocca più, e `keep` la mette da parte senza spostarlo.
- **La posizione sul sito è arrotondata a due decimali**: prima erano quattro, una decina di metri, e la
  pagina la chiamava «approssimata».
- **`scripts/anonimizza.py` era fermo a settembre**: una copia nuova avrebbe portato nello staging account
  Google, telefoni veri e canali Discord, dove lo staging avrebbe scritto. Ora ogni colonna di testo sta
  in un elenco, e `tests/test_scripts.py` cade se ne nasce una nuova.
- **L'avviso in basso** ritorna a chi l'aveva chiuso quando l'informativa cambia: si scrivono versione e
  data in `js/privacy-notice.js`, prima che valga.
- Nei dati scaricati il motivo di una sospensione non c'è: il sito dice di chiederlo al negozio.
- **Un account lo elimina anche l'admin**, su richiesta: la pagina prometteva «lo eliminiamo noi», e si
  poteva fare solo a mano sul database. Passa da `delete_account`, la stessa di chi lo fa da sé. Nei
  registri del server vanno i numeri dei due account, mai l'email.

## Il tavolo in cima nell'app, e un menu solo nel back-office (02/01/2027)

- Nell'app, a torneo in corso, il tavolo stava a metà schermo sotto il riquadro grande del torneo. Ora la testa è
  `LiveHead`, bassa, e vale solo per chi sta giocando (`MyTournament.live`): prima dell'avvio, da ritirati e a
  torneo finito la pagina è quella di prima.
- Il conto alla rovescia è lo stesso della Regia (`Countdown`), e per un tavolo somma il tempo in più
  (`Round.secondsLeft`): con l'ora di fine del turno chi aveva cinque minuti in più non lo sapeva.
- Da TopDeck non si sono presi il punteggio con più e meno (si arriva a risultati impossibili), il ritiro accanto
  a «Chiama il judge» e la lista dell'avversario.
- Il back-office aveva due menu uno sopra l'altro, con Eventi e Circuiti in tutti e due. Le sezioni ora stanno nel
  menu della testata, al posto di quello del sito, e sono link: Ctrl e clic le apre in un'altra scheda.

## I testi legali in cinque lingue (02/01/2027)

- Privacy, termini, cookie ed eliminazione dell'account erano solo in italiano, e `translate="no"` impediva anche
  al traduttore del browser di leggerli. Ora la pagina contiene un `<article class="legal" lang="…">` per lingua, e
  il CSS mostra quello della lingua scelta: niente richieste in più, e senza script si legge l'italiano.
- Non stanno nei dizionari, che si caricano in ogni pagina e traducono frasi intere: qui ci sono collegamenti e dati
  da riempire in mezzo alla frase. `i18n.js` salta quello che ha un `lang` suo.
- **Chi cambia il testo italiano cambia anche gli altri quattro**: `legal-pages.test.js` confronta punti,
  collegamenti, date e numeri. Il senso delle frasi non lo può controllare nessun test.
- Fa fede l'italiano, e una nota in cima lo dice. «Utente eliminato» resta in italiano: è il nome che si legge
  davvero nelle classifiche.
