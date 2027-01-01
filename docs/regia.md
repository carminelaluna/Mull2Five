# La regia

La schermata che si tiene aperta in sala mentre si gioca. Sta dentro l'evento
(scheda **Regia**) e anche a tutto schermo su `control.html`, per un secondo
monitor o per i judge, che nel back-office non entrano: il link sta nella scheda
**Staff** (il pulsante "Regia a parte" è stato tolto il 14/12/2026). Dal 03/12/2026 sta anche
**nell'app Android**: scheda Iscrizioni, "Tornei da gestire" (`docs/android.md`).
Dall'app si fa tutto quello che c'è qui tranne gli abbinamenti a mano.

## Cosa c'è

- **Il timer del turno** — avvia, ferma, +5′, +10′. Quello che vedono i
  giocatori sugli schermi in sala è lo stesso. Un turno nuovo nasce col timer
  fermo, e ferma quello del turno di prima; i pulsanti valgono per l'ultimo
  turno, e aprendo la scheda di uno vecchio sono spenti (dal 15/12/2026).
  Negli ultimi cinque minuti il tempo è arancione; **nell'ultimo minuto batte**
  una volta al secondo, in Regia, sullo schermo del timer e sugli schermi in sala
  (dal 18/12/2026, ramo `frontend-fase-1`; spento per chi chiede al sistema meno
  movimento).
- **Gli schermi** — i link alle pagine da proiettare: abbinamenti e classifica
  (`display.html`) e il solo timer (`timer.html`). Non chiedono accesso. Nel
  link c'è il codice del torneo (`display.html?t=k7m2qx9dfa`), non il numero.
  Turno, timer e partite che mancano si vedono sempre; i nomi ai tavoli solo con
  "Abbinamenti pubblici" (fino al 15/12/2026 senza quella spunta spariva anche il
  timer).
  Le righe si vedono tutte: `display.html` rimpicciolisce le scritte, poi passa a due o tre
  colonne, e coi tornei grandi va a pagine ("Classifica 1/2"), una ogni 15 secondi.
- **Il tabellone** (dal 23/12/2026) — in alto il turno ("Turno 2 di 4"), quanti tavoli
  sono segnati e i pulsanti per andare avanti. "Genera il turno successivo" è spento
  finché manca un risultato, e si accende quando ci sono tutti. Finiti i turni previsti,
  o la finale, il pulsante in evidenza diventa "Chiudi torneo".
- **Le partite che mancano** (dal 15/12/2026) — sotto il nome del turno, "Partite
  ancora in gioco: 3 su 8", e alla fine "Tutte le partite sono finite". Un bye non
  conta, e un risultato proposto ma non confermato è ancora una partita aperta. Lo
  stesso conto sta sugli schermi in sala, nelle Iscrizioni di chi gioca e nell'app.
- **I tavoli** — una scheda per tavolo, ordinate per numero. Dal secondo turno di
  svizzera accanto a ogni nome ci sono i punti. Chi ha il bye è scritto in fondo.
- **La classifica** — sotto i tavoli, richiudibile. È la prima cosa che
  chiedono al banco.
- **Genera il turno successivo**, **Turno successivo a mano** e **Chiudi torneo**.
  Quando tocca al tabellone il primo dice cosa genera ("Genera semifinali",
  "Genera finale"); con la finale in corso resta solo **Chiudi torneo**. L'app
  fa lo stesso dalla 2.1.0.
- **Avvia torneo** dice chi resterebbe fuori e perché, e chiede conferma. La chiede sempre
  prima del giorno in calendario: gli iscritti ricevono subito l'avviso. Pagamento,
  check-in e lista contano per entrare: chi ha già avuto un tavolo resta negli
  abbinamenti anche se poi la sua lista non è più valida o se chiede un rimborso
  (dal 22/12/2026). Dai tavoli si esce solo con il ritiro.
- **↩ Riapri torneo** — solo per l'organizzatore, su un torneo chiuso: torna in corso
  con i turni e i risultati di prima, e le liste dei mazzi tornano private finché
  non lo si richiude (dal 15/12/2026; nell'app dalla 2.1.0). A torneo chiuso un risultato
  lo corregge solo l'organizzatore, e la correzione finisce nel registro. Check-in,
  ritiri, tavoli fissi e liste già consegnate non si cambiano più: prima si riapre.
- **Se all'apertura manca la rete** `control.html` lo dice, con "Riprova". Il timer a schermo
  scrive "Connessione persa" e riprova da solo.
- **Se la rete cade** la Regia tiene gli ultimi dati, dice di che ora sono e riprova
  da sola ogni quattro secondi.

## Su ogni tavolo

- Il **punteggio**, con un tocco sulla riga di chi vince: "2 – 0" accanto a Bruno
  vuol dire che ha vinto Bruno. Sotto ci sono la patta e "Altro…", con i punteggi
  rari (1 – 0, 0 – 0). Compaiono solo i risultati possibili per quel formato (al
  meglio di 1, 2, 3, playoff). Un risultato già inserito si blocca e l'organizzatore
  lo cambia con "Modifica" ("Annulla" lascia tutto com'è): la correzione finisce nel
  registro, con chi l'ha fatta. Se il turno dopo è già abbinato, vedi "Rifare un turno".
- Il **cronometro del tavolo**. Il tempo supplementare, +2′ / +5′, sta sotto ⚑.
- **Prendo io** — un judge si assegna il tavolo, così due judge non ci vanno
  insieme.
- **serve judge**, col tavolo in rosso — lo segna chi arbitra, o un giocatore con «Chiama il
  judge» dal telefono (anche nell'app). Si chiude da ⚑, toccando «Stato: serve judge»: finché
  resta così, un'altra chiamata dallo stesso tavolo non manda un secondo avviso. Chi ha chiamato
  e quando sta nel registro del torneo (`judge_call`).
- **⚑** — apre gli strumenti del judge per quel tavolo: warning, game loss,
  deck check, non presentato, tempo supplementare e lo stato del tavolo. La vede solo chi arbitra;
  a un giocatore non compare.

### I tavoli da quattro (Commander)

La scheda ha una riga per posto, tre o quattro. Non c'è punteggio: si tocca **Vince** accanto a chi ha
vinto, o **Patta**. In finale una patta va subito al meglio classificato, e un avviso lo dice.

- Una **sconfitta a tavolino** toglie dalla partita solo quel giocatore: la riga resta, senza pulsante, e gli
  altri continuano. Se ne resta uno, ha vinto. Con una sconfitta data, il turno non si rifà e non si cambia a mano.
- **Togli la sconfitta**, sotto ⚑, la annulla: il giocatore torna in partita, e se aveva vinto l'unico rimasto il
  tavolo si riapre. Resta scritto nel registro (`match_loss_withdrawn`). Se era stato anche ritirato, lo rimette in
  gara **Reintegra** fra i Giocatori.
- Negli **abbinamenti a mano** ogni tavolo ha quattro posti. Uno vuoto va bene, un tavolo da due no: non si salva.
- Nel tabellone quattro tavoli sono le semifinali, e chi li vince si siede alla finale.

## Rifare un turno

**↻ Rifai il turno N** (nel tabellone "Rifai le semifinali", "Rifai la finale")
sta sopra i tavoli dell'ultimo turno. Si usa finché nessuno ha un risultato, poi
si spegne: resta lì perché le schede non si spostino. Lo vedono l'organizzatore e
il capojudge. Rifà gli abbinamenti con i risultati e gli
iscritti di adesso: serve dopo una correzione, dopo un ritiro, o per buttare un
turno scritto a mano. Chiede conferma, perché:

- il turno vecchio si cancella, con i judge assegnati, il tempo extra e i
  risultati solo segnati dai giocatori; il timer torna fermo;
- l'avviso arriva solo a chi cambia tavolo o avversario. Chi **esce dal
  tabellone** non riceve niente: va avvisato a voce.

Se non è cambiato niente gli abbinamenti restano gli stessi (il sorteggio è
riproducibile), e il messaggio lo dice. Se non ci sono più due giocatori da
abbinare, il turno di prima resta.

**Dall'app** è lo stesso, con gli stessi permessi e la stessa conferma (dalla
2.1.0): il pulsante sta sotto "Genera il
turno", e dopo una correzione dentro l'avviso.

**Dopo una correzione** (dal 15/12/2026): correggere un risultato non cambia il
turno già abbinato. Sopra i tavoli compare un avviso, su tutti i dispositivi e
anche se la correzione arriva dall'app:

- se il turno **non ha risultati**, l'avviso ha il pulsante per rifarlo. "Lascia
  così" lo nasconde su quel dispositivo;
- se **ha già dei risultati** non si rifà più. In svizzera si va avanti: la
  classifica è già corretta e il turno dopo ne tiene conto. Nel tabellone
  continua chi è già stato abbinato; se a essere sbagliata era la correzione, si
  rimette il risultato di prima. "Ho capito" nasconde l'avviso.

A torneo chiuso l'avviso non c'è più. Chi non può rifare il turno lo vede lo
stesso, senza il pulsante: gli dice che tocca all'organizzatore o al capojudge.

In svizzera l'avviso compare se la correzione cambia chi ha vinto. Nel tabellone
il sito ricalcola il turno subito dopo, e avvisa solo se gli incontri verrebbero
diversi: per la Top cut può bastare un 2-0 che diventa 2-1, perché si entra per
spareggi. Rimettendo il risultato di prima, lì l'avviso va via da solo.
Nel database è `rounds.outdated` (schema `0019`); si spegne anche rifacendo il
turno o salvando gli abbinamenti a mano. Nasce dal torneo del 14/12/2026: le semifinali
sono rimaste col giocatore sbagliato, e si sono dovute rifare via API.

## Abbinamenti a mano

Servono a copiare un torneo che si gioca altrove, per esempio su EventLink: gli
abbinamenti li scrive chi sta in Regia, i risultati e la classifica restano del
sito. Li può scrivere l'organizzatore o il capojudge.

- **▶ Avvia a mano**, accanto ad "Avvia" nel back-office e ad "Avvia torneo" in
  Regia: il torneo parte senza il primo turno, che si scrive dalla Regia. I
  giocatori ricevono "torneo iniziato", ma non vedono nessun abbinamento finché
  non lo si salva.
- **Turno successivo a mano** — apre il turno nuovo, già riempito come lo
  abbinerebbe il sito. Niente è salvato finché non si preme "Salva abbinamenti":
  solo allora il turno esiste e parte l'avviso. Con turni svizzeri in più del
  previsto chiede conferma, come "Genera".
- **Cambia gli abbinamenti** — riscrive il turno in corso. C'è solo
  sull'ultimo turno, e si spegne appena un tavolo ha un risultato, anche solo
  segnato da un giocatore. L'avviso arriva a chi cambia tavolo o avversario; un tavolo
  con gli stessi due giocatori tiene il suo judge e il tempo extra.

Nella finestra si sceglie chi sta a ogni posto: scegliere un giocatore già
seduto lo **scambia** con chi c'era. "— nessuno (bye)" lascia il posto vuoto: chi
resta solo a un tavolo ha il bye, 2-0. "Svuota i tavoli" fa ripartire da zero.
Anche i numeri dei tavoli si scambiano da soli. Chi non ha posto è elencato in
alto, e finché c'è qualcuno non si salva. "già giocato" segna una rivincita: è
solo un avviso.

Chi si è ritirato esce dal turno; chi manca (non pagato, senza check-in quando
serve) va sistemato fra i Giocatori prima di aprire la finestra. Nei tornei a
squadre gli abbinamenti li fa solo il sito.

## La vista judge

Un interruttore in alto: apre gli stessi strumenti della bandierina, ma su
tutti i tavoli ancora aperti. Un tavolo che finisce mentre la vista è aperta resta
al suo posto, e sparisce quando la si riapre. Su ogni tavolo:

- **⚠ warning** e **GL game loss** per ciascuno dei due giocatori;
- **🔍 deck check**, con il segno di spunta se quella lista è già stata
  controllata — senza, due judge rifanno lo stesso controllo;
- **🚫 non presentato**, che chiude il match a tavolino.

Una **sconfitta a tavolino** (match loss) e una **squalifica** chiudono il
tavolo 2-0 per l'avversario, da sole. Un **game loss** no: quella è una
partita, il match si gioca lo stesso.

La squalifica la danno solo **il capojudge e chi organizza** (dal 01/01/2027, lo controlla il
server): dal back-office, o al tavolo nell'app. Chi è squalificato **esce anche dal torneo**: dal turno dopo non viene più
abbinato e il suo posto in Top cut passa al successivo. I risultati già
confermati restano. Se la squalifica era un errore, **Reintegra** fra i
Giocatori lo rimette in gara. A tabellone iniziato, chi ha già vinto il suo
match resta scritto nel turno dopo: lì si usa **🚫 non presentato**.

## Come si abbina un turno

Il sorteggio parte da un numero segreto del torneo (`draw_seed`, dal 22/12/2026):
rifatto uguale dà gli stessi tavoli, ma da fuori non si può calcolare prima.

In svizzera, dal 03/12/2026 (`services/swiss.py`), le regole in ordine sono:

1. nessuno rigioca contro lo stesso avversario, se si può evitare;
2. si gioca contro chi ha gli stessi punti, o il più vicino possibile;
3. se i giocatori sono dispari, il bye va al più basso in classifica che non
   l'ha ancora avuto;
4. a pari punti decide il caso (prima decidevano gli spareggi).

Il sorteggio è sempre lo stesso finché non cambia niente: il turno proposto da
**Turno successivo a mano** è quello che farebbe **Genera il turno successivo**.
Chi ha il bye non occupa un tavolo: gli altri si siedono dal tavolo 1.

**I turni previsti** si contano su tutti quelli che hanno giocato almeno un
turno, ritirati compresi. Così un ritiro non accorcia il torneo e non anticipa
la Top cut. Il numero scritto nelle Impostazioni vale sempre di più.

## Il girone

Tutti contro tutti, una volta sola, da 3 a 8 giocatori (`services/round_robin.py`). Gli incontri si decidono al primo
turno, fra chi c'è, e non cambiano coi risultati: **Genera il turno successivo** porta al prossimo già deciso. I turni
sono uno meno dei giocatori; se sono dispari uno a testa riposa, e serve un turno in più.

- **Chi si ritira**: le sue partite già giocate restano, e chi doveva ancora incontrarlo ha il bye, che vale una
  vittoria 2-0. Se viene reintegrato, riprende dal turno dopo.
- **Chi arriva tardi** non entra, nemmeno dal banco. Un assente al primo turno si toglie con **Rifai il turno 1**: gli
  incontri si rifanno fra gli altri, e serve che restino almeno in tre.
- **A mano** non si abbina, e i **bye assegnati** non valgono: ne uscirebbe un incontro che non si gioca più.
- **Correggere** un risultato non segna il turno dopo come da rifare.
- Finiti i turni il pulsante sparisce: resta **Chiudi torneo**.

## Il tabellone

Vale per la Top cut e per l'eliminazione diretta (`services/bracket.py`).

- **Top cut**: se è automatica sono 4 fino a 16 giocatori e 8 da 17 (`top_cut_for`). Entrano i primi in classifica che non si sono ritirati. Se uno
  dei primi si ritira prima del taglio, entra il successivo.
- Con 8 giocatori gli incontri sono 1-8, 4-5, 2-7 e 3-6: il primo e il secondo
  si possono incontrare solo in finale.
- **Eliminazione diretta**: le posizioni sono sorteggiate. Se i giocatori non
  sono 4, 8, 16…, alcuni saltano il primo turno, e solo quello.
- Un tavolo fisso cambia il numero del tavolo, non l'avversario del turno dopo.
- Un turno scritto a mano con incontri diversi segue i suoi tavoli: chi vince al
  tavolo 1 gioca contro chi vince al tavolo 2.

## La classifica finale

Con un tabellone il **piazzamento** lo decide il tabellone: primo chi vince la
finale, poi l'altro finalista, poi chi ha perso in semifinale, e così via. Fra
chi è uscito nello stesso turno vale l'ordine della svizzera; chi non è entrato
nella Top resta dietro. I **punti** e gli **spareggi** sono quelli della
svizzera; **vittorie e sconfitte** contano anche le partite del tabellone.

È la stessa classifica dappertutto: Regia, pagina pubblica, storico, profili,
report per l'editore e inviti.

## Chi si ritira

Dal turno successivo non viene più abbinato, ma **resta in classifica** con
quello che ha fatto fino a lì — segnato come "ritirato". I suoi spareggi si
calcolano sui turni che ha giocato davvero, senza gonfiarli con quelli saltati.

Il posto **non** torna libero e l'iscrizione resta fra i Giocatori: chi si
ritira ha quasi sempre già giocato, quindi continua a contare come presente.

Se a ritirarlo è lo staff, a torneo iniziato, l'avviso dice "Chi organizza ti ha
ritirato dal torneo" e che i risultati restano. "Non sei più iscritto" arriva solo
prima dell'inizio, o a chi era in lista d'attesa (dal 16/12/2026).

## Se c'è uno scorekeeper

Con uno scorekeeper nello staff, il risultato che inserisce un judge non va
subito in classifica: il tavolo mostra "Proposto 2 – 1" e resta lì finché chi
tiene il tabellone preme **Conferma**. Chi ha proposto non può confermare da
solo. Se nello staff non c'è nessuno scorekeeper non cambia niente: i judge
scrivono direttamente.

Su un tavolo vale **una proposta alla volta**: una nuova sostituisce quella di prima,
e quando il risultato è scritto le proposte rimaste non si possono più confermare.

## Chi può fare cosa

Far scorrere i turni, rifarli e chiudere il torneo sono cose da **organizzatore o
capojudge**. Un judge semplice arbitra i tavoli: inserisce risultati, dà
penalità, registra deck check, allunga il tempo di un tavolo.
