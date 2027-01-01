# Mull2Five TODO

Funzioni derivate dall'analisi di Melee.gg e adattate al progetto.

## Implementate

- [x] Backend Python FastAPI con DB relazionale per utenti, tornei, iscrizioni, decklist, pagamenti, round e pairings.
- [x] Login email/password e predisposizione OAuth Google/Apple.
- [x] Ruoli player/organizer e tab "Crea evento" visibile solo agli organizzatori.
- [x] Iscrizione torneo con pagamento Stripe/PayPal in sandbox/mock.
- [x] Dashboard profilo con tornei attuali e passati.
- [x] Dashboard organizer con iscritti, pagamento, check-in, drop e link decklist.
- [x] Start torneo, generazione round svizzera, eliminazione diretta e svizzera + top cut.
- [x] Blocco creazione turno successivo finche tutti i risultati del round corrente sono riportati.
- [x] Lock dei risultati dei round precedenti quando viene creato un round successivo.
- [x] Chiusura e cancellazione torneo.
- [x] Classifica con punti, record e tiebreaker stile MTG.
- [x] Decklist con distinzione Main Deck / Sideboard e immagini Scryfall.
- [x] Supporto carte double-faced/MDFC nelle immagini decklist.
- [x] Export classifica, iscritti e decklist.
- [x] Deadline decklist e blocco invio dopo scadenza o dopo start torneo.
- [x] Audit log delle revisioni decklist.
- [x] Controlli organizer per pubblicare/nascondere pairings e classifica.
- [x] Timer round con durata configurabile e orari inizio/fine round.
- [x] Report risultato da parte dei player seduti al tavolo.
- [x] Late registration configurabile.

## Implementate in questa iterazione

- [x] Player card con storico partite, stato pagamento, check-in, decklist e penalita.
- [x] Modifica manuale pairings da organizer con controllo registrazioni, bye e lock round precedenti.
- [x] Penalita e strumenti judge: warning, game loss, match loss, disqualification e note private.
- [x] Sistema messaggi/annunci evento visibile a organizer e giocatori iscritti.
- [x] Check-in self-service lato player quando abilitato dall'organizer.
- [x] Export avanzato CSV stile EventLink/Companion per gli iscritti.
- [x] Policy rimborsi e richiesta refund lato player.
- [x] Inviti/access code per eventi privati con numero massimo utilizzi.
- [x] Bracket visuale dati per top cut/eliminazione e seed top cut gia configurabile.
- [x] Verifica legale decklist via Scryfall quando abilitata, oltre al conteggio base.
- [x] Notifiche email come flag sugli annunci, pronte per provider SMTP/transazionale.
- [x] Pannello admin API per utenti, tornei e audit pagamenti.

## Rifinite

- [x] Sostituiti prompt/alert temporanei della UI organizer con modali dedicate.
- [x] Collegato invio email SMTP per annunci evento quando configurato.
- [x] Collegato refund Stripe reale quando configurato; PayPal resta protetto da errore esplicito se non configurato.
- [x] Aggiunta vista bracket grafica in modale, raggruppata per round.

## Stabilizzate

- [x] Collegato refund PayPal automatico tramite capture ID reale.
- [x] Trasformato il bracket grafico in bracket interattivo con inserimento risultati.
- [x] Aggiunti template email HTML brandizzati per annunci evento.
- [x] Avanzamento top cut/eliminazione basato sui vincitori del round bracket precedente.
- [x] Controlli anti-conflitto nella modifica manuale pairings.

## Gerarchia giudicante (V2)

- [x] Incarico per-torneo su `TournamentStaff.role`: capojudge o judge, indipendente dal ruolo dell'account.
- [x] L'organizzatore nomina il capojudge (uno solo per torneo), promuove e degrada.
- [x] Il capojudge nomina e rimuove i judge sotto di lui; non puo nominarsi un pari grado ne rimuovere se stesso.
- [x] Lo staff trova il torneo in `/tournaments/mine`, vede i pairing non pubblicati, rilegge penalita e annunci.
- [x] `GET /tournaments/{id}/my-role` per far decidere alla UI quali controlli mostrare.
- [x] UI: sezione nomina capojudge in organizer.html e nomina judge per il capojudge.
- [x] UI: control.html adatta i controlli al ruolo (`canRunRounds`, chiusura al solo organizzatore).
- [x] Top decklist pubbliche e statistiche archetipi (`/public-meta` e vista grafica nello storico).

## Correzioni segnalate dal campo

- [x] Timer: i datetime tornavano naive da SQLite e il browser li leggeva come ora locale (round da 50' che partiva da -70). `UtcDateTime` li marca UTC all'uscita dal DB.
- [x] Giocatore: puo rileggere e correggere la propria lista fino alla scadenza (`GET /tournaments/{id}/decklist`, `raw_text` in `DecklistOut`).
- [x] Scadenza liste visibile al giocatore e impostabile dal back-office (`decklist_locks_at`, `decklist_locked`).
- [x] Tasto "Chiudi torneo" nella console regia, visibile al solo organizzatore.
- [x] Torneo chiuso: niente nuovi round ne timer, lato API e lato UI.
- [x] Vista grafica delle liste con immagini Scryfall, ripresa dal tool rimosso in V2 (`js/deck-view.js`): giocatore, storico e back-office.
- [x] Tornei conclusi di nuovo visibili al giocatore: il frontend filtrava su `closed`, lo stato reale e `completed`.
- [x] Toggle "liste pubbliche" e scadenza liste esposti nel back-office (l'endpoint `/controls` non era mai chiamato).
- [x] **La ricerca eventi mostrava date passate.** `days` aveva un valore predefinito nello
      stato (14) ma non nell'URL, e la richiesta si costruiva da `location.search`: aprendo
      `/events.html` senza parametri la finestra non partiva. Misurato: senza `days` 21 risultati
      di cui 11 passati, con `days=14` cinque e nessuno. Ora il parametro si prende dallo stato.
      Corretta anche la frase, che diceva "nei prossimi **due settimane**": "nei prossimi" non
      concordava con nessuna delle etichette (*oggi, una settimana, due settimane, un mese*), ora
      è "entro".
- [x] **"Posti 0 / 64" su un torneo pieno.** Non era un conteggio sbagliato, come avevo
      supposto: `spots` sono i posti **liberi**, quindi "0 / 64" voleva dire "nessun posto libero
      su 64". Giusto nel numero e rovesciato nella lettura — sembrava un torneo deserto. Ora mostra
      gli iscritti, come fa il back-office ("10 / 24"); `spots` resta dov'è, al pulsante
      d'iscrizione e al distintivo "Torneo pieno", dove "liberi" è il significato giusto.

## Scoperta eventi e community

- [x] Tassonomia tipi evento (serate, prerelease, RCQ, store championship, premier) con filtro dedicato.
- [x] Ricerca eventi a facet: formati multipli, REL, finestra temporale, distanza in km, ricerche salvate.
- [x] Home "Scopri" a rail per eventi, negozi e circuiti, con chip di filtro rapido.
- [x] Profili pubblici dei negozi (`store.html`) con anagrafica, coordinate, calendario e albo d'oro.
- [x] Circuiti pubblici (`series.html`): periodo, struttura punti, soglia di qualificazione, classifica.
- [x] Tag giocatore per negozio, con assegnazione in blocco dagli iscritti.
- [x] Back-office: tab Negozio (profilo + geocoding Nominatim) e tab Tag.
- [x] Conventions: realizzate come contenitore `Event` (in interfaccia "Manifestazioni").
- [x] API pubblica con API key e database decklist consultabile (passi 18 e 21).
- [x] Annunci mirati per tag: scelta dei tag nel modulo con il conteggio dei destinatari
      prima dell'invio, filtro su email, push e lettura in pagina. La platea si fissa
      all'invio (`announcement_recipients`): togliere o cancellare un tag dopo non
      allarga ne restringe chi legge.

## Navigazione e permessi

- [x] Generazione e rigenerazione round aperte al capojudge; chiusura torneo resta all'organizzatore.
- [x] Navigazione pubblica da 6 voci a 4: Eventi, Negozi, Circuiti, Organizza.
- [x] Storico assorbito nella ricerca eventi come filtro di stato (niente pagina a parte).
- [x] "Classifica stagionale" sostituita da Circuiti: schede invece di un menu a tendina.
- [x] Back-office da 9 tab a due livelli: Eventi/Community/Negozio, e dentro un evento 5 sezioni.
- [x] Via il selettore globale "torneo attivo": si entra in un evento e si esce.
- [x] Classifica e report uniti in "Risultati"; form di creazione spostato in una modale.
- [x] Iscritti, Liste e Penalità unite nella sezione Giocatori: una riga per persona, schede dell'evento da 6 a 4.
- [x] Console Regia estratta in `js/console.js` e montata dentro la pagina dell'evento; `control.html` resta come versione a tutto schermo per secondo monitor e judge.
- [x] Storico tornei del giocatore: righe cliccabili che aprono statistiche e match round per round del singolo torneo.

## Coverage (spunti dal blog judge FAB)

- [x] Metagame pubblico sui tornei conclusi (`/public-meta`), con barre nello storico.
- [x] Pagina `coverage.html`: scheda con vincitore, top 8 e metagame, export PNG in tre formati social.
- [x] Corretto l'ordine dei campi del record in `meta_stats`: sconfitte lette come pareggi, win rate gonfiato.
- [x] Eventi a formato misto: `Round.format`, una decklist per segmento, UI su giocatore e back-office.
- [x] Pod di draft con round interni al pod: fatti al passo 14 (pod bilanciati,
      posti, primo turno contro chi siede di fronte, poi svizzera dentro il pod).
- [ ] Ri-podding fra un turno e l'altro: non fatto. Oggi i pod si formano una volta
      sola e restano quelli; rifarli a ogni turno serve solo ai draft lunghi.

## Gestione sala (spunti da Purple Fox)

- [x] Judge assegnato al tavolo: "Prendo io" / libera, col tavolo evidenziato se e il tuo.
- [x] Stato del tavolo (in gioco / chiamato / serve judge); quello deducibile — risultato, conflitto — resta dedotto.
- [x] Deck check registrati per torneo: esito, nota, judge e round; sopravvivono alla rigenerazione del round.
- [x] Contenitore Event: tappe, pagina pubblica, staff con ruoli ereditati su tutti i tornei dentro.
- [x] Flag Day 2 per iscrizione con tasso di conversione per archetipo.
- [x] `Round.format`: segmenti a formato diverso dentro lo stesso torneo (nullo = formato del torneo).
- [x] Piu decklist per iscrizione, una per segmento di formato. Unicita spostata su
      `(registration_id, format)`; su SQLite la tabella viene ricostruita e le righe ricopiate,
      su PostgreSQL bastano due ALTER. `format` vuoto = lista principale.
- [x] UI per le liste di segmento: una riga per segmento sulla scheda iscrizione, selettore
      nel caricamento da banco, colonna che dice quali segmenti mancano.
- [x] UI dell'Event in back-office (sezione "Manifestazioni"): creazione, tappe, staff, anagrafica.
- [x] UI staff del singolo torneo (scheda Staff dentro l'evento): nomina per email,
      promozione e degrado del capojudge, rimozione. I permessi del backend sono
      rispecchiati in interfaccia: il capojudge nomina judge ma non promuove.
- [x] Pagina pubblica della manifestazione (`event-page.html?e=slug`): programma raggruppato per giornata.
- [x] Avvisi all'organizzatore (`services/warnings.py`): tappa fuori periodo, torneo mai
      partito, Stripe/PayPal attivi senza credenziali sul server, scadenza liste dopo
      l'inizio, liste mancanti nelle 48 ore prima, nessun capojudge a REL Competitive o
      superiore, email accese senza SMTP; sulla manifestazione anche pagina pubblica
      senza tappe. Contatore sulle schede (solo gli avvisi, non le note), striscia dentro
      il torneo, badge "fuori periodo" sulle tappe. Un periodo con la fine prima
      dell'inizio ora si rifiuta, e la data di fine si puo svuotare.
- [x] La casella "Invia anche via email" degli annunci non mandava mai niente: il torneo
      doveva avere le notifiche accese e nessuna schermata le accendeva. Ora il modulo
      dice se l'email partira e permette di accenderle.
- [x] Deck check dalla console: pulsante per giocatore nella vista Judge, con esito, nota, storico e segno di gia controllato.

## Verso l'MVP — piano operativo

Tutte le voci dell'MVP sono chiuse.

### Fuori MVP, valutati e rimandati

Tutti e due sono stati fatti dopo: i pod al passo 14, l'API pubblica con le
chiavi e l'archivio delle liste ai passi 18 e 21. Resta fuori solo il
ri-podding fra un turno e l'altro.

### Non fattibile da qui

- Test refund PayPal: servono credenziali sandbox reali e un webhook pubblico.
  Va fatto da te, in un ambiente con `PAYPAL_CLIENT_ID`/`SECRET` configurati.

## Revisione critica (settembre 2026) — quello che resta aperto

Diciotto rilievi su codice e tecnologie scelte. Quindici sono stati sistemati
nei commit del 22-23 settembre: sessione e token, migrazioni Alembic con
controllo in CI su SQLite e PostgreSQL, chiamate all'API in un posto solo
(`frontend/js/session.js`), divisione dei file troppo lunghi, ESLint sul
frontend. Questi tre restano: il primo è lavoro da fare, gli altri due sono
decisioni tue.

- [x] **Webhook PayPal: firma verificata e incasso vero** (05/10/2026). Erano tre difetti in uno.
      La firma non si controllava e l'endpoint è pubblico: chiunque ne conoscesse l'indirizzo poteva
      dichiarare pagata l'iscrizione di chiunque. `CHECKOUT.ORDER.APPROVED` veniva scambiato per un
      incasso, ma dice solo che il compratore ha approvato: l'ordine nasce con `intent: CAPTURE` e
      **nessuno catturava**, quindi il giocatore entrava e il negozio non incassava. E in
      `provider_payment_id` finiva l'identificativo dell'ordine invece che quello dell'incasso, con
      cui i rimborsi non sarebbero passati. Ora: `PAYPAL_WEBHOOK_ID` obbligatorio, firma verificata
      presso PayPal, l'approvazione fa partire la cattura, e solo `PAYMENT.CAPTURE.COMPLETED` segna
      pagato — una volta sola, anche se la notifica arriva due volte. Cinque test, tutti rossi contro
      il codice di prima.
      Resta da fare nel cruscotto PayPal: creare il webhook, iscriverlo a
      `CHECKOUT.ORDER.APPROVED` e `PAYMENT.CAPTURE.COMPLETED`, e mettere il suo
      identificativo in `PAYPAL_WEBHOOK_ID`. Senza, le notifiche sono rifiutate.

- [ ] **15. Il piano di Render: quanto regge quello che c'è adesso.**
  Il container avvia un solo processo uvicorn, senza `--workers`
  (`Dockerfile:40`): una richiesta lenta blocca le altre. Sul piano gratuito il
  servizio si addormenta dopo un quarto d'ora e il primo visitatore aspetta
  l'avvio a freddo — per un negozio che manda i suoi giocatori sul sito è la
  prima impressione. `redis_url` non è impostato, quindi i contatori del
  limite di richieste stanno nella memoria del processo: si azzerano a ogni
  deploy e non sarebbero condivisi fra due istanze. Da decidere prima di aprire
  ai negozi: che piano pagare, quanti worker, se mettere Redis, e che la
  regione di Render sia la stessa di Supabase (Francoforte) — altrimenti ogni
  query paga il viaggio.
  *Deciso il 23/11/2026*: Render Starter, Supabase gratuito, dominio proprio,
  Brevo per le email. I passi sono in `docs/hosting.md`, "Passo 8"; il codice
  (redirect da onrender.com, `SITE_URL` nella build) è pronto. Restano worker e
  Redis, da rivedere quando il traffico lo chiede.

- [ ] **17. L'import dal Locator è fragile per costruzione.**
  Legge `search.data`, il formato turbo-stream interno di Remix che nessuno ha
  documentato e che Wizards può cambiare senza dirlo: il giorno che cambia,
  l'import smette di trovare tornei e non se ne accorge nessuno. Se lo si
  tiene: un test su una risposta salvata su disco, e un avviso quando una città
  che prima dava tornei ne dà zero. Resta comunque spento finché non si imposta
  `WIZARDS_LOCATOR_ENABLED`, perché le condizioni d'uso di Wizards (§2.2)
  vietano la raccolta automatica: la strada pulita è chiedere il permesso al
  WPN. File: `backend/app/services/wizards_locator.py`.

- [x] **Collegamento con EventLink: scartato** (16/12/2026).
  Chiesto con Playwright, cioè un browser guidato da uno script con l'account del
  negozio. Non è stato fatto: le condizioni d'uso di Wizards (§2.2, versione del
  10/12/2025) vietano script e robot che leggono i loro servizi e i programmi di
  terzi non autorizzati, e il §16.2 lascia a loro la chiusura dell'account: lo
  rischierebbe il negozio, insieme ai suoi eventi ufficiali. Nemmeno
  salvare a mano la pagina delle iscrizioni serve: il browser non salva i nomi dei
  giocatori. Si copia a mano: abbinamenti a mano in Regia, report ufficiale e CSV dal
  back-office. Se lo si riprende, prima serve il permesso del WPN.
  Dal 01/01/2027 gli iscritti passano da un file che il negozio carica da sé (`docs/storia.md`).

## Infrastruttura (dal guasto in produzione del 23 settembre 2026)

- [x] **Il deploy aspetta la CI** (24/11/2026). Render pubblicava al push comunque: il 23/09 la CI era rossa e il deploy è uscito. Ora *Auto-Deploy → After CI Checks Pass* (`autoDeployTrigger: checksPass` in `render.yaml`); lo staging resta a ogni push.
- [x] **Il battito su Healthchecks.io: acceso il 25/11/2026.** Controllo `mull2five.it` (5 minuti più 10 di tolleranza) collegato a Telegram e all'email dell'account Healthchecks.io, `HEARTBEAT_URL` su Render; primo battito dal sito alle 14:51, la notifica di prova ("The check TEST is DOWN") è arrivata su Telegram e per email. La prima volta il valore era stato incollato con un a capo in fondo: httpx rifiutava l'indirizzo e il battito non partiva. Passi in `docs/hosting.md`, "Avvisi su Telegram", punto 6.
- [x] **Un deploy rotto non sembra più riuscito** (29/09/2026). `sync_alembic` rilancia l'errore
      invece di annotarlo, e le migrazioni girano prima di uvicorn in `backend/app/prepara_database.py`,
      chiamato dal `CMD`: se falliscono il contenitore esce con un errore, il deploy si ferma e resta
      su la versione di prima. In più `/health` dice se lo schema è rimasto indietro.
- [x] **Avvisi su Telegram: accesi il 24/11/2026.** Da fuori, GitHub controlla `/health` ogni cinque minuti (giù, zoppo, di nuovo su, deploy nuovo, deploy che non arriva, backup che manca da 30 ore); un workflow avvisa del backup fallito, della CI rossa su main e dello staging addormentato; dal sito arrivano database, errori 500, le email delle tre caselle, quelle che non partono, il database oltre 400 MB e il controllo da GitHub fermo da tre ore. Dettagli: `docs/hosting.md`, "Avvisi su Telegram".
- [x] **Ripristino dal backup: provato il 29/09/2026, funziona.** Decifrato, ripristinato nello staging e anonimizzato con `scripts/anonimizza.py`: 7 tornei
      e una classifica da 64 giocatori, con i nomi sostituiti fin dentro le risposte pubbliche.
      Procedura in `docs/hosting.md`. Da ripetere quando lo staging va riallineato.
- [x] **Lo staging c'è** (29/09/2026): ramo `develop` → `mull2five-staging.onrender.com`, con
      un progetto Supabase suo e una copia anonimizzata dei dati. Vedi `docs/hosting.md`.
- [x] **Il database dello staging va in pausa da solo** (23/11/2026). Il progetto Supabase
      "Mull2Five Dev" è gratuito, e Supabase mette in pausa i progetti gratuiti dopo circa una
      settimana senza attività. Allora `prepara_database.py` non trova il database, esce con
      un errore, e Render mostra "Failed service" oppure una pagina di risveglio che non finisce
      mai. Non è un difetto del codice: il 23/11 lo staging era fermo da due mesi e aveva
      saltato le migrazioni `0007`–`0010`. Se ricapita: su Supabase "Resume project" (circa sei
      minuti prima di "Healthy"), poi su Render *Manual Deploy* → *Deploy latest commit*.
      Ora c'è `.github/workflows/staging-keepalive.yml`: ogni tre giorni chiama `/health` dello
      staging, che interroga il database, e se il database non risponde fallisce e GitHub manda
      un'email. È su `main` dal 23/11/2026: GitHub fa girare i workflow pianificati solo dal
      ramo principale. Si lancia anche a mano da Actions → Staging sveglio → Run workflow.

## Segnalazioni dal campo (28 settembre 2026)

> Rilette una per una contro il codice il 05/10/2026: dieci erano già state
> chiuse e nessuno le aveva spuntate. Qui sotto, accanto a ognuna, dove
> guardare per vederlo.

**Bug**
- [x] Report 1-1 rifiutato. Un 1-1 è un match pari con due partite giocate, non una patta
      di gioco: `draws` resta a zero e il punteggio passa da `ALLOWED_SCORES`, che ammette
      `(1,1)` al meglio di 2 e di 3. Vedi `js/console.js:20` e `games.py:128`.
- [x] Il contatore degli iscritti. È una `COUNT` sulle iscrizioni a ogni lettura
      (`routers/tournaments.py:399`), quindi non può restare indietro comunque si iscriva.
- [x] Import giocatori: si è costretti a premere "Anteprima" prima di poter importare.
      Il codice lo fa di proposito — «prima l'anteprima riga per riga, poi l'import: niente
      sorprese» (`js/organizer.js:1076`). Da decidere: è una protezione o un intralcio?
      *Chiuso*: l'anteprima parte da sola appena si sceglie il file o si incolla la lista.
- [x] Torneo concluso: niente più iscrizioni, anche con data futura
      (`routers/tournament_registrations.py:314`, `:503`, `:766`).
- [x] Game loss: la partita si chiude 2-0 per l'avversario (`_close_match_against`).
- [x] Cliccare sulla lingua non cambia più il tema: il menu era trasparente e Chrome gli
      disegnava sotto il bianco di sistema. Ora ha un fondo suo (`app.css:1019`).
- [x] "Almeno due giocatori idonei" dice cosa manca e a chi (`services/pairings.py:118`).

**Permessi**
- [x] Un player non deve vedere la scheda Organizzazione. Il link "Organizza" nel menu è
      statico e lo vedono tutti (`index.html:39`) — ma lì è un invito ad aprire un negozio,
      non un accesso. Da chiarire quale delle due cose va nascosta.
      *Chiuso*: la voce non compare a chi gioca soltanto (`js/page-frame.js`).
- [x] Solo organizzatore o capojudge avviano il turno successivo
      (`load_tournament_for_head_judge`, `routers/tournament_rounds.py:207`).

**Interfaccia**
- [x] Città con completamento a tendina (`js/city-input.js`).
- [x] "Luogo" separato in **luogo** e **città** (migrazione `0003_tournament_city`).
- [x] **Deciso** (29/09/2026): un ritirato **non** libera il posto e resta nella lista
      degli iscritti. Ha quasi sempre già giocato, quindi conta come presente per la
      capienza e va visto fra gli iscritti. Nessuna modifica: il comportamento era già
      questo. Dal turno dopo non viene più abbinato e in classifica resta, segnato
      "ritirato" (vedi `docs/regia.md`).
- [x] Tolto "mark absent game": nel codice non compare più, né lato server né nelle pagine.
- [x] Abbinamento manuale (`update_manual_pairing`, con il controllo dei conflitti).
- [x] Abbinamenti e classifica visibili ai giocatori, con due interruttori per torneo
      (`pairings_public`, `standings_public`) e gli endpoint pubblici `public-results` e
      `public-bracket`.

**Funzioni nuove**
- [x] Iscrizione al banco di chi non ha un account: lo crea sul momento e gli manda l'invito a
      scegliersi una password (`tournament_registrations.py:1169` e `_invite_to_set_a_password`).
- [x] Segnalazioni: tabelle `tickets` e `ticket_messages` (migrazione `0004_tickets`), pagina
      `tickets.html`, su due livelli — all'organizzatore o a chi tiene il sito.
- [x] Community: cosa succede con i tag è scritto in `docs/back-office.md` — a cosa servono,
      che richiedono un negozio, e che quelli creati prima seguono chi li ha fatti.

## Da monitorare

- [ ] Testare refund PayPal con account sandbox reale e webhook `PAYMENT.CAPTURE.COMPLETED`.
- [ ] Far leggere a un legale privacy, termini e cookie: quelle pubblicate sono bozze
      scritte qui. Da riempire anche i valori `LEGAL_*` (titolare, indirizzo, P.IVA).
      Le domande da portargli, tutte insieme, sono in `docs/legale.md`.
- [ ] **Proteggere il nome "Mull2Five"** (dal 01/12/2026: una squadra di Magic di
      Amburgo usa lo stesso nome da inizio 2026, senza marchio registrato; dettagli in
      `docs/legale.md`, punto 3). Cosa e come:
      - [ ] Subito, costa poco: registrare `mull2five.com` e `mull2five.eu` su
            register.it (liberi il 01/12/2026), facendoli rimandare a `mull2five.it`.
      - [ ] Subito: prendere il nome "mull2five" su Instagram, Facebook, TikTok, X,
            YouTube e Discord, anche senza usarli.
      - [ ] Subito, gratis: account su TMview (tmdn.org/tmview), salvare la ricerca
            "mull2five" e accendere gli **Avvisi**, per sapere se qualcuno lo deposita.
            Rifare una volta anche le ricerche "mull to five" e "mull 2 five".
      - [ ] Conservare le prove dell'uso: storia git (nome dal 21/09/2026), sito online
            dal 23/11/2026, fatture register.it e Render, schermate datate del sito.
      - [ ] Con il legale: deposito all'UIBM del marchio denominativo nelle classi 41 e
            42 (forse 9), circa 100 € più le classi in più, domanda online sul sito
            dell'UIBM. **Al più tardi prima** della pubblicazione su Google Play,
            dell'apertura ai negozi o di una spesa in pubblicità.
      - [ ] Entro sei mesi dal deposito: decidere se estendere all'EUIPO con la
            priorità italiana.
      - [ ] Dopo il deposito, se il legale è d'accordo: un messaggio cordiale alla
            squadra di Amburgo.
- [ ] Stripe Connect sull'account vero: il codice c'è (passo 23), ma vanno attivati
      Connect e il webhook sull'ambito "Account collegati" nel cruscotto Stripe
      (`docs/hosting.md`), e provato un pagamento a un negozio collegato. Dal
      30/12/2026 incassa il negozio sul suo conto, e noi tratteniamo il 5%.
- [x] `.env` di sviluppo rimesso a posto: puntava a un PostgreSQL su `localhost:5432`
      che ora è di un altro progetto. Ora punta al file SQLite di sviluppo, quindi l'API
      parte senza dover ricordare una variabile d'ambiente.
- [x] **Migrazioni tolte dall'avvio dell'app.** Oggi `sync_alembic` gira dentro
      il lifespan, e uvicorn apre la porta solo quando ha finito: un `ALTER TABLE` che
      aspetta un lock blocca il deploy invece di fallire. Il 29/09/2026 il deploy di
      `0006_tag_author` è scaduto così, e da fuori sembrava un servizio che non parte.
      Ora girano in `backend/app/prepara_database.py`, chiamato dal `CMD` prima di
      uvicorn: un errore ferma il deploy e resta su la versione di prima. Con loro sono
      arrivati `lock_timeout`, `idle_in_transaction_session_timeout` e un `/health` che
      dice commit e revisione dello schema.
- [x] Aggiunta suite `unittest` persistente invece degli smoke test inline.

## Idee per dopo — fatte (5 ottobre 2026)

Erano le vecchie note di sviluppo (`suggestions.md`). Tutte in piedi, con i test.

- [x] Email: promemoria il giorno prima del torneo (`services/reminders.py`, un compito
      ogni ora; una volta sola per torneo, `tournaments.reminder_sent_at`, e solo se
      l'organizzatore tiene accese le email del torneo) e, a chi viene promosso dalla
      lista d'attesa, il link alla pagina del torneo con l'ora entro cui pagare
      (`WAITLIST_PAY_HOURS`, sei ore: prima l'email diceva "paga" e basta).
- [x] Calendario mensile nella parte pubblica: in "Cerca eventi" il selettore
      Elenco/Mese (`js/month-grid.js`), stessi filtri, lunedì a sinistra, oggi
      evidenziato. Sul telefono diventa l'elenco dei giorni in cui si gioca.
      Tolto il 23/12/2026 con la grafica nuova: resta l'elenco.
- [x] Modelli di torneo salvati: "★ Modello" sulla riga dell'evento mette da parte le
      impostazioni col loro nome, "Parti da un modello" riempie "Nuovo evento".
      La data no: è l'unica cosa che un modello non può sapere.
- [x] Early bird: fatto e poi tolto del tutto il 22/12/2026, non serve. Le due colonne
      le toglie la migrazione `0025_drop_early_bird`.
- [x] Codici sconto: per torneo, percentuale o importo, con scadenza e numero di usi.
      Si scrivono all'iscrizione e restano attaccati all'iscritto, quindi ritirare un
      codice non cambia il prezzo a chi l'ha già usato (si chiude, non si cancella).
- [x] Profilo giocatore: win rate per formato e per archetipo. Mentre si faceva è
      saltato fuori che il profilo leggeva il record nell'ordine sbagliato
      (`calculate_standings` scrive V/S/P): mostrava le sconfitte come patte.

## Parità con Melee — piano (settembre 2026)

Decisioni: tutti i punti del confronto tranne l'app mobile; giochi Magic, Lorcana,
Star Wars Unlimited, One Piece, Pokémon; interfaccia in IT, EN, ES, FR, DE; commit su
`main` senza push, si pubblica tutto alla fine con l'ok.

Ordine (le dipendenze decidono): prima i giochi, perché formati, spareggi e ricerca
carte dipendono dal gioco; per ultime le lingue, perché toccano ogni stringa; i
pagamenti ai negozi in fondo, sono il pezzo più grosso.

- [x] 0. Traduzioni: funzione `t()` con il testo italiano come chiave, usata da subito nel codice nuovo
- [x] 1. Più giochi: formati, spareggi ufficiali per gioco, badge e filtro in ricerca. Per ora acceso solo Magic: gli altri si accendono con ENABLED_GAMES (es. "mtg,lorcana" o "all")
- [x] 2. Formato dei match: al meglio di 1/2/3, patte intenzionali sì/no
- [x] Nome dell'organizzatore nella pagina pubblica del torneo, all'iscrizione e nelle iscrizioni del giocatore
- [x] 3. Scheda Impostazioni del torneo (oggi dopo la creazione non si modifica quasi niente)
- [x] 4. Più sedi per negozio: ogni torneo sceglie la sede e ne prende indirizzo e coordinate
- [x] 5. Staff del negozio: titolare e organizzatori gestiscono tutti i tornei del negozio; ogni organizzatore può aprire il suo negozio
- [x] 6. Sospensioni dei giocatori: per negozio, con motivo e scadenza; bloccano le iscrizioni e segnalano chi era già iscritto
- [x] 7. Tornei ricorrenti: ripeti ogni settimana, ogni due o ogni mese; le modifiche possono andare a tutta la serie
- [x] 8. Campi di iscrizione personalizzati: testo, scelta, casella; risposte nella scheda Giocatori e nel CSV degli iscritti
- [x] 9. Eventi di sola iscrizione: iscritti, pagamenti e presenze senza turni né classifica
- [x] 10. Import degli iscritti da file: CSV con virgole o punti e virgola, anteprima riga per riga, poi l'import
- [x] 11. Togli chi non ha pagato (con anteprima, prima dell'avvio); premi consegnati segnati in classifica e nel registro
- [x] 12. Bye assegnati (0-3, prima dell'avvio), bye naturale mai due volte allo stesso giocatore, sconfitta a tavolino per chi non si presenta
- [x] 13. Ospiti al banco senza email; minori come profili gestiti dal genitore (X-Act-As); età minima alla registrazione (MIN_ACCOUNT_AGE, 14)
- [x] 14. Tavoli fissi; pod di draft bilanciati con posti, primo turno di fronte e svizzera nel pod, stampa
- [x] 15. Tornei a squadre: squadre da 2 o 3 con posti A/B/C, abbinamenti posto contro posto, classifica a squadre
- [x] 16. Storico penalità del giocatore per i judge: "N precedenti" nella lista iscritti e storico negli altri tornei nella finestra penalità (le note restano del torneo)
- [x] 17. Regole di mazzo per gioco (Magic: 4 copie fra main e side, base e "qualsiasi numero" liberi, limited 40, Commander singleton 100), bandite e ristrette via Scryfall, ricerca carte, costruttore di liste e liste salvate ("Le mie liste"); gli altri giochi hanno il posto pronto in services/decklists.py
- [x] 18. Archivio pubblico delle liste ("Liste"): le liste dei tornei conclusi con classifica e liste pubbliche, filtri per formato, archetipo, carta, periodo e posizione, metagame (archetipi e carte più giocate) e "Salva tra le mie liste"
- [x] 19. Tornei online (MTG Arena, Magic Online, SpellTable): piattaforma e link della stanza visibile solo agli iscritti, nome in gioco chiesto all'iscrizione (Arena ID controllato) e ricordato, nome dell'avversario negli abbinamenti, filtro "Dove si gioca" nella ricerca
- [x] 20. ID dell'editore e programmi ufficiali: ID evento (EventLink) e inviti (1 negli RCQ), report ufficiale con ID dei giocatori e inviti (anche CSV), ID completabile da staff e giocatore, avviso per gli ID mancanti, ID riproposto all'iscrizione e inviti sul profilo pubblico
- [x] 21. API pubblica con chiavi: chiavi del negozio create e revocate dal titolare (solo l'hash nel database, la chiave si vede una volta), /api/v1 in sola lettura per tornei, iscritti (senza dati personali), abbinamenti e classifiche, limite di richieste per chiave
- [x] 22. Interfaccia in 5 lingue (italiano, inglese, spagnolo, francese, tedesco): selettore nell'header, dizionari con circa 850 voci per lingua, traduzione automatica del markup e dei testi disegnati dalle pagine; restano in italiano i messaggi del server
- [x] 23. Pagamenti ai negozi: Stripe Connect (account Express del negozio, pagamenti con carta come destination charge, quota della piattaforma PLATFORM_FEE_PERCENT, rimborsi che riprendono il bonifico, stato dal webhook account.updated) e PayPal con l'email del negozio come beneficiario; avviso quando il negozio non è collegato
- [x] 24. Tornei dal Wizards Event Locator: importazione dei tornei di Magic di una zona come tornei "vetrina" (ricerca, mappa, pagina del negozio; iscrizione presso il negozio col link al Locator), aggiornamento e annullamento a ogni nuova importazione, negozi senza email né telefono; spenta finché non si imposta WIZARDS_LOCATOR_ENABLED (condizioni d'uso di Wizards)
- [x] 25. Calendario del negozio da file (EventLink non lo esporta): CSV da foglio di calcolo, un torneo per riga, intestazioni in italiano o inglese, date gg/mm/aaaa, formato e tipo dedotti dal nome se mancano, anteprima riga per riga, niente doppioni ricaricando lo stesso file, modello da scaricare
- [x] 26. Checklist di lancio: pagina 404, CTA in cima alla home e fissa sul telefono, meta title/description e OpenGraph assoluti su ogni pagina, favicon anche su timer/display, robots.txt e sitemap.xml dal database, alt sulle immagini, breakpoint mobile verificati (tabella cookie sistemata), schede e righe di caricamento, errori sul singolo campo, pagina di ringraziamento (iscrizione e ritorno dal pagamento, .ics), privacy/termini/cookie (bozze da far verificare), avviso privacy, statistiche senza cookie con cruscotto admin, termini accettati alla registrazione, scarica dati / elimina account in Le mie iscrizioni
- [ ] App mobile: l'app Android nativa c'è dal 25/11/2026 (Kotlin e Compose, lato giocatore: `android/`, `docs/android.md`); manca la pubblicazione su Google Play — account sviluppatore, chiave di caricamento, test chiuso con 12 tester per 14 giorni, impronte su Render. Dal 25/11/2026 l'app fa tutto il lato del giocatore senza rimandare al sito (liste salvate, storico, account, segnalazioni, negozi, circuiti, archivio, risultati). Le notifiche all'istante (Firebase Cloud Messaging) sono accese e provate in produzione dal 01/12/2026, e l'informativa privacy le nomina. iOS no.

Spareggi (dai regolamenti ufficiali):

| Gioco | Match in svizzera | Dopo i punti (V3/P1/S0) |
|---|---|---|
| Magic | al meglio di 3 | OMW% → GW% → OGW%, minimo 33% |
| Lorcana | al meglio di 3 (Challenge: 2) | OMW% → GW% → OGW%, minimo 33% |
| Star Wars Unlimited | al meglio di 3 | OMW% → GW% → OGW%, minimo 33% |
| One Piece | al meglio di 1 (top cut 3) | win rate proprio → medio avversari, minimo 33%, bye esclusi |
| Pokémon | al meglio di 3 | Op Win% (min 25%, max 75% per chi lascia) → Op Op Win% → scontro diretto |

Ricerca carte (passa dal backend: CORS, cache, fonti instabili): Scryfall (Magic),
Lorcast (Lorcana), SWU-DB (Star Wars), optcgapi (One Piece, elenco completo in cache),
TCGdex (Pokémon).

