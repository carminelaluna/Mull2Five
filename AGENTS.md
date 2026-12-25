# Regole per gli agenti

Valgono per chiunque scriva codice qui, insieme a `CLAUDE.md`, che lo richiama.

## Prima di scrivere: il codice minimo

Adattato da [ponytail](https://github.com/DietrichGebert/ponytail) (MIT, © 2026 DietrichGebert).
Pigri sulla soluzione, mai sul capire: prima si legge il codice che la modifica tocca e chi lo
usa, poi ci si ferma al **primo gradino che risolve tutto**.

1. Serve davvero? Funzioni e opzioni che nessuno ha chiesto non si scrivono: si nominano in una riga.
2. C'è già qui (una funzione, un pezzo di pagina, un servizio)? Si usa, come la usa il resto del codice.
3. Lo fa il linguaggio, il browser o il database? Si usa quello, ma un pezzo nostro viene prima.
4. Lo fa una libreria già installata? Si usa. Una nuova non si aggiunge per poche righe.
5. Basta una riga che si capisce al volo? Una riga.
6. Altrimenti il minimo che funziona, dentro la struttura che c'è.

- Niente strati, conversioni, impostazioni o codice "per dopo". Togliere è meglio che aggiungere.
- Il commento dice solo il perché che il codice non mostra.
- Un difetto si corregge una volta, nel punto comune, dopo aver cercato chi lo chiama.
- Fra due soluzioni lunghe uguali, quella giusta nei casi limite. Il codice spostato tiene i suoi controlli.
- Logica nuova (una condizione, un ciclo, soldi, permessi) porta un test piccolo; un ritocco no.
- Una scorciatoia con un limite noto si scrive: `scorciatoia: <il limite>, <quando cambiarla>`.

**Non si taglia mai**: controlli su quello che arriva da fuori, errori che evitano di perdere dati,
sicurezza, accessibilità, traduzioni, e tutto quello che è stato chiesto.

## Un difetto comincia dalla causa

Da [Superpowers](https://github.com/obra/superpowers) (MIT, © 2025 Jesse Vincent) e dai plugin Code Review e
Security Guidance di [Anthropic](https://github.com/anthropics/claude-plugins-official) (Apache-2.0).

- Prima si riproduce, poi si fa un'ipotesi sola e la si prova con la modifica più piccola. Dopo tre
  correzioni a vuoto ci si ferma: è sbagliata l'idea, e se ne parla con l'utente.
- Il test di una correzione si vede **fallire** senza di lei. «Corretto» vuol dire che il difetto di partenza
  è stato riprovato; «dovrebbe» vuol dire che manca la prova.
- Una schermata toccata si prova anche senza rete e col server in errore: un guasto non sembra un elenco vuoto.
- «Verde» vuol dire che i test sono girati: si guarda quanti, non solo il codice d'uscita.
- Un sospetto, trovato da soli o in una revisione, si verifica nel codice prima di scriverlo o di correggerlo.
- Una rotta che legge o scrive per `id` controlla **di chi è** quella riga. Testo di un utente in `innerHTML`
  passa da `esc`; in un flusso di GitHub non entra mai con `${{ … }}` dentro un comando.
- Una funzione di libreria di cui non si è certi si cerca nella documentazione della versione installata.

## Un lavoro grande comincia da un piano

Dall'idea di [Elephant-Goldfish](https://github.com/google/elephant-goldfish-model) (Google, Apache-2.0):
chi ha scritto il piano non ne vede i buchi, chi lo legge da zero sì. Vale per una funzione nuova su più
schermate, per una modifica allo schema con dati veri o per i pagamenti. Un ritocco si fa e basta.

1. Il piano sta in `reports/`, una pagina: cosa cambia per chi usa il sito, cosa resta fuori, le scelte con
   l'alternativa scartata, i casi scomodi, **come si prova** ogni pezzo e come si torna indietro.
2. Quello che non è stato verificato nel codice si segna **da verificare**, non si dà per buono.
3. Si propone una rilettura a mente fresca: una chat nuova che riceve solo il piano e il codice, non i
   discorsi fatti, e cerca buchi senza modificare niente. Decide l'utente se farla e cosa correggere.
4. Si scrive codice dopo il sì al piano. Se il codice poi va da un'altra parte, si corregge il documento.

## Leggere dal web

Da [Agent Reach](https://github.com/Panniantong/Agent-Reach) (MIT) vengono le regole, non il programma.

- Il titolo o l'anteprima di un risultato non è la pagina: si dice cosa si è letto davvero.
- Accesso richiesto, CAPTCHA o troppe richieste: ci si ferma e lo si dice. Niente altri account, altre strade
  o tentativi a ripetizione. Si legge soltanto: non si scrive, non si commenta, non si mette "mi piace".

## Dopo ogni modifica: lo schemino

Il messaggio che chiude una modifica porta uno schemino: quali file sono cambiati,
cosa influenzano e cosa provare a mano. Serve a chi prova il sito, non a chi legge
il codice.

| File | Cosa cambia | Cosa influenza | Da provare a mano |
|---|---|---|---|
| `frontend/js/esempio.js` | in parole semplici | schermate e ruoli toccati | dove andare, cosa fare, cosa si deve vedere |

- **Tutti i file modificati**, presi da `git status` e `git diff --stat`, non a memoria.
  Test, documenti e traduzioni stanno insieme in una riga sola.
- **Cosa influenza si cerca, non si indovina**: chi importa quella funzione, chi usa
  quella classe CSS o quell'endpoint. Anche le schermate che non si volevano toccare,
  e l'app Android se usa quell'endpoint.
- **Da provare a mano** è un gesto preciso: pagina, ruolo (visitatore, giocatore, judge,
  organizzatore, admin), telefono o computer, risultato atteso. Prima le cose più a rischio.
- Quello che è già stato provato si dice, e si dice come. Quello che non si è potuto
  provare va in cima.
- Se non c'è niente da provare a mano (solo test o documenti), lo si scrive.
- Lo schemino sta nel messaggio, non in un file del repository.

## Risparmiare token

Ogni azione (un comando, una lettura) rimanda al modello **tutta** la conversazione.
Misurato qui a dicembre 2026: una sessione parte da circa 100.000 token e in media ne
rilegge 240.000 a ogni azione. Quindi contano, nell'ordine: conversazioni corte, poche
azioni, risposte corte dei comandi. **Non si risparmia sui controlli**: prima di un push
si fanno tutti.

**Poche azioni**
- Per controllare, salvare, pubblicare e guardare il sito c'è `m2f` (`docs/script.md`): una
  chiamata, attesa compresa, e poche righe in risposta. Lo schemino comincia da `m2f tocca`.
- Prima si decide cosa serve, poi si chiede tutto insieme: più comandi in una chiamata
  sola, letture indipendenti in parallelo.
- Un'attesa (CI, deploy, compilazione) è un comando solo in background che finisce da sé
  e stampa l'esito. Niente giri per vedere a che punto è.
- Mentre si lavora girano solo i test toccati (`pytest tests/test_x.py`); la suite intera
  una volta, prima del commit.
- Uno script di prova si tiene nello scratchpad e si riusa, non si riscrive.

**Poco testo in arrivo**
- Si cerca con `grep -n`, poi si legge solo quel pezzo (`sed -n 'A,Bp'`). Mai un file
  intero di `docs/`, `TODO.md` o i dizionari, e non si rilegge quello che si è già letto.
- L'uscita dei comandi si filtra all'origine: `pytest -q 2>&1 | tail -15`,
  `git diff --stat` prima del diff, `| head`, `| cut -c1-200`. Se fallisce, si allarga lì.
- Una pagina si controlla prima con i numeri (testo tagliato, larghezza, errori); poi
  poche immagini, ritagliate e affiancate in una sola.

**Poco testo in uscita**
- Durante il lavoro una riga, e solo se c'è qualcosa da sapere. Il messaggio finale dice
  esito, cosa resta e lo schemino, senza ripetere i messaggi di prima.
- Niente subagenti se non li chiede l'utente: consumano dallo stesso limite.

**Quando dirlo all'utente**, in una riga: se la richiesta nuova non c'entra con quello che
si è appena fatto, conviene una chat nuova; se il lavoro continua ma una parte è chiusa,
conviene `/compact`.

### Per chi chiede

| Quando | Cosa fare |
|---|---|
| Comincia un lavoro diverso | Chat nuova, o `/clear`: è gratis ed è il risparmio più grande |
| Stesso lavoro, una parte è finita | `/compact tieni file cambiati, decisioni e cosa resta` |
| Pausa di oltre un'ora | Prima di andare `/compact`, o al ritorno una chat nuova: dopo un'ora la storia si ripaga intera |
| Lavoro piccolo e chiaro | Sonnet o `/effort low`, scelti **all'inizio**: cambiare modello a metà fa rileggere tutto |
| Controllare, salvare, pubblicare | `.\m2f` nel terminale, da soli: zero token (`docs/script.md`) |
| Capire dove vanno i limiti | `/usage`; `/context` per cosa occupa la conversazione |

Una richiesta che costa poco dice dove, cosa e quando è finita, con tutto in un messaggio:
«In Segnalazioni, da telefono, lo stato va a capo male: deve stare a destra. Provalo in
locale e, se è verde, pubblica in staging e produzione.»

# Compact instructions

Tieni: la richiesta in corso con le parole dell'utente, i permessi dati e i divieti, i file
cambiati, i commit con dove sono pubblicati, cosa è stato provato e cosa no, cosa resta.
Togli: uscite dei comandi, contenuto dei file, tentativi superati, lavori già pubblicati.
