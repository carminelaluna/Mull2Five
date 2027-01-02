# Il lato pubblico

Quello che vede chi non ha ancora un account, e quello che un giocatore usa
tutti i giorni.

## La grafica

I colori sono quelli del marchio; cambia come si usano. Tre regole:

- **Il colore è una superficie.** Ogni parte del sito ha il suo, pieno, dietro al titolo e
  sulla voce accesa del menu: lime per giocare, verde acqua il metagame, ambra i circuiti,
  verde i negozi, bianco le pagine di chi è entrato. Lo dice `data-suit` sul `<body>`. La
  piastra è un riquadro tondo, largo quanto il contenuto e in fila con le carte; a tutta
  larghezza ci sono solo le parti della home. Sulla
  piastra i ruoli dei colori si rovesciano (`--ink`, `--accent`…): i pezzi dentro non hanno
  regole loro. Back-office e Regia non hanno piastra.
- **Un torneo è una carta** (`eventTile` in `js/catalog.js`): nome e costo in alto, il giorno
  al posto della figura, la riga del tipo, gli iscritti sui posti nel riquadro in basso a
  destra. Il colore dice il tipo di evento. La pagina del torneo è la stessa carta, grande.
  Negozi e circuiti usano la stessa carta con un conto al posto del giorno.
  Fa eccezione il **programma di una manifestazione** (`event-page.js`): lì il giorno è il
  titolo, e ogni torneo è una riga con ora, nome, posti e prezzo, perché a una fiera si
  scorre per ora. Oltre otto tornei su più giorni si vede un giorno alla volta, con un
  pulsante per giornata: si parte da oggi, o dal primo, e il giorno scelto resta
  nell'indirizzo (`giorno=2027-01-30`). Il luogo si scrive solo se i tornei non si giocano
  tutti nello stesso posto.
- **Si separa col fondo, non coi bordi.** I campi da riempire fanno eccezione (`--edge`).

**I difetti da cercare** prima di dire che una schermata è a posto. L'elenco è adattato e ridotto da
[unslop](https://github.com/heydamir/unslop) di Damir Sokolovsky ([@heydamir](https://x.com/heydamir)),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Dove dice il contrario di queste regole, valgono queste.

- **Spazi**: le righe di un elenco hanno la stessa altezza e lo stesso distacco; dentro un gruppo c'è meno
  spazio che fra un gruppo e l'altro; icone, scritte e numeri stanno ognuno in una colonna.
- **Effetti**: niente aloni, ombre colorate, testo sfumato o macchie di colore dietro al contenuto.
- **Una cosa in vista per schermata**, con un'azione principale sola. Se tutto è acceso, niente lo è.
- **Parole**: il titolo dice cosa si fa lì, e non andrebbe bene per un altro sito. Niente frasi da
  pubblicità, e mai numeri, voti o testimonianze che non sono veri. Una differenza dice rispetto a cosa.
- **Messaggi** (da [Design](https://github.com/anthropics/knowledge-work-plugins/tree/main/design), Anthropic,
  Apache-2.0): un errore dice cosa è successo e come si rimedia; un elenco vuoto dice da dove si comincia;
  una conferma dice cosa si perde, e il pulsante ha il nome dell'azione, non «OK».
- **Numeri**: un formato solo nella stessa schermata, incolonnati (`tabular-nums`).
- **Movimento**: niente che si ripete da solo, se non dice che qualcosa è in corso.
- **Una schermata già buona non si ridisegna**: si corregge quello che si è trovato, il resto si propone.

Le misure dell'accessibilità, quelle dello standard europeo EN 301 549 (WCAG, livello AA): testo 4,5:1
sul suo fondo, 3:1 se è grande e per il bordo dei campi; quello che si tocca è almeno 24×24; i titoli
non saltano un livello (sotto l'`h1` viene un `h2`, anche nascosto con `sr-only`); la pagina non esce
di lato a 320 pixel nemmeno con la spaziatura larga. Il rosso scritto su un grigio chiaro è
`--danger-ink`. Il primo Tab di ogni pagina è «Salta al contenuto» (`skipLink` in `js/site.js`).

Quello che la testata dice già non si ripete sotto: nei dettagli di un torneo non ci sono
formato, quota e iscritti. Com'è messo chi guarda ("✓ Iscritto", "Torneo concluso") è una scritta,
non un pulsante. `grazie.html` è tutta una piastra: lime a posto, ambra se manca qualcosa. Un
indirizzo sbagliato (torneo, negozio, circuito, profilo) ha la sua piastra, `showMissing`; un
guasto resta `showFailure`, con «Riprova». Il sito chiuso per lavori ha una pagina sua, `maintenance.html`,
che manda il server e che non chiede niente all'API. Le frasi della home si scrivono con `writeSentence`:
una tendina non va a capo, e con una scelta lunga la frase intera si fa più piccola.

Da 1000 pixel in su il menu è una colonna a sinistra; sotto è in alto, sul telefono in fondo.
I fogli: `styles.css` la base, `app.css` le schermate, `home.css` home e accesso,
`office.css` back-office e Regia. `display.html` e `timer.html` hanno il loro: lo schermo
del timer cambia tutto colore, lime, ambra negli ultimi cinque minuti, corallo nell'ultimo;
a tempo fermo mostra il turno, in grande.

## Trovare un torneo

- **Home** — parti a tutta larghezza, una sotto l'altra e tutte aperte, ognuna sul
  suo colore; ognuna è una frase, e le parole sottolineate si cambiano. Ci stanno solo le cose
  per giocare e il metagame, e **cambia con chi guarda**:
  - **chi non è entrato** ha **Gioca** ("Voglio giocare a *Modern* *questa
    settimana* *vicino a me*", coi tornei dei prossimi tre mesi e "Iscriviti") e
    **Metagame** ("In *Modern* il mazzo da battere è…", coi cinque mazzi più
    giocati negli ultimi 30 giorni, 90 o un anno se il mese è vuoto). Con meno di tre tornei in
    calendario **Gioca** si completa con gli ultimi giocati, che portano ai risultati;
  - **chi è entrato** ha in più **Il tuo torneo**: durante il torneo il tavolo,
    l'avversario e quanto manca; prima, il giorno e i passi che restano (quota,
    lista, check-in). **Circuiti** compare a chi è già in classifica in un circuito
    in corso, con la sua posizione (`GET /api/seasons/me/standings`);
  - **chi organizza** ha anche **Organizza**: formato, giocatori e ora danno gli
    orari dei turni, e "Crea questo torneo" apre il back-office col modulo già
    riempito.

  Sotto, gli avvisi sul telefono (spariscono a chi li ha accesi su quel browser) e,
  per chi non è entrato, l'invito ad aprire un account. L'ordine delle parti è in `js/hand.js`,
  le frasi in `js/home-text.js`, lo stile in `home.css`. La parte si può chiedere
  dall'indirizzo: `index.html#carta-metagame`.
- **Il movimento** (stesso ramo): cambiando pagina restano ferme intestazione e
  barra in basso e il fondo colorato della barra scivola sulla voce nuova; cambiando un
  filtro le schede scivolano al posto nuovo invece di ricaricarsi (`js/motion.js`).
  I menu si aprono di colpo, nitidi: **niente sfocature, niente testo ingrandito,
  rimpicciolito o inclinato mentre si muove**.  Le finestre hanno entrata e uscita, e sul telefono sono
  fogli che salgono dal basso e si chiudono anche trascinandoli giù dalla
  maniglia. Le carte di una lista si sollevano sotto il mouse, e a iscrizione
  riuscita partono cinque colori di scintille (`grazie.html`). Le regole sono in `styles.css`, sotto "Movimento"; "riduci movimento" spegne tutto.
- **Eventi** (`events.html`) — la ricerca vera: parole, stato (in programma o
  conclusi), dove si gioca (ovunque, nei negozi, online), tipo di evento,
  formato, REL, periodo, distanza. Lo stato della ricerca sta nell'indirizzo:
  ogni ricerca è un link da mandare a qualcuno.
  Le **parole** si cercano nel nome del torneo, nel luogo, nella città e nel nome del
  negozio, e ognuna deve esserci: "modern lucca" trova il Modern che si gioca a Lucca
  (`name` di `GET /api/tournaments`, che usa anche l'app; `services/search.py`). La città
  del negozio conta solo se il torneo non dice dove si gioca. Lo **Storico** cerca uguale.
  Sopra i tornei ci sono le **prossime manifestazioni**, al massimo quattro, qualunque sia
  il periodo scelto: quelle pubbliche, non finite e con almeno una tappa visibile
  (`GET /api/events/public?upcoming=true`). Spariscono con i filtri che valgono solo per i
  tornei (formato, tipo, livello, distanza, online, conclusi). Dalla pagina di una tappa,
  **"Fa parte di …"** riporta alla manifestazione; se la sua pagina non è pubblica, il nome
  lo vede solo chi ci lavora.
- **Negozi** e **Circuiti** — gli elenchi, con le pagine pubbliche di ciascuno.
  Il negozio conta i tornei come la ricerca degli eventi: **in programma** quelli
  pubblicati o in corso da oggi in poi, **conclusi** quelli che l'organizzatore
  ha chiuso (`_in_calendar` e `_CONCLUDED` in `routers/organizations.py`, per
  i numeri e per gli elenchi della pagina). Fino al 30/11/2026 li divideva per
  data: un torneo passato e mai chiuso, o una bozza, contava fra i conclusi, e
  il negozio diceva "3 conclusi" dove la ricerca ne trovava zero. Ora un torneo
  così non compare in nessuna delle due; le bozze non sono mai pubbliche.
- **Metagame** (`decklists.html`; nel menu era "Liste" fino al 30/11/2026) —
  l'archivio delle liste dei tornei conclusi che le hanno rese pubbliche, con
  il metagame. Dal 30/11/2026:
  - **niente Sealed e Draft**, né nel filtro né nei conti (`routers/archive.py`
    toglie i `limited_formats` del gioco): il mazzo nasce al tavolo e la lista
    quasi mai si carica, quindi gonfiavano il metagame di archetipi vuoti;
  - passando sopra una delle **carte più giocate** se ne vede l'immagine
    (`js/card-preview.js`, la stessa anteprima dell'editor delle liste);
  - la **matrice dei matchup**, come su MTGTop8 (`GET /api/decklists/matchups`):
    per i dieci archetipi più giocati, le vittorie di quello in riga contro
    quello in colonna, un pareggio vale mezza. Contano solo i match fra due
    liste dell'archivio con l'archetipo indicato; mirror, bye e turni di un
    segmento limited no;
  - il **nome del giocatore** porta al suo profilo pubblico (`player.html`), se
    ha un account: un ospite iscritto al banco non ne ha (`player_public_id`
    nullo). Lo stesso pulsante c'è nella finestra della lista.
  - gli archetipi sono un **mosaico**: una tessera
    per ciascuno dei dieci più giocati, più grande quanto più si gioca
    (`mosaicLayout` in `js/mosaic.js`, griglia di 12 colonne, due
    dove il riquadro è stretto: telefono, o filtri a lato su uno schermo medio). Ogni tessera dice la quota, liste, Top 8 e vittorie, e una
    barra per ciascuno degli ultimi otto tornei con i suoi Top 8 (`spark` e `stages`). Un clic apre in
    una nuova scheda **tutte le liste di quel mazzo** (dal 16/12/2026):
    `decklists.html?deck=…`, la stessa pagina col nome del mazzo in cima e senza
    metagame, con lo stesso formato e periodo, così le liste sono quante ne dice
    la tessera. `deck` di `GET /api/decklists` è il nome intero ("Burn" non
    prende "Rakdos Burn"), mentre il filtro "Archetipo" cerca anche un pezzo di
    nome. Accanto al titolo un menu passa a un altro archetipo, o a "Tutti gli
    archetipi" (`deck=tutti`). Sotto il mosaico, che si ferma a dieci, ci sono
    **tutti gli archetipi** col numero di liste. Sotto, le carte più
    giocate su due colonne. L'app ha ancora la tabella.
  - **il metagame è sempre di un formato** (dal 01/12/2026): tutti i formati
    insieme non dicono niente. La pagina parte dal formato con più liste nel
    periodo (`formats` di `/api/decklists/meta`, dal più giocato); "Tutti"
    resta per sfogliare le liste, e lì al posto del metagame c'è l'invito a
    scegliere un formato e la matrice dei matchup sparisce. Nell'indirizzo il
    formato di partenza non si scrive, "Tutti" è `format=tutti`. L'app fa lo
    stesso con "Tutti i formati".

**Com'è finito un torneo** sta nella sua pagina (`event.html`, `js/results.js`),
subito sotto il titolo: vincitore, classifica, tabellone e metagame, e accanto a
ogni giocatore con la lista il pulsante **Vedi lista** (anche il resto della riga
la apre). Vale per tutti, anche per chi ci ha giocato: fino al 16/12/2026 chi era
iscritto vedeva solo "✓ Iscritto", e gli altri un pulsante verso lo storico, con i
risultati in fondo all'elenco dei tornei. Se le liste non sono pubbliche, o nessuno
le ha caricate, la pagina lo dice. `history.html` è l'elenco dei tornei conclusi, e
il suo vecchio indirizzo con `?t=` porta alla pagina del torneo.

"Usa la mia posizione" ordina per distanza. La posizione resta sul dispositivo.

## Iscriversi

Dalla pagina del torneo. Serve un account; se il torneo lo chiede, si risponde
anche alle domande dell'organizzatore. Il pagamento è online (Stripe; PayPal
c'è, ma è spento) o al banco, secondo com'è configurato il torneo; dove i pagamenti
online sono spenti (oggi la produzione), o il negozio non ha collegato Stripe, si
paga solo al banco.

**Non si è iscritti senza pagare o senza scegliere il banco.** Il modulo mostra
solo i modi che il torneo accetta su questo sito:

- **al banco**: iscritto subito, la quota si paga il giorno del torneo;
- **Stripe o PayPal**: "Iscriviti e paga" porta dritto al pagamento. Il posto è
  tenuto per **30 minuti**; l'iscrizione vale quando il pagamento arriva, e solo
  allora parte l'email di conferma. Chi annulla su Stripe o PayPal torna alla
  pagina del torneo, non è iscritto e il posto si libera subito; chi chiude e
  basta lo perde allo scadere (un controllo ogni due minuti), e può iscriversi
  di nuovo. Il posto tenuto conta per la capienza: chi arriva dopo, a torneo
  pieno, va in lista d'attesa e viene promosso se il posto si libera. Con un metodo
  lento (addebito SEPA, Multibanco) i soldi arrivano dopo giorni: l'iscrizione dice
  "Pagamento in corso" e il posto resta suo. Se alla fine non arrivano il posto si
  libera, e lui riceve l'avviso.

A torneo pieno il pulsante diventa **"Entra in lista d'attesa"**, e lì non si paga
niente: la quota si chiede quando il posto arriva. Entrano tutti quelli che ci
stanno, in ordine, appena i posti bastano (un ritiro, o la capienza alzata); dopo
l'inizio del torneo non entra più nessuno. "Iscritti" sono quelli che hanno un
posto: chi aspetta in lista, e chi ha annullato prima di giocare, non si contano.
Un torneo concluso al posto dell'iscrizione ha il link ai risultati.

Un torneo gratuito non chiede niente, e in "Le mie iscrizioni" la riga del
pagamento non c'è (lo stesso con un codice che copre tutta la quota); uno solo online, con una quota, rifiuta
l'iscrizione senza un pagamento online. Se Stripe o PayPal rifiutano il
pagamento, o non rispondono entro una decina di secondi, l'iscrizione non nasce, il
posto torna libero e la pagina dice perché. Chi preme **Paga** una seconda volta
chiude la pagina Stripe di prima; chi ha già pagato, o ha un rimborso, non paga di
nuovo.

La quota è quella scritta sul pulsante. Se il negozio vende altri **biglietti**
(«Torneo e cena»), nel modulo compare un menu coi prezzi, e quelli esauriti non si
scelgono; in «Le mie iscrizioni» si legge quale si è preso. Chi ha
un **codice sconto** lo scrive nel modulo d'iscrizione: un codice scaduto,
esaurito o di un altro torneo blocca l'iscrizione subito, invece di far credere
a uno sconto che al banco non c'è. Da lì in poi quel prezzo è suo, anche se
il negozio ritira il codice.

Un torneo concluso non accetta iscrizioni, nemmeno se la data è più avanti.

**La lista già fatta.** Se il torneo chiede la lista e chi si iscrive ne ha di
salvate in "Le mie liste", il modulo d'iscrizione ha un menu **La tua lista**
(uno per porzione in un evento misto): prima le liste del formato del torneo,
mai quelle di un altro gioco o vuote. La lista scelta parte insieme
all'iscrizione, prima di andare a pagare; se l'invio non riesce l'iscrizione
resta, e la pagina di ringraziamento ricorda di caricarla. Chi iscrive il
figlio sceglie fra le liste del figlio. Da iscritto, accanto a "✓ Iscritto",
**Invia la lista** (o **Cambia la lista**, se è già arrivata) apre lo stesso
menu, finché le liste sono aperte; per incollarla o caricarla da file si passa
da "Le mie iscrizioni". Una lista che non rispetta le regole del formato
arriva lo stesso, e il messaggio dice di controllarla. Chi sceglie la lista e
poi non paga online sparisce dal torneo con la lista; quella salvata resta.

**Il QR dell'iscrizione.** Sotto il pulsante d'iscrizione, finché il torneo è
aperto (non quelli importati dal Locator), c'è **▦ QR iscrizione**: apre una
finestra col QR, da far inquadrare a chi è accanto, con "Copia link" e il
"Foglio da stampare" (`qr.html`, lo stesso del back-office). Lo vede chiunque:
il QR contiene solo l'indirizzo della pagina. Chi lo inquadra arriva su
`event.html?id=<codice>&iscriviti=1`, e la finestra d'iscrizione si apre da sola;
senza accesso passa dal login e torna lì.

## Il profilo e le sue schede

**Dal 18/12/2026 (ramo `frontend-fase-1`)** in alto ci sono Eventi, Iscrizioni,
Metagame, Circuiti, Organizza (solo per lo staff: dal 21/12/2026 non la vede nemmeno
chi non è entrato) e Negozi, in quest'ordine, e
dopo l'accesso un pulsante col proprio nome apre il **menu dell'account**:
Profilo e statistiche, Le mie iscrizioni, Le mie liste, Account e lingua,
Segnalazioni, Organizza (solo staff) ed Esci (`accountMenu` in `js/catalog.js`).
**Sul telefono** il menu in alto lascia il posto a una **barra in basso** con
Eventi, Iscrizioni, Metagame e Profilo (Accedi, per chi non è entrato), e la
lingua si sceglie in fondo alla pagina (`bottomBar` in `js/site.js`). Quello che
segue descrive com'era prima, e vale ancora sul sito pubblicato.

Dal 01/12/2026 in alto, dopo l'accesso, ci sono solo **Profilo**,
**Segnalazioni** ed **Esci**. Iscrizioni, liste e account sono **schede del
profilo** (`js/profile-tabs.js`): Statistiche (`player.html?p=…`, il proprio
profilo pubblico), Iscrizioni (`my-registrations.html`), Liste (`decks.html`) e
Account (`account.html`). Ogni scheda è la sua pagina, quindi il suo indirizzo
resta un link da salvare; il profilo pubblico di un altro giocatore le schede
non le ha. La privacy sta nella scheda Account, dove la si cerca: prima era in
fondo a "Le mie iscrizioni".

**Esci** da una di queste pagine, o da Segnalazioni, porta alla home; da una
pagina pubblica (un torneo, un negozio, la ricerca) si resta dove si è
(`leavesOnLogout` in `js/catalog.js`). L'app fa lo stesso: "Esci" nel Profilo
torna alla scheda Eventi. Dal 14/12/2026 "Esci" chiede prima conferma, sul sito
(`askLogout` in `js/session.js`, per tutte le pagine) e nell'app; lo stesso vale
per "Esci da tutti i dispositivi".

## Le mie iscrizioni

`my-registrations.html`, la scheda Iscrizioni del profilo. In cima il torneo in
corso, poi dal più vicino; i conclusi stanno sotto, in "Tornei giocati":

- i tornei a cui sei iscritto, con la quota che devi davvero — il
  codice sconto è già contato, col codice accanto — lo stato del pagamento e il
  check-in;
- il **tuo abbinamento** del turno in corso, quante **partite mancano** alla fine
  del turno e, richiudibili, **tutti gli
  abbinamenti** e la **classifica completa**, con la tua riga evidenziata
  (se il torneo non li nasconde);
- in un torneo di **Commander a quattro** il tuo abbinamento elenca tutto il tavolo in
  ordine di posto. Invece del punteggio si dice **chi ha vinto**, o che è patta, e lo conferma
  un altro qualunque del tavolo. Chi ha perso a tavolino legge che per lui il turno è finito.
  La home dice tavolo, posto e con chi si gioca;
- **Chiama il judge**, sul proprio tavolo finché non c'è un risultato: in Regia il
  tavolo diventa «serve judge» e chi arbitra riceve l'avviso (se nello staff non c'è
  nessun judge, chi gestisce il torneo). Due tocchi, o tutti e due i giocatori, fanno
  un avviso solo. «Annulla la chiamata» ce l'ha solo chi l'ha fatta: l'avversario vede
  «Judge chiamato» e non può zittirla. Quando il judge la chiude, la pagina se ne
  accorge entro mezzo minuto;
- il **check-in**: il pulsante "Fai il check-in" se l'organizzatore ha acceso
  "I giocatori fanno il check-in da soli" (Impostazioni del torneo), altrimenti
  la riga dice che si fa al banco. La home ricorda di farlo;
- la **lista**: si carica, si corregge fino alla scadenza, si sceglie fra
  quelle salvate o si carica da file;
- il **ritiro**, a torneo iniziato, e **Annulla iscrizione**, prima: mai i due
  pulsanti insieme, perché ritirarsi prima dell'inizio non chiedeva il rimborso; se avevi pagato e mancano più di 24 ore, il rimborso parte da
  solo quando si può: pagato con carta, Stripe lo
  restituisce subito dal conto del negozio. Pagato al banco, sul PayPal del negozio o con
  un rimborso che il fornitore rifiuta, resta **rimborso richiesto** e lo
  decide l'organizzatore; il messaggio dopo l'annullamento dice quale dei due.
  Se è il negozio ad annullare un torneo in cui c'erano pagamenti, chi era
  ancora iscritto lo trova qui come **Annullato**; chi aveva già annullato no.
  La quota torna indietro a tutti, anche a meno di 24 ore e a chi si era
  ritirato tenendola, perché il torneo non si gioca: pagata online sul conto
  della piattaforma parte subito, le altre restano **rimborso richiesto** e le
  decide il negozio (tutte, se il torneo era già iniziato);
- **eliminare l'account** (dal profilo) annulla le iscrizioni ai tornei non
  ancora iniziati, sue e dei figli, con le stesse regole: il posto passa a chi
  aspetta e chi ha pagato chiede il rimborso. Da un torneo in corso ci si ritira.
  Le partite giocate restano come «Utente eliminato», senza ID e senza le
  risposte ai moduli (`leave_tournaments` e `delete_my_account`);
- **scaricare i propri dati**: iscrizioni con risposte, liste e pagamenti,
  segnalazioni, notifiche, tag e sospensioni dei negozi (senza il motivo), e le
  stesse cose per ogni figlio;
- i **profili che gestisci** (i figli): li iscrivi e paghi tu, al tavolo
  giocano col loro nome. Per aggiungerne uno si apre una segnalazione: nasce un
  account per un minore, quindi lo creiamo noi. **Eliminarlo** si può sempre, anche
  a torneo in corso: esce dai tornei e i risultati restano come «Utente eliminato».

## Entrare: password o Google

`login.html` ha le due schede, **Accedi** e **Registrati**, e in cima il bottone
**Accedi con Google** (o **Registrati con Google**, a seconda della scheda), poi
"oppure" e il modulo. La frase grande dice perché si entra: tornare a giocare,
completare l'iscrizione lasciata a metà, aprire il back-office. "Registrati" dalle
altre pagine porta a `login.html#registrati`, con la scheda già aperta. Nuova dal
21/12/2026. Il bottone c'è solo se il sito ha le credenziali Google
(`GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET`, vedi `docs/hosting.md`).

**Le email arrivano nella lingua del sito** (dal 24/12/2026): quella scelta per ultima, sul sito o
nell'app. Chi non è più entrato da allora le riceve in italiano. Gli annunci restano come li scrive
chi organizza.

**L'email si conferma** (dal 22/12/2026). Chi si registra con la password riceve un
link, valido 7 giorni, che apre `confirm-email.html`. **L'account funziona subito**:
ci si iscrive, si manda la lista e si gioca anche senza averlo aperto, perché in negozio
un'email in ritardo non deve lasciare fuori nessuno. Finché l'indirizzo non è confermato,
però, dei tornei avvisa solo la campanella, e chi organizza non invita per email. Lo
ricordano un avviso dopo la registrazione, una riga nella campanella e la scheda
Account, dove "Rimanda il link" lo manda di nuovo (5 volte al giorno). Confermano
l'indirizzo anche la password scelta col link, il cambio di email e Google con la
stessa email. Chi aveva già un account il 22/12/2026 non deve fare niente. Se qualcuno
ha aperto un account col proprio indirizzo, lo si riprende con "Password dimenticata".

Con Google succede una di tre cose:

- **l'account Google è già collegato** a un account di qui: si entra in quello;
- **c'è già un account con la stessa email** (aperto con la password, o creato
  al banco dall'organizzatore): si entra in quello e Google gli resta collegato.
  Nessun doppione. **Se l'account aveva una password, questa si spegne**, e con
  lei le sessioni aperte e i link di reset già spediti; arriva un'email che lo
  spiega. Il motivo: un account con la password si apre anche prima di
  confermare l'email, e chi avesse aperto un account con l'indirizzo di un altro resterebbe dentro con
  la sua password. Chi la vuole ancora ne sceglie una nuova da "Password
  dimenticata". Succede solo alla prima unione: dopo, Google è già collegato;
- **nessun account**: un ultimo passo chiede nome, età minima, termini e tipo di
  account (giocatore o organizzatore), come la registrazione con la password, e
  l'account nasce.

Vale solo un'email che Google ha verificato: le altre vengono rifiutate.

Nella scheda **Account** del profilo (`account.html`, `js/account.js`), che ha anche
"Scarica i miei dati", "Elimina account" ed "Esci da tutti i dispositivi":

- **Collega Google** — collega l'account Google a quello con cui sei dentro,
  anche se ha un'altra email; da Google si torna alla scheda Account. Qui la password resta: chi è dentro ha già
  dimostrato di conoscerla;
- **Scollega Google** — solo se resta la password per entrare;
- **Scegli una password** — per chi non ne ha una (nato con Google, o con la
  password spenta dall'unione): arriva
  l'email di "Password dimenticata". Dopo, Google si può scollegare.
- **Cambia password** (dal 01/12/2026) — chiede quella di adesso e la nuova
  (`POST /api/auth/me/password`); gli altri dispositivi escono, questo riceve
  un token nuovo e resta dentro. Le password sbagliate contano come quelle del
  login: dopo cinque la password si ferma, fino a mezz'ora dal primo errore, e la
  pagina dice quanti minuti mancano. Si ferma la password, non l'account: con Google
  si entra lo stesso, sennò chiunque chiuderebbe fuori un altro sbagliandogli la
  password. Google però il blocco non lo toglie; lo toglie una password nuova.
- **Cambia email** (dal 01/12/2026) — chiede la nuova e la password
  (`POST /api/auth/me/email`). **Il cambio non è immediato**: arriva un link
  alla casella nuova, valido 24 ore, e solo il clic su "Conferma email" in
  `confirm-email.html` lo fa (`POST /api/auth/confirm-email`); alla casella
  vecchia arriva un avviso. Il motivo: altrimenti una sessione
  rubata basterebbe a portarsi via l'account. Si conferma col pulsante e non
  all'apertura, perché alcune caselle aprono da sole i link per controllarli.
  Il link vale una volta: porta l'email di prima. Chi non ha una password
  sceglie prima quella.

Il collegamento con Google finisce nel file di "Scarica i miei dati" e sparisce
con "Elimina account".

## Il profilo pubblico

`player.html?p=…`, raggiungibile da "Profilo" e dal link che si può copiare;
il proprio è la scheda Statistiche del profilo.
L'indirizzo usa un identificativo casuale, mai l'email: si condivide senza
rivelare niente.

Sul proprio c'è anche **«Il tuo Elo»**, che nessun altro vede: un punteggio da 10 partite
in su, «provvisorio» fino a 30. Contano le partite a due dei tornei chiusi, non i turni
liberi, le patte 0-0, le sconfitte a tavolino e i tavoli da quattro. Dopo una chiusura
ci mette fino a cinque minuti. Nell'app c'è dalla 2.2.9.

Ci sono punti, record, tornei giocati e inviti ottenuti, lo storico torneo per
torneo e — per chi ha giocato — **dove vince**: il win rate per formato e per
archetipo, l'uno accanto all'altro. Un 50% complessivo può essere 75% in Modern
e 25% in Legacy, e finché c'era solo il totale non si vedeva. Contano solo i
tornei con la classifica pubblica; l'archetipo compare se è stato scritto con
la lista, e solo a torneo concluso e con le liste pubbliche.

## Le email che arrivano

Solo se l'organizzatore tiene accese le email del torneo:

- **iscrizione confermata**, **abbinamenti pronti**, **torneo iniziato**,
  **pagamento ricevuto**;
- il **promemoria del giorno prima**, una volta sola, con dove e quando si
  gioca, il link alla pagina del torneo e — se risulti ancora da pagare — la
  quota che manca;
- la **promozione dalla lista d'attesa**: il posto si è liberato ed è tuo.
  Se il torneo si paga solo online, è tuo per sei ore, con il link per pagare e
  l'ora entro cui farlo: scadute quelle, torni in fondo alla coda e il posto
  passa al prossimo. Al banco o gratis non c'è nessuna scadenza: l'email dice
  solo la quota da pagare il giorno del torneo. Dopo l'inizio del torneo
  l'orologio si ferma.

Sempre, anche con le email del torneo spente: il **torneo annullato**, dalla
casella dei pagamenti, a chi era iscritto o in lista d'attesa e a chi aveva una
quota di mezzo. Dice cosa succede alla quota: il rimborso è partito e torna sul
metodo con cui si è pagato, oppure la richiesta è registrata e la restituisce
il negozio; chi non aveva pagato non deve fare niente. Sempre anche il
**cambio di data, ora o luogo** (dal 15/12/2026), con quelli nuovi.

Chi viene tolto da un torneo dallo staff lo trova nella campanella, e per email
se quelle del torneo sono accese.

## La campanella

Dal 25/11/2026, in alto accanto alla lingua, a chi è collegato: lo **storico
delle notifiche**, in un menu a tendina. Ci finisce tutto quello che il sito
dice da solo — iscrizione confermata o lista d'attesa, posto liberato,
pagamento ricevuto, promemoria del giorno prima, torneo iniziato, abbinamenti
di ogni turno, il **risultato da confermare** (l'avversario l'ha segnato: va
confermato o rifiutato, dal 02/12/2026), la **chiamata al judge** (a chi arbitra: porta
in Regia), i **tornei nuovi di un negozio seguito**, annunci dell'organizzatore, torneo
annullato, data, ora o luogo cambiati, iscrizione tolta dallo staff (o ritiro, a
torneo iniziato), segnalazioni
nuove e risposte — **anche con le email del torneo
spente**: quell'interruttore spegne le email, non la campanella. Le risposte
alle segnalazioni e i risultati da confermare, che email non ne mandano,
arrivano solo qui (e sul telefono, con l'app). A chi è stato iscritto da altri e non è
mai entrato le email non partono: trova tutto nella campanella il giorno che entra.

Il numero sulla campanella sono quelle non lette; aprire il menu le segna come
viste, e quelle nuove restano evidenziate finché è aperto. Ogni riga porta alla
pagina giusta (il torneo, Le mie iscrizioni, Segnalazioni). Un genitore vede
anche quelle dei profili che gestisce, con "Per <nome>". Dopo 90 giorni se ne
vanno da sole; con l'account se ne vanno tutte, e l'esportazione dei dati le
contiene.

Come è fatta: `services/inbox.py` le scrive (le chiamano `services/notifications.py`,
gli annunci, la lista d'attesa, il promemoria, le risposte alle segnalazioni),
`routers/notifications.py` le serve (`GET /api/notifications`, `/unread`,
`POST /read`), `js/inbox.js` le mostra. Il server salva il tipo e i pezzi della
frase, non la frase: la scrive chi la mostra, nella lingua di chi legge. Un tipo
nuovo vuole la sua frase in `phrase()` (e nell'app), o compare come "Notifica".
Per l'app installata, che può essere più vecchia del tipo, l'elenco porta anche la
frase del server (`headline`, coi segnaposto in `headline_params`, la stessa delle
notifiche del browser): dalla 2.2.1 l'app la traduce coi dizionari del sito.
L'app Android le mette anche fra le notifiche del telefono, all'istante se c'è
Firebase (`services/fcm.py`): vedi `docs/android.md`.

### Seguire un negozio

Nella pagina di un negozio c'è **Segui** (senza account porta all'accesso). Chi segue trova nella
campanella l'avviso dei tornei nuovi, e dalla scheda Account, «Negozi seguiti», smette quando vuole. Il
negozio vede **quanti** lo seguono, mai chi. Email non ne partono: aspettano il parere del legale.

L'avviso parte quando il negozio non pubblica niente da venti minuti (`services/store_follows.py`, nel giro
dei dieci minuti): più tornei insieme, una serie o un calendario incollato, sono **un avviso solo** che porta
alla pagina del negozio, e uno annullato subito non avvisa nessuno. Non si annunciano bozze, tornei passati o
importati; chi è sospeso da quel negozio non riceve niente.

### A sito chiuso: computer e iPhone

In fondo al menu della campanella, e in "Le mie iscrizioni", si accendono le
notifiche su quel dispositivo: da lì in poi arriva tutto quello che finisce nella
campanella, anche a sito chiuso. Uscendo dall'account si spengono; "Esci da tutti
i dispositivi" e il cambio di password le fermano ovunque.

**Su iPhone e iPad** funzionano solo col sito aggiunto alla schermata Home (iOS
16.4 o più recente). In Safari la riga della campanella porta a **`iphone.html`**,
che spiega i passaggi: Condividi, "Aggiungi alla schermata Home", entrare di
nuovo dall'icona, accendere le notifiche. Il passaggio sulle notifiche compare
solo se il server le può mandare.

Come è fatta: `js/push.js` iscrive il browser, `services/browser_push.py` manda.
Il messaggio è cifrato per quel browser, quindi dentro c'è già la frase, nella
lingua che aveva la pagina: un tipo nuovo vuole la sua frase anche in `headline()`,
uguale a quella di `phrase()` (lo controlla `tests/test_browser_push.py`). Il
service worker (`public/sw.js`) lo registra solo chi accende le notifiche, e non
tocca l'API né gli altri siti: la CSP gli bloccherebbe le immagini delle carte.
Servono le chiavi su Render: `docs/hosting.md`, "Le notifiche del browser".

## Le mie liste

`decks.html`. Un costruttore con ricerca carte e controllo delle regole del
formato, oppure la modalità testo. Da qui una lista si può **inviare
direttamente a un torneo** a cui sei iscritto, senza copiare e incollare. Lo
stesso al contrario: dalla pagina del torneo (iscrivendosi o da iscritto) e
dalla finestra "Carica lista" di "Le mie iscrizioni" si sceglie una delle liste
salvate. Quali offrire e in che ordine lo decide `js/saved-decks.js`.

**Il nome del mazzo è obbligatorio** quando si manda una lista (dal 03/12/2026),
anche per lo staff che la carica al banco. Si sceglie da una tendina con i mazzi
del formato; con "Altro: lo scrivo io" si scrive (`js/deck-name.js`, `GET
/api/decks/names`). I nomi di base stanno in `services/deck_names.py` e
invecchiano, soprattutto in Standard: si aggiornano lì. A quelli si aggiungono i
nomi usati almeno due volte nei tornei conclusi con le liste pubbliche. Un formato
senza nomi mostra solo il campo da scrivere. Una lista salvata senza nome del
mazzo, scelta dalla pagina del torneo, usa il nome della lista. Il server accetta
ancora una lista senza nome: l'app installata prima non lo chiede.

**I nomi delle carte diventano inglesi** quando la lista si manda o si salva
(`english_deck` in `services/card_names.py`, dal 15/12/2026): "4 Fulmine" si
rilegge "4 Lightning Bolt", "lightnig bolt" pure. Vale per ogni strada — il sito,
l'app, lo staff dal back-office, "Le mie liste" e il pulsante "Controlla
legalità" — perché lo fa il server prima di salvare. Cambia solo il nome:
quantità, sideboard, ordine delle righe, set e foil restano com'erano. Il server
guarda, nell'ordine: il nome inglese; il nome stampato in un'altra lingua,
qualunque sia; un nome inglese con un errore di battitura; un nome italiano con
un errore di battitura. Una lettera sbagliata nei nomi fino a 14 lettere, due in
quelli più lunghi, oppure le stesse parole in un altro ordine. Le carte a due
facce prendono il nome della faccia davanti, le split quello intero
("Wear // Tear").

Se le carte possibili sono due, o nessuna, la riga resta com'è scritta: si vede
dal riquadro senza immagine, e si corregge a mano. Se Scryfall non risponde la
lista si salva lo stesso, con i nomi trovati fin lì; rimandarla la completa. La
pagina dice quali nomi sono cambiati, tranne quando erano solo maiuscole o punteggiatura (`renamed` nella risposta), e nello storico
(`decklist_revisions`) resta il testo com'era scritto.

**Tante liste insieme** (dal 17/12/2026, `services/deck_check.py`). Le ricerche a
Scryfall vanno in fila, due al secondo, e prima della chiusura delle liste arrivano
tutte insieme. Chi manda la lista aspetta cinque secondi per le ricerche; quello che
resta lo finisce il server subito dopo, una lista alla volta, e la lista passa
all'inglese da sola. Finché non ha finito si controlla solo quante carte sono:
"56 Montagna" non deve sembrare una lista sbagliata. Mentre si aspetta Scryfall
nessuno tiene occupato il database, quindi le altre pagine non rallentano. Una lista
da finire lo dice il database (`names_pending`): se il server si riavvia, o Scryfall
non risponde, la riprende il giro di `finish_pending` un minuto dopo l'avvio e poi
ogni dieci, per i tornei degli ultimi sette giorni. Test in `tests/test_deck_check.py`.

**Come si guarda una lista** (`js/deck-view.js`, dal 25/11/2026), uguale
nell'archivio, nello storico, in Le mie iscrizioni, nel costruttore e nel
back-office. Tre modi:

- **Immagini**: le carte del main ordinate per tipo, poi per costo, poi per
  nome, con il numero di copie sulla carta; il sideboard in colonna a destra,
  le carte una sopra l'altra in modo che se ne leggano i titoli. Sul telefono
  il sideboard va sotto.
- **Testo**: la lista divisa per tipo (Creature, Istantanei, Terre…) con il
  costo di mana.
- **Grafica**: un'immagine da scaricare e condividere, 16:9 o 1:1 — titolo,
  giocatore, torneo, piazzamento, il main e il sideboard. La disegna il browser
  su un canvas.

Nelle **Immagini** e nel **Testo** ogni carta è un link alla sua pagina su
Scryfall, in una scheda nuova (16/12/2026). L'indirizzo lo dà
`/api/cards/lookup` nel campo `url`; per una carta che non trova, il link è la
ricerca col nome esatto. Nell'app le liste si vedono allo stesso modo,
immagini o testo (`ui/DeckView.kt`): si tocca una carta per vederla grande, e
da lì "Apri su Scryfall".

Le carte le chiede il server a Scryfall (`POST /api/cards/lookup`, con la cache;
pubblica, perché l'archivio è pubblico): il browser non può chiamare
`api.scryfall.com`, che la Content-Security-Policy non permette, ed è per questo
che prima le immagini non comparivano. Le immagini arrivano da
`cards.scryfall.io`, che `img-src` permette e che manda gli header CORS: senza,
la grafica non si potrebbe scaricare.

**Le immagini piccole** (30/11/2026): `/api/cards/lookup` dà anche
`image_small`, la versione da 146 px di Scryfall, e la griglia le offre tutte e
due con `srcset`. Lo schermo normale e il telefono prendono la piccola, un sesto
del peso; la "normal" (488 px) resta agli schermi ad alta densità del computer e
alla grafica. Prima una lista di trenta carte scaricava sempre le normal e ci
metteva secondi a comparire. In più la pagina apre subito la connessione a
`cards.scryfall.io` (`preconnect`), mentre il server cerca ancora le carte.

## Segnalazioni

`tickets.html`. Si apre una segnalazione e si sceglie a chi:

- **all'organizzatore di un torneo** — un risultato sbagliato, un pagamento,
  un profilo da aggiungere;
- **a chi tiene il sito** — un account, qualcosa di rotto.

Chi la riceve risponde nella stessa conversazione. Finché aspetti è "In
attesa"; quando ti rispondono diventa "Risposta". Una segnalazione chiusa si
può riaprire.

**Chiusa, si cancella da sola dopo due anni** (dal 02/01/2027), e la data è scritta nella
conversazione. Chi l'ha ricevuta può premere **Conserva** se riguarda una contestazione, un
rimborso o una causa: resta finché non toglie il segno. Quelle mai chiuse restano
(`services/tickets.py`, un giro ogni ora).

**Chi la riceve lo sa per email** (dal 25/11/2026): quando ne nasce una,
"Nuova segnalazione: <oggetto>" arriva a chi può leggerla, tranne chi l'ha
aperta — gli admin se è per il sito; se è per un torneo chi lo organizza, chi
tiene l'evento che lo contiene e lo staff del negozio (`recipients` in
`routers/tickets.py`). Dentro ci sono il primo messaggio e il link a
`tickets.html`, dove si risponde dalla scheda **Ricevute** (compare solo a chi ne
ha). Le risposte successive non mandano email.

### Per chi organizza

`organizers.html` spiega cosa offre il sito a un negozio o a un gruppo, quanto costa e come si
comincia. Ci si arriva dalla home (chi non è entrato), da Negozi e da Google. Il pulsante cambia
con chi guarda: «Crea un account» apre la registrazione già su «organizzare tornei»
(`login.html#organizza`), un giocatore va al modulo qui sotto, chi organizza al back-office.

**I soldi.** Usare il sito è gratis; Mull2Five guadagna da una percentuale sulle quote pagate
online, niente al banco. La pagina lo dice sempre. La riga sotto la scrive il server
(`GET /api/payments/options`): che i pagamenti online sono spenti, oppure la percentuale vera
(`PLATFORM_FEE_PERCENT`). Con la percentuale a 0, o se il server non risponde, non c'è.
**Se cambia il modo di guadagnare, si cambia anche questa pagina.**

### Chiedere di organizzare

Dal 16/12/2026 chi è giocatore diventa organizzatore con un modulo: **Profilo →
Account → "Chiedi di organizzare"** (solo dal sito). Mette il nome del negozio o del
gruppo, la città e, se vuole, che tornei farebbe. La richiesta arriva agli admin come
segnalazione al sito (`tickets.kind` = `organizer`, schema `0021`), con l'email e la
notifica di tutte le altre; finché aspetta non se ne manda una seconda, e nella scheda
Account al posto del modulo c'è "Vedi la richiesta".

L'admin la apre in **Segnalazioni → Ricevute** e preme **"Abilita a organizzare"**:
l'account cambia ruolo, la richiesta riceve la risposta e si chiude, e a chi l'ha
mandata arrivano un'email e la notifica. Per dire di no si risponde nella conversazione
e poi si chiude: chiuderla e basta non avvisa nessuno. Dopo, la si può rimandare.
Abilitare con l'email dal back-office chiude anche la richiesta in sospeso
(`services/organizer_requests.py`).

Il ruolo sta nel token: le pagine Account, Segnalazioni e back-office se ne accorgono e
lo rinnovano (`syncRole` in `session.js`), così "Organizza" compare senza uscire e
rientrare. Un profilo gestito non può chiederlo.

## Il torneo nei link

Dal 15/12/2026 nei link c'è un **codice casuale** (`event.html?id=k7m2qx9dfa`,
`display.html?t=k7m2qx9dfa`) al posto del numero progressivo: dieci caratteri,
senza quelli che si confondono (0 e o, 1, i e l). Sta in `tournaments.public_id`
(schema `0018`); `Tournament.ref` sul server e `tournamentRef` in
`js/tournament-link.js` sono quello che si scrive in un link nuovo.

**I link col numero restano validi**, perché stanno nei QR già stampati e nelle
email già partite: la pagina chiede a `GET /api/tournaments/by-ref/{ref}` quale
torneo è, e nella barra mette il codice. Il resto dell'API usa il numero. Anche
la campanella lo tiene (`services/inbox.py`): l'app installata capisce solo
quello. Il codice non è un segreto, ma una **bozza** la apre solo chi ci lavora:
per tutti gli altri è un 404, pagina e calendario compresi (dal 15/12/2026).

## Google e le anteprime dei link

Le pagine del torneo, del negozio e del circuito sono una pagina sola per tutti
(`event.html?id=…`, `store.html?s=…`, `series.html?c=…`): il contenuto lo scrive
il JavaScript. Chi non lo esegue — le anteprime di WhatsApp e Telegram, e Google
al primo passaggio — vedeva "Torneo — Mull2Five" per ogni torneo.

**Dal 01/12/2026 la testa di queste pagine la scrive il server**
(`services/page_head.py`, rotte in `routers/site.py`): titolo col nome vero,
una descrizione (data, ora, negozio, luogo, quota e posti; per un torneo
concluso "Risultati e classifica…"), `og:title`/`og:description`/`og:url`,
l'indirizzo canonico e, per il torneo, i **dati strutturati `Event`** di
schema.org: inizio con il fuso del negozio, luogo con indirizzo e coordinate
(o `VirtualLocation` se online), organizzatore col link al negozio, quota con
"posti esauriti" quando è pieno, `EventCancelled` se annullato. Sono quelli
che Google usa per mostrare i tornei nella ricerca degli eventi.

- Una bozza, un id che non esiste o un negozio chiuso ricevono la pagina con la
  testa generica: il server non dice niente di quello che non è pubblico.
- Il nome di un torneo può contenere di tutto: nel titolo è scappato, nel JSON
  ogni `<` diventa `<`, così un `</script>` non chiude niente.
- Senza `FRONTEND_DIST` (in sviluppo, con Vite) queste rotte danno 404 e le
  pagine le serve Vite, con la testa generica.

**Per controllare**: il sorgente della pagina (Ctrl+U, non l'ispeziona
elemento) deve avere il titolo del torneo e lo `<script
type="application/ld+json">`; il [Rich Results
Test](https://search.google.com/test/rich-results) di Google sull'indirizzo
del torneo deve trovare un "Evento" senza errori. Test in
`tests/test_page_head.py`.

**Search Console**: la proprietà di dominio `mull2five.it` si verifica col TXT
`google-site-verification=…` su register.it (una riga **nuova**, accanto a
quella dell'SPF, non al suo posto). Verificata, in *Sitemap* si invia
`https://mull2five.it/sitemap.xml`; la sitemap elenca solo i tornei visibili
dell'ultimo anno, i negozi aperti, i circuiti pubblici in corso e gli
eventi pubblici, quindi cresce con l'uso.
