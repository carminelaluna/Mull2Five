# Google Play — la scheda e le risposte della Play Console

Testi e risposte pronti da incollare. La procedura è in `docs/android.md`,
"Pubblicare su Google Play". Le immagini sono in questa cartella:
`grafica-1024x500.png` e `schermate/`.

## Dettagli dell'app

- **Nome dell'app** (max 30): `Mull2Five`
- **Tipo**: app (non gioco), gratuita. **Categoria**: Eventi.
- **Email di contatto**: quella pubblica del sito (la stessa di `LEGAL_EMAIL`).
- **Sito**: `https://mull2five.it`
- **Privacy policy**: `https://mull2five.it/privacy.html`
- **URL per eliminare l'account** (in *Sicurezza dei dati*):
  `https://mull2five.it/elimina-account.html?app=android` — passaggi dal sito e dall'app,
  cosa si cancella e cosa resta, come Google chiede.

## Scheda dello store — italiano (lingua predefinita)

**Descrizione breve** (max 80):

```
Tornei di carte vicino a te: iscriviti, paga, gioca i turni e segui i risultati.
```

**Descrizione completa** (max 4000):

```
Mull2Five è la piattaforma dei tornei di giochi di carte collezionabili dei negozi italiani. Con l'app trovi un torneo, ti iscrivi e lo giochi dal telefono, dal check-in alla classifica finale.

TROVA UN TORNEO
• Cerca per nome, periodo, formato e livello, dal vivo od online.
• «Vicino a me» mostra i tornei più vicini, con la distanza.
• Ogni torneo ha orari, quota, posti, mappa, negozio e circuito.

ISCRIVITI E PAGA
• Iscrizione in pochi tocchi, con le domande dell'organizzatore e i codici sconto.
• Paghi online con carta o PayPal, oppure al banco il giorno del torneo.
• Lista d'attesa automatica quando i posti sono finiti.

GIOCA IL TORNEO
• Check-in e consegna della lista dal telefono.
• Turno, tavolo e avversario appena escono gli abbinamenti.
• Mandi il risultato, l'avversario lo conferma; classifica sempre aggiornata.

SCOPRI
• I negozi e i loro calendari.
• I circuiti, con regole, tappe e classifica.
• Il metagame: le liste dei tornei, gli archetipi, le carte più giocate e la matrice dei matchup.

IL TUO PROFILO
• Statistiche e storico, con il record per formato e per archetipo.
• Le tue liste, da scrivere, incollare o importare.
• Le notifiche: iscrizioni, abbinamenti, risposte alle segnalazioni.
• Profili per i figli più giovani, gestiti dal genitore.

Entri con email e password o con Google. Lo stesso account vale sul sito mull2five.it, dove i negozi organizzano i tornei.

Mull2Five non è affiliato a Wizards of the Coast né ad altri editori di giochi.
```

## Scheda dello store — inglese (traduzione)

**Short description**:

```
Card game tournaments near you: sign up, pay, play your rounds, see results.
```

**Full description**:

```
Mull2Five is the tournament platform for trading card game stores in Italy. With the app you find a tournament, sign up and play it from your phone, from check-in to the final standings.

FIND A TOURNAMENT
• Search by name, dates, format and level, in person or online.
• "Near me" shows the closest tournaments, with the distance.
• Every tournament shows times, fee, seats, map, store and circuit.

SIGN UP AND PAY
• Sign up in a few taps, with the organizer's questions and discount codes.
• Pay online by card or PayPal, or at the store on the day.
• Automatic waiting list when the seats are gone.

PLAY THE TOURNAMENT
• Check in and submit your decklist from your phone.
• Round, table and opponent as soon as pairings are out.
• Report your result, your opponent confirms it; standings always up to date.

DISCOVER
• Stores and their calendars.
• Circuits, with rules, stages and standings.
• The metagame: tournament decklists, archetypes, most played cards and the matchup matrix.

YOUR PROFILE
• Stats and history, with your record by format and archetype.
• Your decklists, typed, pasted or imported.
• Notifications: registrations, pairings, replies to your tickets.
• Profiles for younger children, managed by a parent.

Sign in with email and password or with Google. The same account works on mull2five.it, where stores run their tournaments.

Mull2Five is not affiliated with Wizards of the Coast or any other game publisher.
```

## Accesso all'app

Alcune funzioni vogliono un account. Si dà a Google un account **di prova**
creato apposta sul sito di produzione. Email e password le sceglie e le
inserisce chi gestisce la Play Console: non vanno scritte qui, il repository è
pubblico. Istruzioni da incollare:

```
Sign in from Profile → Sign in with the test account above. Tournament search, stores, circuits and the metagame work without an account.
```

## Pubblicità

L'app **non contiene pubblicità**.

## Sicurezza dei dati

Coerente con `frontend/privacy.html`. Tutto viaggia **cifrato** (HTTPS). Chi
usa l'app **può chiedere la cancellazione**: da Profilo → Account e privacy →
Elimina account, o dal sito. Il link da dare a Google è
`https://mull2five.it/elimina-account.html?app=android`.

| Tipo di dato (Google) | Raccolto | Condiviso | Obbligatorio | Perché |
|---|---|---|---|---|
| Informazioni personali → Nome | sì | no | sì | Funzionalità dell'app, Gestione dell'account |
| Informazioni personali → Indirizzo email | sì | no | sì | Gestione dell'account, Comunicazioni dello sviluppatore |
| Informazioni personali → ID utente | sì | no | facoltativo | Funzionalità dell'app (ID Wizards, collegamento con Google) |
| Posizione → Posizione approssimativa | sì | no | facoltativo | Funzionalità dell'app («vicino a me») |
| Informazioni finanziarie → Cronologia acquisti | sì | no | facoltativo | Funzionalità dell'app (quote dei tornei) |
| Messaggi → Altri messaggi in-app | sì | no | facoltativo | Funzionalità dell'app (segnalazioni) |
| Attività nelle app → Altri contenuti generati dagli utenti | sì | no | facoltativo | Funzionalità dell'app (liste dei mazzi, risultati) |
| ID dispositivo o altri ID | sì | no | facoltativo | Funzionalità dell'app (notifiche con Firebase) |
| Foto e video, File e documenti, Contatti, Salute | no | | | |
| Informazioni e prestazioni dell'app (arresti anomali, diagnostica) | no | | | |

Note per chi compila:
- **Condiviso** vuol dire dato a terzi per scopi loro. Stripe, PayPal, Firebase,
  Render e Supabase trattano i dati *per conto nostro*: per Google non è
  condivisione. Gli organizzatori dei tornei vedono nome ed email degli iscritti
  (privacy, punto 4): fanno parte del servizio che l'utente chiede iscrivendosi.
- **Dati della carta**: li tratta Stripe/PayPal nella loro pagina, l'app non li
  vede: non si dichiarano.
- **Posizione**: la chiede il telefono, solo approssimativa e solo se si tocca
  «vicino a me»; parte verso il server dentro la ricerca. Non è «trattata in modo
  temporaneo» finché i registri del server tengono l'indirizzo completo della
  richiesta.

## Classificazione dei contenuti (questionario IARC)

- Categoria: **Tutte le altre app** (non è un gioco, non è un social).
- Violenza, sesso, linguaggio, sostanze, gioco d'azzardo: **no**. Le immagini
  delle carte possono mostrare creature e combattimenti illustrati: sono
  illustrazioni fantasy, non violenza realistica.
- Gli utenti interagiscono? **Sì**, in modo limitato: le segnalazioni scritte al
  negozio o al sito. Nessuna chat fra utenti.
- Condivide la posizione con altri utenti? **No**.
- Acquisti digitali? **No**: le quote sono servizi fisici (il posto al torneo),
  pagati con Stripe/PayPal e non con la fatturazione di Google Play, che per i
  beni e servizi fisici non è richiesta.

## Pubblico di destinazione

- Fasce d'età: **13-15, 16-17, 18+** (l'account si apre dai 14 anni: termini e
  privacy, punto 9). Non è rivolta ai bambini: niente programma Famiglie.
- L'app potrebbe attirare i bambini? **No**.

## App per notizie, salute, finanza, governo

Tutte **no**.

## Note di rilascio

Si incollano tutte insieme nel campo *Note di rilascio* della versione (al
massimo 500 caratteri per lingua). Si riscrivono a ogni versione caricata.

### 2.1.0 (versionCode 4)

```
<it-IT>
• Per negozi e judge: i tornei si mandano avanti dal telefono, con turni, timer, risultati, penalità, iscritti e staff.
• Le partite ancora in gioco nel turno.
• Prima di avviare un torneo si vede chi resterebbe fuori e perché.
• Un turno sbagliato si rifà, e un torneo chiuso per errore si riapre.
• Avvisi se un torneo cambia data, ora o luogo.
• I nuovi link dei tornei si aprono nell'app.
</it-IT>
<en-US>
• For stores and judges: run tournaments from your phone, with rounds, timer, results, penalties, players and staff.
• Matches still playing in the round.
• Before starting a tournament, see who would be left out and why.
• Redo a wrong round, and reopen a tournament closed by mistake.
• Alerts when a tournament changes date, time or place.
• New tournament links open in the app.
</en-US>
<es-ES>
• Para tiendas y jueces: gestiona los torneos desde el móvil, con rondas, reloj, resultados, sanciones, inscritos y staff.
• Las partidas aún en juego en la ronda.
• Antes de empezar un torneo se ve quién se quedaría fuera y por qué.
• Una ronda equivocada se rehace y un torneo cerrado por error se reabre.
• Avisos si un torneo cambia de fecha, hora o lugar.
• Los nuevos enlaces de los torneos se abren en la app.
</es-ES>
<fr-FR>
• Pour les boutiques et les arbitres : gérez les tournois depuis le téléphone, avec rondes, chrono, résultats, pénalités, inscrits et staff.
• Les matchs encore en cours dans la ronde.
• Avant de lancer un tournoi, on voit qui resterait dehors et pourquoi.
• Une ronde erronée se refait, un tournoi clos par erreur se rouvre.
• Alertes si un tournoi change de date, d'heure ou de lieu.
• Les nouveaux liens des tournois s'ouvrent dans l'app.
</fr-FR>
<de-DE>
• Für Läden und Judges: Turniere vom Handy aus leiten, mit Runden, Timer, Ergebnissen, Strafen, Spielern und Team.
• Noch laufende Partien der Runde.
• Vor dem Start siehst du, wer draußen bleiben würde und warum.
• Eine falsche Runde neu paaren, ein versehentlich beendetes Turnier wieder öffnen.
• Hinweise, wenn sich Datum, Uhrzeit oder Ort ändern.
• Neue Turnierlinks öffnen sich in der App.
</de-DE>
```
