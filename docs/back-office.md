# Il back-office

`organizer.html` — riservato a chi ha un account da organizzatore o admin. Un
giocatore che ci arriva trova una spiegazione, non una pagina vuota.

Cinque sezioni nel menu della testata, al posto di quello del sito: **Eventi**,
**Manifestazioni**, **Circuiti**, **Community**, **Negozio**, e poi **← Torna al sito**
(dal 2/1/2027: prima i menu erano due, con Eventi e Circuiti in tutti e due). Da telefono
(sotto i 760 px) c'è il menu a tendina **Sezione**, e al sito si torna dalla barra in basso.

## Eventi

L'elenco dei tuoi tornei, i prossimi sopra e i conclusi sotto. I conclusi
restano consultabili e non si eliminano: sono lo storico del negozio. Gli
**annullati** stanno in fondo, sotto **"Annullati (N)"**, che parte chiuso (dal
15/12/2026; prima erano in mezzo ai conclusi): si aprono da lì, per esempio per
decidere un rimborso.

**Elimina** cancella un torneo con tutti i suoi dati, tranne quando ci sono
passati dei soldi: con un pagamento incassato, rimborsato o da rimborsare il
torneo diventa **Annullato**, esce dal calendario pubblico, e iscrizioni e
pagamenti restano, perché le ricevute si tengono per il tempo che chiede la
legge fiscale. Un torneo gratuito sparisce sempre, anche con iscritti segnati "pagati" al
banco: zero euro non sono soldi. Il messaggio dopo "Elimina" dice quale delle due è successa. Chi
era iscritto riceve l'avviso in tutti e due i casi (dal 15/12/2026).

**Cambiare data, ora o luogo** di un torneo in calendario avvisa chi è iscritto o
in lista d'attesa, nella campanella e per email, anche con le email del torneo
spente (dal 15/12/2026). Le altre modifiche non avvisano nessuno.

Annullare un torneo restituisce le quote, con la regola di quando annulla il
giocatore ma senza la soglia delle 24 ore. Ogni quota incassata, anche di chi
si era ritirato, diventa **rimborso richiesto**; se il torneo non è iniziato,
quelle pagate online sul conto della piattaforma tornano subito indietro da
Stripe o PayPal.
Restano da decidere, con **Rimborsa** o **Rifiuta** tra i giocatori, quelle
pagate al banco, sul PayPal del negozio, quelle che il fornitore rifiuta, e
tutte se il torneo era già iniziato. Il messaggio dice quanti rimborsi sono
partiti e quanti restano. Iscritti, lista d'attesa e chi ha una quota di mezzo
ricevono un'email, anche con le email del torneo spente.

Su ogni scheda: un contatore di avvisi (solo quelli veri, non le note), **un
pulsante solo**, quello che serve adesso, e il menu **⋯** con il resto (dal
18/12/2026, ramo `frontend-fase-1`; prima c'erano otto pulsanti per riga). Il
pulsante dipende dallo stato: **▶ Avvia** se il torneo si può avviare, **Apri la
Regia** se è in corso (**Apri il torneo** per uno "solo iscrizioni"), **Vedi
risultati** se è concluso, **Modifica** altrimenti; un annullato non ne ha. Nel
⋯: Avvia a mano, Modifica, Duplica, Ripeti, ★ Modello e, separati, Chiudi ed
Elimina. Si apre un menu alla volta, e si chiude cliccando fuori o con Esc
(`mainAction`, `moreMenu` e `closeRowMenusOutside` in `js/organizer.js`). **Avvia** e **Avvia a mano** ci sono anche dentro il torneo, in alto, da
qualunque scheda: dopo l'avvio si apre la Regia. Se qualcuno resterebbe fuori
(non ha pagato, senza check-in, senza una lista valida) l'avvio dice chi e perché,
e chiede conferma; anche **Chiudi** la chiede. In un torneo gratuito nessuno va
segnato pagato: accanto al nome c'è scritto "Gratis". Un torneo annullato non si può
più avviare, e una riga in alto lo dice.

**Nuovo evento** chiede il minimo: nome, gioco, formato (da una tendina, con
"Altro" per i formati di casa), data e ora, luogo e città, posti, quota. Se il
negozio ha delle sedi, ne scegli una e luogo e città li eredita da lì. Le
opzioni avanzate tengono pagamenti, visibilità, ID EventLink e patte
intenzionali. Le liste diventano pubbliche a fine torneo, se non si toglie la
spunta (dal 02/12/2026). **"Solo iscrizioni"** non si sceglie più, dallo stesso
giorno: un torneo nato così resta com'è. **Match in svizzera** e
**formula** non si scelgono più: tolti dalla creazione il 24/11/2026 e dalle
Impostazioni il 25/11. Il torneo nasce con il formato dei match del gioco (o
quello del modello) e individuale; cambiando gioco dalle Impostazioni, il
formato dei match torna quello del nuovo gioco (lo decide il backend).

Con **Commander** compare **Tavoli da quattro giocatori**, già scelto (31/12/2026), dove
`COMMANDER_TABLES_ENABLED` è acceso; per Duel Commander no. Giocatori per tavolo e punti (5 a
vittoria, 1 a patta, 0 a sconfitta) si cambiano dalle Impostazioni, fino all'avvio. A quattro il
taglio è Top 4 o Top 16, e l'eliminazione diretta e il girone non ci sono.

**Girone: tutti contro tutti, da 3 a 8 giocatori** (01/01/2027) sta fra le opzioni avanzate di un evento nuovo, e fra
le strutture nelle Impostazioni, fino all'avvio. Scegliendolo i posti scendono a otto. Come si gioca è in
`docs/regia.md`, "Il girone".

Il backend sa ancora fare tutt'e due le cose, e un torneo che le aveva prima
le tiene: uno a squadre resta a squadre. Per
riaccenderle basta rimettere i campi nel modulo e nelle Impostazioni
(`openNewEventDialog` in `organizer-new-event.js`, `renderImpostazioni` in
`organizer-settings.js`).

**★ Modello** mette da parte le impostazioni di un torneo col nome che gli dai;
poi "Parti da un modello", in cima a "Nuovo evento", le rimette nel modulo.
Serve dove "Duplica" non arriva: a settembre, quando il torneo di giugno da
copiare non si trova più nell'elenco. La data non la porta: è l'unica cosa che
un modello non può sapere. I modelli sono del negozio, non del singolo.
Dal 01/01/2027 porta anche quello che il modulo non mostra (struttura, turni, check-in, iscrizioni tardive, minuti
per turno, rimborsi, descrizione): prima andava perso, e da un RCQ con top cut nasceva una svizzera. Quello che si
cambia nel modulo vince; cambiando i giocatori per tavolo, punti e struttura ripartono da capo. Una Top 4 o Top 8
salvata torna **automatica**, perché il torneo nuovo può avere un altro numero di giocatori.

**Top cut automatica** (01/01/2027), quella di partenza: **Top 4 fino a 16 giocatori, Top 8 da 17**. Conta chi ha
giocato almeno un turno, ritirati compresi. Dalle Impostazioni se ne può scegliere un'altra, fino all'avvio.

**Duplica** copia la struttura del torneo: impostazioni e domande
all'iscrizione. I giocatori, le loro risposte, le liste e i turni restano
nell'originale. Vale anche per "Ripeti".

**Ripeti** crea una serie: ogni settimana, ogni due o ogni mese. Le modifiche
fatte dopo possono andare a tutta la serie o solo alla tappa aperta.

**Importa calendario** carica un foglio di calcolo, un torneo per riga.
L'anteprima parte da sola: ti dice riga per riga cosa succederebbe prima di
importare, e ricaricare lo stesso file non crea doppioni.

### Dentro un evento

Cinque schede: **Regia**, **Giocatori**, **Annunci**, **Staff**,
**Impostazioni**, **Risultati**. Un evento di sola iscrizione non ha Regia né
Risultati, perché non ha turni.

Sopra le schede, accanto a "Pagina pubblica", c'è **▦ QR iscrizione** (finché
l'evento non è concluso). Apre `qr.html?t=<codice>`: un foglio con nome, formato,
data, negozio e luogo, e un QR grande. Chi lo inquadra arriva sulla pagina del
torneo con la finestra d'iscrizione già aperta (`event.html?id=<codice>&iscriviti=1`);
se non ha fatto l'accesso passa dal login e torna lì. Il foglio si stampa (A4,
solo il foglio, senza menu) o si scarica in PNG o SVG per i social, e c'è
"Copia link". Il QR lo disegna il server
(`/api/tournaments/{id}/registration-qr.svg` o `.png`, pubblico come la pagina
a cui porta) con l'indirizzo del sito (`SITE_URL`): un foglio stampato dallo
staging punta allo staging.

- **Impostazioni** — tutto quello scelto alla creazione, modificabile. Accanto a
  "Check-in obbligatorio" c'è **I giocatori fanno il check-in da soli**: accende il
  pulsante in "Le mie iscrizioni" e nell'app.
- **Giocatori** — una riga per persona: pagamento, check-in, lista, penalità,
  tag. Da qui si iscrive al banco, si importa da file, si tolgono i non
  paganti, si fanno i pod di draft e le squadre. Chi ha annullato in tempo
  un'iscrizione pagata e non ha avuto il rimborso da solo (pagato al banco, sul
  PayPal del negozio, o rifiutato dal fornitore) compare con **Rimborso
  richiesto** e due pulsanti: **Rimborsa** fa partire il rimborso online dove
  si può, e al banco registra che i soldi glieli hai ridati tu; **Rifiuta**
  lascia il pagamento incassato. Se Stripe o PayPal dicono di no (per esempio non
  ci sono abbastanza soldi sul conto), il messaggio dice il motivo, il pagamento
  resta com'era e si può riprovare; se i soldi erano già tornati, diventa rimborsato.
  **Segna pagato** su chi aveva cominciato a pagare online chiude la sua pagina
  Stripe e registra un incasso al banco; se la pagina non si chiude, forse ha appena
  pagato: si riprova dopo un minuto.
  Chi è già stato rimborsato e vuole tornare non si iscrive da solo: qui si
  preme **Reintegra** e poi **Segna pagato** (dal 16/12/2026 vale come un
  incasso nuovo al banco; il rimborso di prima resta scritto nel registro).
  Per togliere qualcuno ci sono due modi. **Ritira** (sulla riga, o su più persone con
  la spunta) lo lascia in elenco e non lo abbina più. **Rimuovi dal torneo**, nel menu
  «⋯», cancella iscrizione e lista: serve a chi è finito dentro per sbaglio, il posto va
  a chi aspetta e la persona può iscriversi di nuovo. Non si può rimuovere chi ha pagato,
  o ha già un abbinamento, una penalità o un controllo lista: quella riga serve ai conti
  e alla classifica. Chi viene tolto riceve l'avviso «Non sei più iscritto».
  Le liste si chiudono 30 minuti prima dell'inizio, anche se il torneo non è
  ancora partito: per riaprirle si sposta in avanti la scadenza in **Controlli
  liste**, e un avviso lo ricorda. All'avvio si chiudono comunque. Un torneo
  inserito dopo la sua data (giocato altrove e riportato qui) non ha questa
  scadenza: le sue liste restano aperte fino all'avvio.
  Una lista caricata da qui con i nomi in italiano, o con un errore di
  battitura, si salva con i nomi inglesi, come quella mandata dal giocatore: il
  messaggio dice quali sono cambiati. Per sistemarne una vecchia basta aprirla con
  **Modifica** e salvarla di nuovo. I dettagli sono in `pubblico.md`, "Le mie
  liste".
- **Annunci** — un messaggio a chi è iscritto (chi si è ritirato non lo riceve più), in pagina e via email o push se
  accese. Si può restringere ai portatori di certi tag: vedi sotto.
  **Le email partono solo per chi ha confermato la sua** (dal 22/12/2026): vale per gli
  annunci e per tutte le altre del torneo. Chi si registra riceve un link, e chi entra con
  Google è già a posto. Chi è stato iscritto al banco riceve l'invito ad aprire l'account;
  chi arriva da un file nemmeno quello, e lo apre con "Password dimenticata": scegliere la
  password conferma anche l'email. Gli inviti al banco partono solo se anche chi organizza
  ha confermato la sua: senza, si iscrive senza email. Il modulo dice a quanti arriva. Per
  email si mandano al massimo **10 annunci in 24 ore**, contando tutti i propri
  tornei: poi si scrive in pagina e nella campanella. Al banco, 60 inviti all'ora.
- **Staff** — chi ti aiuta su *questo* torneo: capojudge (uno solo) e judge. In
  fondo c'è il link alla Regia da mandare ai judge, che nel back-office non entrano.
- **Impostazioni** — tutto il resto: struttura, turni previsti, timer, scadenza
  liste, visibilità di abbinamenti e classifica, domande all'iscrizione, quota
  e i **codici sconto**.
- **Risultati** — classifica, premi consegnati, mazzi giocati (subito sotto la classifica),
  report ufficiale ed esportazioni.

**Le domande all'iscrizione** si salvano tutte insieme (`js/organizer-fields.js`).
Togliere una domanda cancella le risposte già date, e la pagina lo chiede prima. Se
le domande non si caricano compare l'errore con "Riprova", non un elenco vuoto da
salvare per sbaglio. Anche il server rifiuta di cancellare una domanda con delle
risposte se la pagina non dice che è stata tolta apposta: succede quando un collega
ne ha aggiunta una nel frattempo (17/12/2026).

**I codici sconto** stanno in fondo a Impostazioni, sotto le domande
all'iscrizione. Un codice è di quel torneo: una percentuale *oppure* un importo
(mai tutt'e due), con una scadenza (da oggi in poi) e un numero di usi facoltativi. Chi si
iscrive lo scrive nel modulo, e da lì in poi il codice resta attaccato alla sua
iscrizione: quello che vede scritto è quello che paga, al banco o online.

«Ritira» toglie il codice dalla circolazione. Se non l'aveva ancora usato
nessuno sparisce; se qualcuno l'ha usato **resta, chiuso**, perché cancellarlo
cambierebbe il prezzo a chi si era già iscritto con quello sconto. Chiuso vuol
dire che non ne entrano altri. Li crea e li ritira solo chi gestisce il torneo,
non i judge.

**I biglietti** stanno nelle Impostazioni, sopra i codici sconto, solo se il torneo ha
una quota. La quota resta il biglietto di base («Solo il torneo»); qui se ne aggiungono
altri, per esempio «Torneo e cena, 30 €, 20 posti». Il prezzo è quello intero, quota
compresa, e non può stare sotto la quota. Un biglietto comprende il torneo e quello che si
consuma quel giorno: gli oggetti si vendono al banco, perché venduti online avrebbero il
recesso di 14 giorni. È una regola scritta nel riquadro: il sito non la controlla.

- Chi si iscrive ne sceglie uno; al banco lo sceglie il negozio nel modulo di un giocatore.
  Un gruppo preso dai tag e l'importazione da file entrano con la quota.
- Il prezzo non si modifica. Un biglietto già preso non si cancella: si chiude, e chi ce
  l'ha lo tiene. Chi si ritira lo lascia libero; chi aspetta in lista lo tiene.
- In Giocatori il nome del biglietto sta accanto al giocatore. Finché non ha pagato si
  cambia dal menu ⋯, «Cambia biglietto…»; dopo, si rimborsa e lo si iscrive di nuovo.
- Il codice sconto vale solo sulla quota: 20% su 15 € toglie 3 € anche al biglietto da 30 €.
- Pagando con carta, la percentuale di Mull2Five è sull'intero biglietto, cena compresa.
- Le copie del torneo portano i biglietti ancora in vendita; un ★ Modello no.

**Il file per EventLink** (Giocatori, «File per EventLink», solo per Magic) porta gli
iscritti nell'evento ufficiale senza ricopiarli:

- La finestra dice chi ha scritto l'email del suo account Wizards e chi no; lì si può
  aggiungere o correggere. Chi non ce l'ha entra col nome, come ospite.
- Ci sono tutti quelli con un posto, non chi aspetta in lista o si è ritirato.
- Su EventLink si carica mentre si crea l'evento (*Invite List Import*): conviene
  scaricarlo a iscrizioni chiuse. Turni e risultati si copiano a mano.

**A torneo chiuso i Giocatori si guardano e basta**: niente check-in, ritiri, tavoli
fissi, importazione né iscrizioni al banco, e i pulsanti non ci sono. Si può ancora
aggiungere una lista che manca, per l'archivio. Per il resto si riapre il torneo dalla
Regia.

**Se un elenco non si carica, la pagina lo dice** ("Non si è caricato: …") con il
pulsante **Riprova**: una lista vuota vuol dire che è vuota davvero.

## Manifestazioni

Un contenitore di tornei che si svolgono insieme (un weekend, una convention).
Ha una pagina pubblica con il programma, giorno per giorno e in ordine d'ora, e uno staff
che vale su tutte le tappe. Se la pagina è pubblica e c'è almeno una tappa, compare in
**Eventi** fra le prossime manifestazioni, e ogni tappa ci porta. Togliendo la spunta a
"Pagina pubblica" sparisce da lì, e le tappe non ne dicono più il nome.

## Circuiti

Le leghe del negozio: i tornei scelti sommano i punti in **una classifica
sola**, con una pagina pubblica (`series.html?c=<slug>`) se la si vuole.
Una manifestazione raggruppa tornei che si giocano *insieme*; un circuito somma
tornei giocati in giorni diversi, anche per mesi.

**+ Nuovo circuito** chiede nome e regole dei punti, poi si entra a scegliere i
tornei. Dentro un circuito:

- **Tornei del circuito** — quelli che contano, con "Togli": il torneo resta,
  escono solo i suoi punti.
- **Aggiungi tornei** — l'elenco dei tuoi tornei, filtrabile in *Già giocati* e
  *In programma*. Si spuntano e si aggiungono insieme ("Seleziona tutti" per
  prenderli in blocco): i già giocati portano subito i risultati in classifica,
  quelli in calendario contano appena si gioca un turno. Si può fare tutto
  all'inizio o un torneo alla volta, man mano. **Un torneo sta in un circuito
  solo**: se era in un altro, l'elenco lo dice e chiede conferma prima di
  spostarlo. Anche "Duplica" e "Ripeti" lasciano la copia nel circuito
  dell'originale, se è ancora aperto.
- **Classifica** — i primi 20, la stessa della pagina pubblica.
- **Regole e anagrafica** — nome, periodo, descrizione, pagina pubblica, e i
  punti: a vittoria (un bye vale una vittoria), a pareggio, **a tappa giocata**,
  il **bonus torneo vinto** e il **bonus imbattuto**, più la **soglia di
  qualificazione** che sulla classifica segna "qualificato".
  Cambiare le regole ricalcola tutto, anche le tappe già giocate.

Ogni tappa dà a ogni giocatore un punteggio: vittorie e pareggi, i punti
presenza, e i due bonus se li ha presi. Il totale è la somma delle tappe.

- **Bonus torneo vinto**: il vincitore di un torneo concluso è chi vince la
  finale se c'è un taglio (top 8, eliminazione diretta), altrimenti il primo in
  classifica con gli spareggi del gioco.
- **Bonus imbattuto**: a chi ha vinto *tutti* i match di un torneo concluso, i
  bye compresi. Basta un pareggio per non prenderlo.
- **Scarti, spenti**: il calcolo esiste (con più di *M* tornei giocati, a ognuno
  si tolgono i suoi *N* punteggi di tappa più bassi, una tappa saltata vale 0),
  ma dal 24/11/2026 il modulo non li offre: per ora non servono. Un circuito
  creato o salvato dal back-office somma tutte le tappe, anche se prima aveva
  degli scarti. Per riaccenderli vanno rimessi i due campi in
  `organizer-circuits.js`; la colonna "Scarti" in classifica compare solo se
  qualcuno ha perso dei punti.

**Un circuito nuovo parte con le regole della lega del negozio**: 3 a
vittoria, 1 a pareggio, 1 a tappa giocata, 1 di bonus imbattuto, nessun bonus
vincitore. Si cambiano nel modulo prima di crearlo. I circuiti nati prima del
24/11/2026 hanno il bonus imbattuto a zero: la loro classifica non è cambiata.

Una tappa conta come giocata se si è giocato almeno un turno: chi è solo
iscritto a un torneo futuro non compare ancora.

**Chiudi circuito** lo segna come concluso e non accetta più tornei (la
classifica resta); "Riapri" lo rimette in corso. **Elimina circuito** lo toglie
del tutto: i tornei restano, liberi. Il circuito lo gestisce chi l'ha creato e
chi fa parte del suo negozio.

## Community

Due cose che riguardano le **persone**, non i singoli tornei.

### I tag

Un tag è un'etichetta che **il tuo negozio** mette ai propri clienti: "Nuovo",
"Habitué", "Gioca solo Commander". Vive dentro il tuo negozio — la stessa
persona può essere "Habitué" da te e sconosciuta altrove.

**Servono un negozio.** I tag li vede e li usa solo chi fa parte dello staff del
negozio a cui appartengono. Chi un negozio non ce l'ha ancora non ha tag: la
scheda Community glielo dice e indica dove aprirlo, e gli annunci vanno a tutti
gli iscritti. I tag creati prima, quando bastava essere organizzatori, seguono
chi li ha creati dentro il negozio che apre.

Si crea in Community (nome, colore, descrizione) e si assegna in blocco:
scegli un torneo, scegli il tag, spunti i giocatori e assegni. Un tag vale solo
per chi si è iscritto almeno una volta a un torneo del negozio, e l'elenco di chi
lo porta dà il nome, non l'email.

**A cosa servono davvero**, cioè la parte che mancava:

1. **Filtrare gli iscritti.** Nella scheda Giocatori i tag compaiono accanto ai
   nomi, e puoi cercare per tag: "chi sono i nuovi stasera?" prima di iniziare.
2. **Mandare annunci mirati.** Nel modulo degli annunci puoi scegliere uno o
   più tag: il messaggio va solo a chi ne porta **almeno uno**. È un'unione,
   non un'intersezione — "Nuovi" più "Commander" vuol dire *entrambi i gruppi*,
   non chi sta in tutti e due. Senza tag l'annuncio va a tutti gli iscritti,
   che è il caso normale.

3. **Iscrivere un gruppo al banco.** In "Iscrivi al banco" c'è **Un gruppo, dai
   tag**: scegli uno o più tag, vedi chi ne porta almeno uno, spunti chi è
   presente (o tutti) e li iscrivi insieme. Chi è già iscritto, ha annullato, è
   sospeso o arbitra il torneo si vede ma non si spunta. Oltre i posti si va in
   lista d'attesa. Con "Segna tutti come pagati al banco" la quota risulta
   incassata per tutto il gruppo: di partenza è spento.

Prima di inviare un annuncio il modulo ti dice **quanti destinatari** sono.

Un dettaglio che conta: la platea si fissa **al momento dell'invio**. Se dopo
togli un tag a qualcuno, o cancelli il tag, chi ha già ricevuto l'annuncio
continua a vederlo — e chi non l'ha ricevuto non se lo ritrova.

### Le sospensioni

Una sospensione vale per gli eventi **del tuo negozio**, con motivo e scadenza.
Blocca le iscrizioni nuove e segnala chi era già iscritto. Senza data vale
finché non la revochi. Si sospende una persona dalla lista iscritti di un proprio
torneo, o scrivendo l'email del suo account.

## Negozio

**Ogni organizzatore ha un negozio** (dal 25/11/2026). Chi non ne fa parte lo
apre da qui con nome e città, oppure gli nasce da solo al primo torneo, evento o
circuito, col nome del suo account (`working_store` in `services/stores.py`): si
rinomina dal profilo. Per un organizzatore senza negozio e senza tornei il
back-office si apre qui, sul nome; "Lo scelgo dopo" porta agli Eventi (dal
14/12/2026). Cambiando nome l'indirizzo della pagina pubblica resta quello di
prima, così i link già dati funzionano ancora. Prima del 25/11 quei tornei finivano nel negozio interno, e le
pagine dicevano "Organizzato da Fumetteria X · Mull2Five". Chi li aveva creati
così riceve il suo negozio all'avvio (`seed_own_stores` in `db.py`), con
tornei, eventi, circuiti, modelli e tag. Il negozio interno ("Mull2Five", il
default) non compare più fra i Negozi e non è di nessuno: nemmeno all'admin il
back-office lo presenta come suo.

**Quando chi lo gestisce elimina l'account** (`leave_stores`): se nello staff
resta qualcuno, il negozio va avanti e, se se n'è andato il titolare, lo
diventa chi ne fa parte da più tempo. Se non resta nessuno il negozio **chiude**
(`close_store`, colonna `closed_at`, schema `0017`): nome e slug diventano
"Negozio chiuso", profilo, sedi ed email PayPal si cancellano, e sparisce da
elenco, pagina e sitemap; i tornei giocati restano, col luogo scritto. I tornei
**in calendario** (bozza o pubblicati, non quelli in corso) si annullano subito,
come con "Elimina" quando sono passati dei soldi: quote restituite dal
fornitore, oppure "Rimborso richiesto" da decidere all'admin (al banco, o se il
fornitore rifiuta), e un avviso a ogni iscritto. Se l'annullamento non riesce, o
il negozio è stato chiuso dalla migrazione, ci pensa il giro dei dieci minuti
(`cancel_closed_store_tournaments`, in `main.py`). L'avviso di "Elimina
account" lo dice prima. Test in `tests/test_store_closure.py` e
`tests/test_closed_store_tournaments.py`.

**I tornei mai avviati si cancellano da soli** (regola cambiata il 29/12/2026): un
torneo **pubblicato** che nessuno ha avviato, tre giorni dopo la data, lo toglie il
giro dei dieci minuti (`services/never_started.py`). Uno del 23 sparisce il 26.
- **Se non ci sono passati dei soldi si cancella**, con iscritti e liste. Non si
  recupera.
- **Se qualcuno ha pagato resta fra gli annullati**, perché le ricevute si tengono.
  Le quote restano dove sono: i rimborsi li decide chi gestisce il torneo.

In tutti e due i casi ai giocatori non arriva niente, e chi gestisce lo legge nella
campanella. Il giorno prima lo sa anche per email: se si è giocato altrove, su
EventLink per esempio, lo **chiude** e resta fra i conclusi; se non si è giocato lo
**elimina**, e allora gli iscritti ricevono l'avviso e le quote tornano indietro; se si
gioca un altro giorno cambia la data. **Senza quell'avviso, arrivato almeno un giorno
prima, non si cancella niente**: chi sbaglia l'anno di una data ha un giorno per accorgersene.
Le bozze, i tornei avviati e quelli chiusi a mano non si toccano. I tre giorni contano
anche dalla creazione: un torneo già giocato si può inserire con la sua data vera, e ci
sono tre giorni per iscrivere i giocatori e avviarlo. Un evento **solo iscrizioni** va
fra i conclusi, senza avvisi: turni non ne ha, ed è così che finisce.
Test in `tests/test_never_started.py`.

Il profilo pubblico che i giocatori vedono, e tutto quello che sta intorno:

- **Profilo** — nome, città, indirizzo, descrizione, sito, logo, coordinate.
  Il sito si può scrivere senza `https://`, che si aggiunge da solo; il logo
  vuole un indirizzo `https://`, l'unico che il browser mostra. Senza
  coordinate il negozio non compare nella ricerca per distanza; il
  pulsante "Trova coordinate dall'indirizzo" le cerca per te.
- **Sedi** — i posti dove si gioca. Un torneo sceglie una sede ed eredita
  indirizzo, città e coordinate.
- **Incassi online** — il titolare collega Stripe, e le quote pagate con carta
  arrivano sul conto del negozio, che paga le commissioni di Stripe e gestisce da
  dashboard.stripe.com incassi, bonifici e contestazioni. La piattaforma trattiene la
  sua quota (`PLATFORM_FEE_PERCENT`, di suo 5), e la restituisce se si rimborsa; al
  banco niente. Finché Stripe non è collegato e attivo il torneo si paga al banco: la
  casella "Online Stripe" non c'è, e al suo posto c'è scritto di collegarlo. Un torneo
  che l'aveva accesa lo dice negli Avvisi. PayPal è spento
  (`PAYPAL_PAYMENTS_ENABLED`), perché da lì la quota non si può trattenere. Sui siti
  dove si paga solo al banco (`ONLINE_PAYMENTS_ENABLED=false`, oggi la produzione) le
  caselle "Online Stripe" e "Online PayPal" non ci sono.
- **Staff del negozio** — gestisce *tutti* i tornei del negozio. Crearli spetta
  al **titolare** (dal 03/12/2026): a chi è solo nello staff non compaiono "Nuovo
  evento", "Importa calendario", "Duplica", "Ripeti" e "★ Modello", e il server
  rifiuta (`can_create_tournaments` in `services/stores.py`). Chi è solo nello
  staff non apre nemmeno un negozio suo, e quando ne esce, se non lavora per altri
  negozi, torna giocatore: deve rientrare, e per organizzare lo riabilita un admin.
  Test in `tests/test_store_staff.py`.
- **Quanti seguono il negozio** — il numero, sotto «Profilo pubblico». Chi sono non si vede: vedi
  `docs/pubblico.md`, «Seguire un negozio».
- **Da dove arrivano i giocatori** — un link diverso per ogni canale (`&da=instagram`), della pagina del negozio o di
  un torneo, e quante visite e iscrizioni ha portato negli ultimi trenta giorni. Per il volantino c'è il foglio QR
  col canale già dentro. I canali sono un elenco fisso. Non conta chi ha «Do Not Track», chi apre il link
  nell'app Android e chi passa da una pagina all'altra del sito; chi paga online conta quando prende il posto.
- **Avvisi su Discord** (dal 01/01/2027, solo il titolare) — si incolla l'indirizzo webhook del canale e arriva
  subito un messaggio di prova: se Discord non lo prende, il canale non si salva. Da lì ci arrivano i **turni**,
  appena escono o cambiano, e i **tornei nuovi**, insieme all'avviso a chi segue il negozio (venti minuti di
  quiete, un messaggio solo). Mai i nomi di chi gioca. L'indirizzo non si rivede più: per cambiarlo si scollega.
  «Da ricollegare» vuol dire che su Discord il canale o il webhook è stato tolto, e non lo chiamiamo più. Se
  Discord è spento il turno esce lo stesso, e quel messaggio va perso. I messaggi sono nella lingua del titolare.
- **I tornei sul tuo sito e nel calendario** — due cose da copiare, per tutto lo staff. Il
  **calendario** è un indirizzo `.ics` coi soli tornei pubblici di quel negozio (più quelli degli
  ultimi 90 giorni): chi lo collega vede i nuovi da soli, coi tempi di Google o del telefono. Il
  **riquadro** è un codice `<iframe>` coi prossimi dieci tornei, nella lingua del browser di chi
  legge; i link si aprono in una scheda nuova. Le risposte restano cinque minuti nel browser. Chiuso
  il negozio, rispondono 404. Il codice è in `routers/store_calendar.py`.
- **Chiavi API** — sola lettura, per chi vuole costruirci sopra qualcosa. La
  chiave si vede una volta sola.
- Se sei admin, qui compaiono anche **le visite al sito**, l'**import dal
  Wizards Locator**, gli **account organizzatore** e la creazione dei **profili dei
  minori**. In "Account organizzatore" si abilita con l'email chi ha già un account,
  e sotto c'è l'elenco di chi può organizzare: "Rendi giocatore" gli toglie il
  permesso e chiude le sue sessioni. Chi l'ha chiesto dal profilo si abilita
  anche da Segnalazioni → Ricevute. Non si può finché ha tornei aperti che nessun
  altro gestisce, né finché è l'unico titolare di un negozio con altro staff: prima
  si nomina un altro titolare. I tornei e il negozio restano: se lo si riabilita li ritrova.
  "Eliminare un account" serve a chi non riesce più ad accedere e lo chiede per email: si
  controlla che scriva dall'indirizzo dell'account, si elimina, e gli si risponde. Fa quello
  che farebbe da sé. Un altro admin non si può eliminare.
