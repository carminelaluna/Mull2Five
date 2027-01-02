# Chi può fare cosa

Due cose diverse, che conviene non confondere: il **ruolo dell'account** e
l'**incarico su un torneo**.

## Il ruolo dell'account

- **Giocatore** — si iscrive, carica liste, apre segnalazioni. Non vede il
  back-office e non vede nemmeno i link che ci portano ("Organizza" e il
  pulsante della home). La Regia gli si apre solo per i tornei in cui è judge.
  Vale anche per chi era organizzatore ed è tornato giocatore: non gestisce più
  nemmeno i tornei che aveva creato (`can_organize` in `services/stores.py`).
- **Organizzatore** — lo si sceglie alla registrazione sul sito, con password o con
  Google (dal 02/12 al 14/12/2026 non si poteva). Chi si era registrato come
  giocatore, o dall'app, lo **chiede dal suo profilo** (Account → "Chiedi di
  organizzare", `docs/pubblico.md`) e un admin accetta dalle Segnalazioni. Un admin può
  anche abilitarlo con l'email (Negozio → "Account organizzatore"), e così il
  titolare di un negozio, aggiungendolo allo staff (ma allora i tornei li
  gestisce e non li crea). Un admin può riportare chiunque a giocatore, dallo
  stesso riquadro. Fa tutto quello che fa un giocatore, più il back-office: i
  propri tornei, quelli dei negozi di cui fa parte e quelli in cui è nello
  staff. I tornei che gioca soltanto stanno ne "Le mie iscrizioni".
- **Admin** — in più: le statistiche del sito, l'import dal Wizards Locator, la
  creazione dei profili dei minori, abilitare gli organizzatori, eliminare un account su richiesta, le segnalazioni indirizzate al sito.

## L'incarico su un torneo

Indipendente dal ruolo: un giocatore può essere capojudge di un torneo.

**Chi arbitra non gioca.** Judge e capojudge di un torneo, o della manifestazione
che lo contiene, non ci si possono iscrivere: né da soli, né al banco, né con
l'importazione. E chi è iscritto non si può nominare judge: prima va ritirato.
Altrimenti si segnerebbe da solo il risultato. Negli altri tornei giocano come
tutti. La regola non tocca lo scorekeeper, che conferma quello che ha visto un
altro, né l'organizzatore (`services/tournament_access.py`, `ensure_not_judge` ed
`ensure_not_player`).

- **Organizzatore del torneo** — chi l'ha creato, o chi fa parte dello staff
  del negozio che lo organizza. Può tutto, compreso eliminare il torneo e
  vedere i pagamenti.
- **Capojudge** — uno solo per torneo. Fa scorrere i turni, rigenera gli
  abbinamenti, nomina e rimuove i judge. Non elimina il torneo e non vede i
  pagamenti.
- **Scorekeeper** — tiene il tabellone. Quando c'è, un judge **propone** il
  risultato dal tavolo e lui lo conferma prima che entri in classifica: due
  paia di occhi su ogni referto. Non può confermare quello che ha proposto lui.
- **Judge** — arbitra: risultati, penalità, deck check, tempo supplementare.
  Non decide la struttura del torneo. Dove non c'è uno scorekeeper, i suoi
  risultati entrano direttamente, come prima.

## Il negozio

- **Titolare** — apre il negozio, **crea i tornei**, gestisce lo staff, le chiavi
  API e gli incassi. Un negozio può avere più titolari.
- **Staff** — gestisce **tutti** i tornei del negozio: li modifica, li avvia, li
  chiude. Non ne crea, in nessun modo (nuovo, duplicato, ripetuto, calendario), e
  non apre un negozio suo. Eventi (il contenitore di un weekend) e circuiti invece
  li crea.

## Dal sito e dall'app

Creare e modificare un torneo si fa **solo dal sito**. Mandarlo avanti si fa dal
sito (Regia) e dall'app ("Tornei da gestire"), con gli stessi permessi.

## In pratica

| Azione | Chi |
|---|---|
| Creare un torneo (solo dal sito) | titolare del negozio, o admin |
| Modificare un torneo (solo dal sito) | organizzatore del torneo |
| Avviare il torneo | organizzatore del torneo |
| Generare il turno successivo | organizzatore **o capojudge** |
| Chiamare il judge a un tavolo | chi ci gioca; la annulla solo chi l'ha fatta |
| Inserire un risultato | organizzatore, capojudge, judge |
| Confermare un referto | organizzatore, capojudge, scorekeeper (non chi l'ha proposto) |
| Dare una penalità | organizzatore, capojudge, judge |
| Squalificare | organizzatore **o capojudge** |
| Leggere la lista di un giocatore | organizzatore sempre; capojudge e judge solo a torneo in corso |
| Nominare un judge | organizzatore **o capojudge** |
| Nominare il capojudge | solo l'organizzatore |
| Chiudere il torneo, riaprirlo | solo l'organizzatore |
| Correggere un risultato già scritto, anche a torneo chiuso | solo l'organizzatore |
| Codici sconto | solo l'organizzatore |
| Vedere i pagamenti, segnare una quota pagata | solo l'organizzatore |
