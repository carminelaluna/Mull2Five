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

### 2.2.9 (versionCode 14)

```
<it-IT>
• Il tuo Elo nelle Statistiche: lo vedi solo tu.
• Serve un arbitro? «Chiama il judge» dal tuo tavolo.
• Se il torneo ha più biglietti, per esempio con la cena, scegli il tuo all'iscrizione.
• Le liste copiate da Moxfield si leggono bene anche con le etichette.
• L'avviso di un negozio che segui apre la sua pagina.
• Per chi arbitra: durante il torneo c'è la scheda «Arbitra», con chi chiama e le liste.
</it-IT>
<en-US>
• Your Elo in Stats: only you can see it.
• Need a judge? Call one from your table.
• If a tournament has several tickets, for example with dinner, pick yours when you register.
• Decklists copied from Moxfield now read correctly even with tags.
• A notice from a store you follow opens its page.
• For judges: while a tournament is running, the Judge tab shows calls and decklists.
</en-US>
<es-ES>
• Tu Elo en Estadísticas: solo lo ves tú.
• ¿Hace falta un juez? Llámalo desde tu mesa.
• Si el torneo tiene varias entradas, por ejemplo con cena, eliges la tuya al inscribirte.
• Las listas copiadas de Moxfield se leen bien también con etiquetas.
• El aviso de una tienda que sigues abre su página.
• Para quien arbitra: durante el torneo, la pestaña Arbitrar muestra llamadas y listas.
</es-ES>
<fr-FR>
• Votre Elo dans les Statistiques : vous seul le voyez.
• Besoin d'un juge ? Appelez-le depuis votre table.
• Si le tournoi a plusieurs billets, par exemple avec le dîner, choisissez le vôtre à l'inscription.
• Les listes copiées de Moxfield se lisent bien même avec des étiquettes.
• L'avis d'une boutique suivie ouvre sa page.
• Pour les arbitres : pendant le tournoi, l'onglet Arbitrer montre les appels et les listes.
</fr-FR>
<de-DE>
• Dein Elo in den Statistiken: Nur du siehst ihn.
• Du brauchst einen Judge? Ruf ihn von deinem Tisch aus.
• Hat ein Turnier mehrere Tickets, zum Beispiel mit Abendessen, wählst du deins bei der Anmeldung.
• Aus Moxfield kopierte Listen werden auch mit Tags richtig gelesen.
• Der Hinweis eines Ladens, dem du folgst, öffnet seine Seite.
• Für Judges: Während des Turniers zeigt der Tab „Judge“ Rufe und Decklisten.
</de-DE>
```

### 2.2.8 (versionCode 13)

```
<it-IT>
• Le liste già viste si riaprono molto più in fretta: le immagini delle carte restano sul telefono.
• Per chi organizza: un avviso più chiaro quando un torneo mai avviato sta per essere cancellato.
</it-IT>
<en-US>
• Decklists you have already seen reopen much faster: card images stay on your phone.
• For organizers: a clearer notice when a tournament that was never started is about to be deleted.
</en-US>
<es-ES>
• Las listas que ya has visto se abren mucho más rápido: las imágenes de las cartas se quedan en el teléfono.
• Para quien organiza: un aviso más claro cuando un torneo que nunca se inició está a punto de eliminarse.
</es-ES>
<fr-FR>
• Les listes déjà vues se rouvrent bien plus vite : les images des cartes restent sur le téléphone.
• Pour les organisateurs : un avis plus clair quand un tournoi jamais lancé va être supprimé.
</fr-FR>
<de-DE>
• Bereits angesehene Decklisten öffnen sich viel schneller: Die Kartenbilder bleiben auf dem Handy.
• Für Veranstalter: ein klarerer Hinweis, wenn ein nie gestartetes Turnier bald gelöscht wird.
</de-DE>
```

### 2.2.7 (versionCode 12)

```
<it-IT>
• Le email di Mull2Five arrivano nella lingua che usi nell'app.
• Altri messaggi tradotti in inglese, spagnolo, francese e tedesco.
</it-IT>
<en-US>
• Mull2Five emails now arrive in the language you use in the app.
• More messages translated into English, Spanish, French and German.
</en-US>
<es-ES>
• Los correos de Mull2Five llegan en el idioma que usas en la aplicación.
• Más mensajes traducidos al inglés, español, francés y alemán.
</es-ES>
<fr-FR>
• Les e-mails de Mull2Five arrivent dans la langue que vous utilisez dans l'application.
• Davantage de messages traduits en anglais, espagnol, français et allemand.
</fr-FR>
<de-DE>
• Die E-Mails von Mull2Five kommen in der Sprache, die du in der App nutzt.
• Weitere Meldungen ins Englische, Spanische, Französische und Deutsche übersetzt.
</de-DE>
```

### 2.2.6 (versionCode 11)

```
<it-IT>
• Per chi organizza: "Rimuovi dal torneo" cancella chi è finito fra i giocatori per sbaglio.
</it-IT>
<en-US>
• For organizers: "Remove from tournament" deletes a player who was added by mistake.
</en-US>
<es-ES>
• Para quien organiza: "Eliminar del torneo" borra a quien se añadió por error.
</es-ES>
<fr-FR>
• Pour les organisateurs : « Supprimer du tournoi » efface un joueur ajouté par erreur.
</fr-FR>
<de-DE>
• Für Veranstalter: „Aus dem Turnier löschen“ entfernt versehentlich eingetragene Spieler.
</de-DE>
```

### 2.2.5 (versionCode 10)

```
<it-IT>
• Titoli in riquadri arrotondati, come sul sito, e carte un po' più chiare.
• La ricerca sta sotto il titolo e si legge meglio.
</it-IT>
<en-US>
• Titles in rounded panels, like on the website, and slightly lighter cards.
• Search sits below the title and is easier to read.
</en-US>
<es-ES>
• Títulos en recuadros redondeados, como en la web, y cartas un poco más claras.
• La búsqueda está debajo del título y se lee mejor.
</es-ES>
<fr-FR>
• Titres dans des cadres arrondis, comme sur le site, et cartes un peu plus claires.
• La recherche est placée sous le titre et se lit mieux.
</fr-FR>
<de-DE>
• Titel in abgerundeten Feldern wie auf der Website, und etwas hellere Karten.
• Die Suche steht unter dem Titel und ist besser lesbar.
</de-DE>
```

### 2.2.4 (versionCode 9)

```
<it-IT>
• Grafica nuova, la stessa del sito: ogni parte ha il suo colore, e i tornei sono carte con il giorno in grande.
• Negli elenchi vedi subito quanti posti sono liberi e se si gioca oggi o domani.
</it-IT>
<en-US>
• New look, the same as the website: each section has its own colour, and tournaments are cards with the day in large type.
• Lists show at a glance how many seats are left and whether it's today or tomorrow.
</en-US>
<es-ES>
• Nuevo diseño, igual que la web: cada sección tiene su color y los torneos son cartas con el día en grande.
• En las listas ves enseguida cuántas plazas quedan y si se juega hoy o mañana.
</es-ES>
<fr-FR>
• Nouveau design, identique au site : chaque section a sa couleur et les tournois sont des cartes avec le jour en grand.
• Les listes montrent tout de suite les places libres et si l'on joue aujourd'hui ou demain.
</fr-FR>
<de-DE>
• Neues Design wie auf der Website: Jeder Bereich hat seine Farbe, und Turniere sind Karten mit großem Tag.
• In den Listen siehst du sofort, wie viele Plätze frei sind und ob heute oder morgen gespielt wird.
</de-DE>
```

### 2.2.3 (versionCode 8)

```
<it-IT>
• Se la connessione cade mentre ti iscrivi o cambi la lista, l'app te lo dice e puoi riprovare: niente domande saltate, niente lista persa.
• Ora e batteria in alto si leggono anche con il telefono in tema chiaro.
</it-IT>
<en-US>
• If the connection drops while you register or change your decklist, the app tells you and you can try again: no skipped questions, no lost list.
• The time and battery at the top are readable when your phone uses the light theme.
</en-US>
<es-ES>
• Si se corta la conexión mientras te inscribes o cambias la lista, la app te avisa y puedes reintentar: sin preguntas saltadas ni listas perdidas.
• La hora y la batería de arriba se leen también con el móvil en tema claro.
</es-ES>
<fr-FR>
• Si la connexion se coupe pendant votre inscription ou la modification de votre liste, l'app vous le dit et vous pouvez réessayer : aucune question sautée, aucune liste perdue.
• L'heure et la batterie en haut se lisent aussi quand le téléphone est en thème clair.
</fr-FR>
<de-DE>
• Wenn die Verbindung beim Anmelden oder Ändern der Liste abbricht, sagt es die App und du kannst es erneut versuchen: keine übersprungenen Fragen, keine verlorene Liste.
• Uhrzeit und Akku oben sind auch lesbar, wenn das Handy das helle Design nutzt.
</de-DE>
```

### 2.2.2 (versionCode 7)

```
<it-IT>
• Quando non ci sono tornei in calendario, Eventi mostra gli ultimi giocati, con i risultati a un tocco.
</it-IT>
<en-US>
• When there are no tournaments on the calendar, Events shows the latest ones played, with results one tap away.
</en-US>
<es-ES>
• Cuando no hay torneos en el calendario, Eventos muestra los últimos que se han jugado, con los resultados a un toque.
</es-ES>
<fr-FR>
• Quand il n'y a pas de tournoi au calendrier, Événements affiche les derniers joués, avec les résultats en un geste.
</fr-FR>
<de-DE>
• Wenn keine Turniere im Kalender stehen, zeigt Events die zuletzt gespielten, mit den Ergebnissen nur einen Tipp entfernt.
</de-DE>
```

### 2.2.1 (versionCode 6)

```
<it-IT>
• Gli avvisi nuovi del sito si leggono per intero anche prima di aggiornare l'app.
• Chi organizza sa quando un torneo mai avviato sta per essere chiuso.
</it-IT>
<en-US>
• New kinds of notices from the site are shown in full even before you update the app.
• Organizers are told when a tournament that was never started is about to be closed.
</en-US>
<es-ES>
• Los avisos nuevos del sitio se leen completos incluso antes de actualizar la app.
• Quien organiza sabe cuándo un torneo que nunca empezó está a punto de cerrarse.
</es-ES>
<fr-FR>
• Les nouveaux types d'avis du site s'affichent en entier même avant de mettre à jour l'app.
• Les organisateurs sont prévenus quand un tournoi jamais lancé va être clôturé.
</fr-FR>
<de-DE>
• Neue Arten von Hinweisen der Website werden vollständig angezeigt, auch vor einem App-Update.
• Wer organisiert, erfährt, wenn ein nie gestartetes Turnier bald geschlossen wird.
</de-DE>
```

### 2.2.0 (versionCode 5)

```
<it-IT>
• Le liste dei mazzi si vedono con le immagini delle carte.
• Tocca una carta per ingrandirla e aprirla su Scryfall.
</it-IT>
<en-US>
• Decklists now show the card images.
• Tap a card to enlarge it and open it on Scryfall.
</en-US>
<es-ES>
• Las listas de mazos se ven con las imágenes de las cartas.
• Toca una carta para ampliarla y abrirla en Scryfall.
</es-ES>
<fr-FR>
• Les listes de decks s'affichent avec les images des cartes.
• Touchez une carte pour l'agrandir et l'ouvrir sur Scryfall.
</fr-FR>
<de-DE>
• Decklisten zeigen jetzt die Kartenbilder.
• Tippe auf eine Karte, um sie groß zu sehen und auf Scryfall zu öffnen.
</de-DE>
```
