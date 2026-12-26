# Gli script — le operazioni di tutti i giorni

Le cose che si rifanno ogni volta (controllare, salvare, pubblicare, guardare se il sito sta
bene) sono un comando solo, da scrivere in PowerShell nella cartella del progetto. Non serve
un agente, quindi **non consumano token**: aspettano da soli e stampano solo l'esito.

```powershell
.\m2f
```
Senza niente apre il **menu guidato**: si sceglie un numero, risponde alle domande che servono
(dove pubblicare, il messaggio, se includere i file nuovi) e parte. Prima mostra il comando
scelto, così la volta dopo si può scrivere direttamente. `0`, o Invio a vuoto, torna indietro.

Con un comando il menu non si apre: `.\m2f sito` va dritto. Solo `.\m2f commit` e
`.\m2f pubblica`, che da soli non bastano, fanno le loro domande.

L'elenco dei comandi: `.\m2f aiuto`. Le opzioni di uno: `.\m2f aiuto commit`.

Cosa fare quando qualcosa si rompe sta in [`comandi.md`](comandi.md).

## Il giro normale

1. Si modifica. Mentre si lavora, solo i test toccati:
   ```powershell
   .\m2f test tests/test_payments.py
   ```
2. Finito, tutti i controlli. Mentre girano non si toccano i file:
   ```powershell
   .\m2f test
   ```
3. Si salva e si va sullo staging:
   ```powershell
   .\m2f pubblica staging "Cosa cambia, in una riga"
   ```
4. Si guarda lo staging a mano, poi il sito vero:
   ```powershell
   .\m2f pubblica produzione
   ```

Se non c'è niente da guardare a mano, 3 e 4 insieme: `.\m2f pubblica tutto "Cosa cambia"`.

## I comandi

⚠️ segna quelli che cambiano qualcosa di vero.

| Comando | Cosa fa | Quanto dura |
|---|---|---|
| `.\m2f` o `.\m2f menu` | Il menu guidato | |
| `.\m2f stato` | File da salvare, commit non pubblicati, CI, cosa gira su staging e produzione | secondi |
| `.\m2f test` | ruff, ESLint, test del server su SQLite e PostgreSQL, migrazioni, test del sito, build, prove nel browser | circa 7 min |
| `.\m2f test -Veloce` | Lo stesso senza PostgreSQL e senza prove nel browser: per i passi intermedi | circa 2 min |
| `.\m2f collaudo` | Ogni prova che c'è, anche quelle lunghe, e un report in `reports/`. Con `-Veloce`, `-App`, `-Online`: `docs/collaudo.md` | circa 25 min |
| `.\m2f carico` | Quante persone insieme regge il sito: una copia con la CPU di Render, in container senza internet, e da 100 a 10.000 telefoni finti. Con `-Giocatori`, `-Cpu`, `-Processi`, `-Wifi`. Col portatile in carica | circa 12 min |
| `.\m2f test <file>` | Solo quei test, del server o del sito (`frontend/tests/x.test.js`) | secondi |
| `.\m2f tocca` | Per ogni file cambiato, le pagine e i file che lo usano: la base dello schemino | secondi |
| `.\m2f commit "…"` | Un commit su `develop`, senza pubblicare | secondi |
| ⚠️ `.\m2f pubblica staging` | Push su `develop`, attesa di CI e staging, controllo delle pagine | 4-6 min |
| ⚠️ `.\m2f pubblica produzione` | Porta su `main` quello che è sullo staging, attesa, controllo | 2-4 min |
| ⚠️ `.\m2f pubblica tutto` | Prima l'uno e poi, se è verde, l'altra | 20-25 min |
| `.\m2f sito` | Stato, tutte le pagine e le API di staging e produzione | mezzo minuto |
| `.\m2f ci` | Le ultime CI, e di quella rossa solo l'errore. ⚠️ `-Rilancia` la rifà | secondi |
| `.\m2f backup` | Gli ultimi backup; dà errore se non ce n'è uno buono da due giorni. ⚠️ `-Adesso` ne fa uno | secondi |
| `.\m2f velocita` | I tempi delle pagine su una rete da telefono, a confronto con l'ultima volta. Ogni lunedì lo fa anche GitHub, che scrive su Telegram solo se una pagina peggiora | un minuto |
| `.\m2f avvia` | API e pagine sul PC. `-Riavvia` dopo una modifica al backend, `-Vuoto` con un database di prova | fino a 2 min |
| `.\m2f ferma` | Ferma API, Vite e i pytest rimasti appesi di questo progetto | secondi |
| `.\m2f migrazione` | Cosa cambia nello schema rispetto a quello che è online | secondi |
| `.\m2f migrazione "…"` | Scrive una migrazione nuova, da rileggere | secondi |
| `.\m2f librerie` | Le librerie Python da aggiornare, una volta al mese. ⚠️ `-Applica` riscrive i due elenchi e installa | un minuto; `-Applica` anche dieci |
| `.\m2f app` | I test dell'app Android | 1-5 min |
| `.\m2f app staging` | L'app di prova. `-Installa` la mette sul telefono collegato | circa 5 min |
| `.\m2f app produzione` | Il pacchetto per Google Play: chiede la password della chiave, poi controlla la versione | circa 5 min |

## Cosa controllano da soli

**`commit`** si ferma, e non salva niente:
- davanti a un **file nuovo**: `-Nuovi` lo include, `-SenzaNuovi` lo lascia fuori;
- se nelle righe aggiunte vede una **chiave o l'email di qualcuno**, perché il repository è
  pubblico. Dice in che file, non il valore. Se è un falso allarme, `-Comunque`;
- se non si è su `develop`, o se c'erano già file pronti per un altro commit.

`-Solo file1,cartella2` salva soltanto quelli: serve quando un'altra sessione sta lavorando qui.

**`pubblica`** porta in produzione solo un commit con la CI verde e già sullo staging, mai con
la forza, e chiede conferma mostrando cosa va online. Dopo, non si fida del "riuscito" di
Render: aspetta che il sito risponda con quel commit e apre tutte le pagine. Se la CI è rossa
stampa l'errore e si ferma lì: il sito vero resta com'era.

**Per metterci meno**: più ritocchi in una pubblicazione sola, perché tre costano quanto uno. Per
un ritocco piccolo prima del commit basta `test -Veloce`: PostgreSQL e le prove nel browser le fa
la CI su `develop`, e senza quella verde in produzione non si va. Per schema, pagamenti e
abbinamenti resta `test` intero.

**`test`** dice cosa ha saltato: PostgreSQL se Docker è spento, le prove nel browser se la porta
8000 è occupata (`.\m2f ferma`). Se un file cambia mentre gira, il risultato non vale e lo dice.

Quando qualcosa non va l'ultima riga comincia con `FERMO:`. Per farlo guardare a un agente
basta incollare da lì in su: è già corto.

## Cosa resta a mano

- Guardare se una schermata è bella e se si capisce.
- Caricare l'app su Google Play, e quello che si fa nei pannelli di Render, Supabase e register.it.
- Aggiornare la bacheca Trello.
- Ripristinare un backup: è raro e delicato, i passi sono in `comandi.md`, sezione 7.

## Per gli agenti

Si usano questi comandi al posto di quelli scritti a mano. Da Git Bash:
```bash
powershell -NoProfile -File m2f.ps1 test -Veloce
```
Senza una tastiera il menu non si apre: `m2f` da solo dà l'elenco. `pubblica` e `test` vanno
lanciati in background. **`-Si` salta la conferma: si usa solo dopo
l'ok esplicito dell'utente**, e per la produzione serve che abbia detto produzione. `velocita`
va lanciato da solo: insieme ai test i tempi non valgono.

## Aggiungerne uno

Un file `.ps1` in `scripts/comandi/` con in testa `.SYNOPSIS`: il nome del file è il comando, e
compare da solo nell'elenco. I pezzi comuni stanno in `comune.ps1`. Va aggiunto alla tabella
qui sopra e al menu (`menu.ps1`): lo controlla `tests/test_scripts.py`, insieme al BOM (senza, Windows PowerShell
sbaglia gli accenti) e agli a capo degli `.sh`.
