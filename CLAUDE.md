# Mull2Five — istruzioni per chi lavora qui

Piattaforma per tornei di carte: ricerca eventi, iscrizioni, pagamenti, turni,
abbinamenti, liste dei mazzi. Live su **https://mull2five.it** (dal 23/11/2026;
`mull2five.onrender.com` rimanda lì, tranne API e webhook) su Render, Docker,
piano 0.5c-512mb, con PostgreSQL su Supabase, tutti e due a Frankfurt. Dominio e DNS su register.it.
Repository **pubblico**, deploy automatico al push. Due rami, due ambienti:
`develop` → staging (`mull2five-staging.onrender.com`, con un progetto Supabase
suo), `main` → produzione. Si lavora su `develop`, si guarda lo staging, si fonde
in `main`: **il push su `main` è l'unico gesto che tocca il sito vivo.** I servizi
stanno in `render.yaml`, la procedura in `docs/hosting.md`.

Solo **Magic** è acceso: gli altri giochi esistono nel codice e si accendono
con `ENABLED_GAMES`.

## Come si lavora

Il lato Python gira **sotto WSL**, non Windows (`.venv/bin`, non `.venv/Scripts`).

```
wsl bash -lc 'cd "/mnt/c/Users/Zero/Documents/Project/Tournament Organizer" && ./.venv/bin/python -m pytest -q'
```

- **API di sviluppo**: va avviata con `DATABASE_URL=sqlite:///./mull2five_dev.db`.
  Il `.env` punta a un PostgreSQL su `localhost:5432` che ora è di un altro
  progetto. Gira **senza `--reload`**: dopo una modifica al backend va riavviata,
  altrimenti serve codice vecchio.
- **Frontend**: `cd frontend && npx vite` (porta 5173, inoltra `/api` alla 8000).
- **Le operazioni ripetute hanno un comando**, `.\m2f <comando>` (guida: `docs/script.md`; senza
  comando apre un menu): si usa quello, non i comandi a mano. Da Git Bash: `powershell -NoProfile -File m2f.ps1 <comando>`.
- **Il codice minimo**: prima di scrivere si scende la scala di `AGENTS.md`; un lavoro grande parte da un piano.
- **Prima di dire che è fatto**: `m2f test`, cioè `pytest` (SQLite e PostgreSQL), `ruff`,
  migrazioni, lint, test e build del sito, prove nel browser.
- **Mai modificare i file mentre pytest gira**, e sappi che fermare il task
  Windows non ferma il pytest dentro WSL.
- **Dopo ogni modifica**, lo schemino dei file e di cosa provare a mano: @AGENTS.md

## Come funziona il sito

`docs/` spiega ogni parte: back-office (Community e tag compresi), regia, lato
pubblico, ruoli, e la messa online (`docs/hosting.md`). Da aggiornare quando si
cambia cosa fa una schermata. **`docs/comandi.md`** è il manuale per i guasti,
dal sintomo o dall'avviso su Telegram fino al comando, scritto per PowerShell:
va aggiornato quando cambia una procedura o arriva un avviso nuovo.

## Regole del progetto

- Nomi in inglese nel codice, commenti e interfaccia in italiano.
- Le traduzioni partono dall'italiano: `t('testo italiano')` è la chiave, e la
  stessa frase sta in `frontend/locales/{en,es,fr,de}.json`. Un test lo verifica, anche senza `t()`.
- **Lo schema lo descrivono i modelli e lo applica Alembic.** Niente `ALTER
  TABLE` scritte a mano: una revisione nuova in `migrations/versions/`.
- Sessione e chiamate all'API passano da `frontend/js/session.js`.
- Non committare `reports/`, `*.db*` o dati personali: il repository è pubblico.
- **Non pushare senza l'ok esplicito**: il push fa partire il deploy sul sito vivo. Vale anche per
  `m2f pubblica`, e `-Si` si usa solo dopo quell'ok.

## Le regole, parte per parte

Il perché di ognuna, con date, incidenti e dettagli, sta in **`docs/storia.md`**. Prima di
mettere mano a una parte si cerca lì (`grep -n "parola" docs/storia.md`) e si legge solo
quel pezzo. Una regola nuova si scrive qui in una o due righe, e la sua storia là.

**Messa online e database**
- La produzione gira l'ultimo commit *pubblicato*, non `main`. Prima di toccare lo schema si
  ricostruisce il database com'è là, con **più righe**. Render pubblica solo a CI verde;
  *Manual Deploy* non la guarda, lo staging nemmeno. Su `main` la CI salta i test già verdi su `develop`.
- Le migrazioni girano prima di uvicorn (`prepara_database.py`): se falliscono, il deploy si
  ferma. La DDL ha `lock_timeout`; la RLS si accende solo dove manca. Una colonna tolta dai
  modelli si toglie dal database nella pubblicazione dopo, mai nella stessa.
- Deploy fermo su "no open ports": *Restart*, poi subito *Manual Deploy*. Staging che non parte:
  di solito è il progetto Supabase in pausa.
- SQLite su `/mnt/c` è inaffidabile: il database dei test sta in `/tmp`. Nei test
  Scryfall non risponde (`scryfall_spento`, chi lo prova mette il suo finto), le email sono già
  confermate (chi prova la conferma chiede `email_da_confermare`) e il seme del sorteggio è zero
  (chi lo prova chiede `sorteggio_vero`).
- In `/assets/` solo i file con l'hash di Vite. Da `public/sw.js` non passano né l'API né gli
  altri siti. Un altro sito incornicia solo `widget.html` (`store_calendar.py`), che resta senza script.
- Librerie Python in `requirements.lock` e `requirements-dev.lock`: una nuova va in
  `pyproject.toml` e i due elenchi si rifanno.
- `HEARTBEAT_URL` va incollato senza a capo. Il `client_id` di Google finisce con
  `.apps.googleusercontent.com`: se comincia con `GOCSPX-` è il secret.

**Server**
- Nei log mai email né segreti: `httpx` a WARNING, uvicorn con `--no-access-log`, il database con
  `hide_parameters`. Il `fileConfig` di Alembic gira solo da riga di comando.
- L'indirizzo di chi visita si chiede solo a `visitor_ip`. Il Wi-Fi di un negozio è un
  indirizzo solo: chi è entrato si conta con `account_or_ip`, accesso e registrazione mai per
  account, con le costanti di `core/limiter.py`. Il limite generale è `within_general_limit`, su tutta l'app.
- Chi chiama Stripe, PayPal o Scryfall è `def`, mai `async def`, e prima fa `db.commit()`. I
  pagamenti passano da `stripe_call` e `paypal_client`; "pagato" online lo scrive solo
  `_mark_paid`; `processing` (metodi lenti) tiene il posto. Oggetti di Stripe: `_field`, mai `.get`. Con carta incassa il negozio (`payee`, `closed_methods`).
- Le rotte sotto `/tournaments` stanno in `routers/tournament_*.py`, `my_tournaments.py` e
  `my_registration.py`, un file per argomento. Quelle fisse (`/mine`, `/templates`) si includono in
  `main.py` prima di `tournaments.py`, sennò finiscono in `/{tournament_id}`.
- Elenchi con `limit`/`offset` e query costanti (`tournament_with_counts`), mai
  `len(relazione)` in un ciclo: `tests/test_query_counts.py`.
- Un errore con dentro un numero o un nome si alza con `Problem` (`FieldProblem` nei
  validatori), mai con una f-string in `detail`; gli avvisi mandano `text` e `params`.
- Nei moduli `OneLine`, `Prose`, `Day`, `WebAddress`. Gli slug da `unique_slug`. I CSV con
  `SafeWriter` o `csvCell`.
- Senza Redis le cache sono spente, tranne `public-display` (`in_process=True`): chi cambia
  quello che mostra chiama `cache_invalidate(f"public-display:{id}")`.
- Una rotta usa il database solo da `get_db`: `MAX_REQUESTS` alla volta, sempre meno dei 40 lavoratori, o si blocca.

**Tornei**
- **Il prezzo lo decide un posto solo**, `services/payments.py`: la quota per la vetrina,
  `amount_due()` per chi è iscritto. "Segna pagato" è solo di chi gestisce, non dei judge.
- Prima di contare i posti e iscrivere si passa da `lock_seats`. "Iscritti" si conta con
  `counts_as_registered`/`registered_count`, i posti con `taken_seats`. Chi gioca lo decide
  `eligible_registrations`.
- Una rotta pubblica sul torneo passa da `visible_tournament` (una bozza è un 404). Quello che
  cambia un torneo passa da `ensure_tournament_live` (chiuso è un 409).
- Chi arbitra non gioca: `ensure_not_judge`, `ensure_not_player`. Un risultato si scrive a tavolo bloccato (`with_for_update`).
- Chi siede a un tavolo lo dicono `Pairing.seated` e `has_seat`, e lo carica `with_players`: mai i due posti a mano, in Commander sono quattro.
  Chi ha vinto lo dicono `winner_id` e `outcomes`, e un risultato lo scrive `write_result`. Nel sito `table-seats.js`. A quattro è spento in produzione (`COMMANDER_TABLES_ENABLED`).
- Il sorteggio parte da `draw(tournament, …)` col seme segreto, su query con `order_by`. Il
  tabellone lo ordina `services/bracket.py`, mai il numero del tavolo; pagine e app non lo
  riordinano. Correggere un risultato segna il turno dopo (`rounds.outdated`), non lo rifà.
- Una copia porta la struttura, mai i giocatori (`_add_copies`): un'impostazione in un'altra
  tabella va aggiunta lì. Una domanda con risposte si cancella solo se è in `removed`.
- Un torneo mai avviato si cancella tre giorni dopo la data, mai senza l'avviso del giorno prima; con dei soldi dentro si annulla, e non li muove (`never_started.py`).
- Nei link va il codice, mai l'`id`: `Tournament.ref`, `tournamentRef`, `publicId`; si legge con
  `tournament_by_ref` e `tournamentFromUrl`. L'API e gli `url` della campanella restano a numero.
- Un torneo sta in un circuito solo. Chi crea un torneo ha il suo negozio (`working_store`).

**Persone, email e avvisi**
- Un'email ai giocatori passa da `reachable`: solo a chi ha confermato l'indirizzo. A chi non
  l'ha fatto si comincia con `greeting`, senza il nome. Chi passa dalla casella chiama `mark_confirmed`.
  I testi passano da `say("…")` nella lingua di chi legge, coi dizionari in `backend/app/email_texts/`.
- Un dato personale nuovo va in `_erase` o `leave_tournaments`, nell'esportazione, in `scripts/anonimizza.py`,
  in `elimina-account.html` e in `privacy.html`. Liste pubbliche solo a torneo concluso; tag e sospensioni per id solo per
  chi si è iscritto a un torneo del negozio (`known_players`).
- Un avviso nuovo vuole la sua frase in `phrase()` di `js/inbox.js`, in `notify/Inbox.kt` e in
  `headline()` sul server. Di chi segue un negozio si dice il numero, mai i nomi.
  Su Discord (`services/discord.py`) mai i nomi di chi gioca, e l'indirizzo del canale è un segreto. L'interruttore delle email non spegne la campanella.
- Un'email verificata da Google uguale a quella di un account è lo stesso account
  (`_merge_by_email`). Chi abilita un organizzatore passa da `enable_organizer`; il ruolo sta nel
  token, e dopo un cambio lo rinnova `syncRole`. Il ritorno dal login passa da `safeNext`.

**Liste e carte**
- Ogni lista si salva da `read_deck` e `english_deck`; quelle a metà le finisce `finish_pending`.
  Le carte le chiede il server a Scryfall, mai il browser.

**Sito**
- Il back-office ha un file per schermata: `organizer-*.js`. Nessuna importa `organizer.js`: i pezzi
  comuni stanno in `organizer-common.js`. Chi disegna comincia da `startDraw`, aspetta con
  `panelWaits` (resta la scheda di prima) e ricontrolla dopo ogni `await`.
- Caricamento fallito: `showFailure`, mai `.catch(() => [])`; se "non c'è" è una risposta, `orWhenMissing`.
- Le stesse cose in un posto solo: `dayText`/`whenText`, `seatsText`, `fmtPercent`. "Turno", mai
  "round"; etichette senza emoji. Una frase è un `t()` intero coi segnaposto, mai pezzi incollati.
- **Pagine veloci**: i primi dati si chiedono dal `<head>` (`FIRST_DATA` in `vite.config.js`, o
  `first-data.js`), con lo stesso indirizzo dello script e `publicGet`; richieste insieme, mai in fila.
  Chrome prepara la pagina prima del clic: visite e avvisi passano da `whenOpened`. Finché mancano i dati
  resta quella di prima (`first-view.js`); un "Caricamento…" è `arriving`. Un cambio di pagina si prova **da
  un link**, mai dall'indirizzo. Testi stretti in `em`, mai in `ch`; un font nuovo, un nome nuovo. La
  testata sta in `page-frame.js`, la disegna `early.js`.
- Una tabella con pulsanti o molte colonne non scorre di lato: `people` (righe fino a 860px) o `slim`
  (fino a 640px), col titolo della colonna in `data-label`.
- **Grafica**: un colore pieno per parte del sito (`data-suit` sul `<body>`), un torneo è sempre `eventTile`.
  Fogli, regole e difetti da cercare in `docs/pubblico.md`, "La grafica". Il back-office sta in `office.css`.
- Le tendine restano `<select>`: da aperte il fuoco è sull'`<option>`, si chiede con `closest('select')`.
- **Regia**: a risultato scritto le schede (`console-tables.js`) tengono altezza e posto: sopra i
  tavoli si spegne, non si toglie, e a dito giù non si ridisegna. Un tocco basta a segnare, e un
  tavolo che si sposta è un risultato sbagliato.

**App Android** (`docs/android.md`)
- Un endpoint che l'app usa si allarga, non si cambia: `tests/test_app_contract.py`.
- La grafica è quella del sito: `Plate`, `EventCard`, `MainButton`, mai i pezzi di Material a mano.
- L'accesso con Google è un giro a sé con PKCE. Il messaggio di Firebase non ha testo. BoM 35.2 va
  col Kotlin dell'app: una più nuova va provata prima. SDK fermo alla 19.0.
- `android.yml` gira su `develop`, non su `main`: un suo errore fermerebbe il deploy.

## Dov'è arrivato

Sito e app completi e in produzione; `/health` dice commit e schema. La verifica del codice è
chiusa. L'app è alla **2.2.9** (`versionCode` 14), approvata e nel test chiuso di Google Play dal 02/01/2027. Test: 1496 backend
(7 solo su PostgreSQL), 378 frontend, 70 dell'app, 23 end-to-end.

## Cosa resta — in ordine

Dettaglio in `TODO.md`. Quelle che contano:

**Bloccano l'apertura ai negozi** — nessuna è codice: sono decisioni o cruscotti.
1. Far verificare a un legale privacy, termini e cookie (sono bozze) e riempire i `LEGAL_*`;
   con lui anche il marchio "Mull2Five". Le domande sono in `docs/legale.md`.
2. Attivare Stripe Connect sull'account vero, col webhook sull'ambito "Account collegati" (`docs/hosting.md`).
3. Webhook Stripe spostato su `mull2five.it`: l'ultimo punto del "Passo 8"
   in `docs/hosting.md`. Piano a pagamento, dominio ed email sono fatti
   (23/11/2026): le email partono dalle caselle register.it del dominio, una per
   tipo — `info@` l'accesso, `commercial@` i pagamenti, la casella admin il resto
   (`Sender` in `services/email.py`). Il reset password è stato provato e arriva.

**Infrastruttura** — niente di aperto: il deploy aspetta la CI, avvisi su Telegram e battito su
Healthchecks.io sono accesi, il ripristino dal backup è stato provato il 29/09, lo staging esiste.

**Rimandabili**
PayPal, spento (`PAYPAL_PAYMENTS_ENABLED`): prima di accenderlo va creato il webhook, iscritto a
`CHECKOUT.ORDER.APPROVED` e `PAYMENT.CAPTURE.COMPLETED`, col suo identificativo in `PAYPAL_WEBHOOK_ID`
(senza, le notifiche vengono rifiutate: è voluto), e provato un rimborso vero.
Locator (spento per le condizioni d'uso di Wizards), ri-podding, l'app Android
su Google Play (account sviluppatore, chiave, 12 tester per 14 giorni:
`docs/android.md`) e le idee in fondo al TODO.
