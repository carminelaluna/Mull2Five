# Comandi — la bibbia per quando qualcosa non va

Tutto quello che serve per capire e rimettere in piedi Mull2Five da soli. Ogni
sezione parte dal sintomo e arriva al comando. Il perché delle cose sta in
[`hosting.md`](hosting.md) e in [`storia.md`](storia.md) (le "Trappole").

**Qui non ci sono password né token**: il repository è pubblico. Stanno nel
password manager, e su Render e GitHub come variabili e segreti.

**Dove si scrivono i comandi.**
- In **PowerShell**, sul PC, tutti quelli senza indicazioni. Si parte dalla
  cartella del progetto:
  ```powershell
  cd "C:\Users\Zero\Documents\Project\Tournament Organizer"
  ```
- Il lato Python gira **sotto WSL**, mai con il Python di Windows. Sono i comandi
  che cominciano con `wsl --cd "C:\…"`: il percorso è quello di Windows, e WSL lo
  traduce da solo. La forma `wsl bash -lc 'cd "…" && …'` che c'è in `CLAUDE.md`
  funziona da Git Bash ma **non da PowerShell**, perché PowerShell toglie le
  virgolette interne e il percorso con lo spazio si spezza.
- **Git Bash** serve solo per decifrare e ripristinare i backup: ha già `gpg`.
- In PowerShell `curl` non è curl: si scrive `curl.exe`.

Per il lavoro di tutti i giorni (controlli, commit, pubblicazione, stato del sito) c'è
`.\m2f`: [`script.md`](script.md). Qui ci sono i passi uno per uno, per quando non basta.

⚠️ segna i comandi che cambiano qualcosa di vero.

---

## 1. Prima di tutto: com'è messo il sito

```powershell
Invoke-RestMethod https://mull2five.it/health | ConvertTo-Json
```
```powershell
Invoke-RestMethod https://mull2five-staging.onrender.com/health | ConvertTo-Json
```

| Campo | Se va bene | Se no |
|---|---|---|
| `status` | `ok` | `degraded`: il database non risponde, o lo schema è indietro |
| `database` | `ok` | `error`: Supabase non risponde → sezione 3 |
| `commit` | lo sha dell'ultimo push su `main` (staging: `develop`) | un commit vecchio: il deploy non è arrivato → sezione 4 |
| `schema.indietro` | `false` | `true`: le migrazioni non sono state applicate → sezione 6 |

Nessuna risposta? Prima di cercare un guasto nostro, guarda se è giù qualcuno
dei fornitori:
- Render: https://status.render.com
- Supabase: https://status.supabase.com
- GitHub: https://www.githubstatus.com

**I pannelli.**

| Cosa | Dove |
|---|---|
| Server, log, deploy, variabili | https://dashboard.render.com → `mull2five` (produzione) o `mull2five-staging` |
| Database | https://supabase.com/dashboard → progetto di produzione o di staging |
| Codice, CI, backup, controlli | https://github.com/carminelaluna/Mull2Five/actions |
| Dominio, DNS, caselle email | pannello di register.it (chiede un codice per le aree protette) |
| Accesso con Google | https://console.cloud.google.com → progetto `mull2five` |
| Bot Telegram | `@BotFather` su Telegram |

---

## 2. Gli avvisi su Telegram: cosa vogliono dire

| Avviso | Vuol dire | Cosa fare |
|---|---|---|
| 🔴 mull2five.it non risponde | Tre tentativi andati a vuoto | Status page (sezione 1), poi i log di Render (sezione 3) |
| 🟠 risponde, ma il database non risponde | Supabase giù o irraggiungibile | Sezione 3, "Il database non risponde" |
| 🟠 risponde, ma lo schema è a X invece che a Y | Migrazioni non applicate | Sezione 6 |
| 🟢 è di nuovo su, dopo … | Risolto | Niente |
| 🚀 In produzione abc1234: titolo | Deploy arrivato | Niente |
| ⏳ main è a X, ma in produzione gira ancora Y | La CI non è verde, o il deploy è fallito o fermo | Sezione 4, "Il deploy non arriva" |
| ❌ CI rossa su main | Quel commit non va in produzione: il sito resta alla versione di prima | Sezione 5; corretto e pushato, con la CI verde il deploy parte da solo |
| mull2five.it is DOWN (dal bot di Healthchecks.io) | Da un quarto d'ora il sito non manda il battito: giù, o non raggiungibile dal suo dominio | Come 🔴: status page, poi i log di Render (sezione 3) |
| mull2five.it is UP (Healthchecks.io) | Il battito è tornato | Niente |
| Su Healthchecks.io il controllo resta *new* o va *late* subito dopo aver messo `HEARTBEAT_URL`, e nessuna richiesta arriva da `python-httpx` | Il valore su Render ha un a capo o uno spazio in fondo: httpx rifiuta l'indirizzo | Render → `mull2five` → Environment → *Edit*: nel valore *Fine* e poi *Backspace*, *Save, rebuild and deploy*. Il primo battito arriva un minuto dopo il deploy |
| 🔴 Backup del database fallito | Il backup di oggi non c'è | Sezione 7, "Il backup fallisce" |
| 🗄️ Nessun backup riuscito da … | GitHub non l'ha fatto partire | Sezione 7, lanciarlo a mano |
| ✅ Backup di nuovo a posto | Risolto | Niente |
| 🧪 Prova, il database sta bene | Una prova lanciata a mano | Niente |
| 🐢 Velocità di mull2five.it | La misura del lunedì ha trovato una pagina molto più lenta delle settimane prima, o che si sposta mentre si riempie, anche riprovando | `.\m2f velocita` per rivederla dal PC. Se è lenta anche lì, guardare cosa è andato in produzione negli ultimi sette giorni |
| ⚠️ La misura settimanale della velocità non è riuscita | Si è fermata la misura, non il sito | GitHub → Actions → **Velocità**: leggere l'errore e rilanciarla |
| 😴 Lo staging non risponde o ha il database in pausa | Supabase di staging in pausa | Sezione 3, "Lo staging non parte" |
| ⏸️ Il controllo da GitHub non passa da più di 3 ore | GitHub ha fermato i lavori pianificati | Sezione 5, "I lavori pianificati non partono" |
| ▶️ Il controllo da GitHub è ripartito | Risolto | Niente |
| 📱 Un nuovo account è entrato nell'app Android | Qualcuno ha fatto il primo accesso dall'app: forse un tester nuovo | Guardare il conto vero sulla Dashboard di Play Console (`docs/android.md`) |
| 📬 casella / Da / Oggetto | È arrivata un'email | Leggerla |
| ⚠️ Non riesco a leggere casella@… | Il sito non entra nella casella | Sezione 8, "Una casella non si legge" |
| ✅ casella si legge di nuovo | Risolto | Niente |
| [Mull2Five CRITICAL] Database non raggiungibile | Lo dice il sito stesso, ogni minuto | Sezione 3 |
| [Mull2Five INFO] Database tornato raggiungibile | Risolto | Niente |
| [Mull2Five ERROR] Errore 500 su METODO /percorso | Un bug, al massimo un avviso ogni 5 minuti per endpoint | Log di Render: cercare il percorso e leggere il traceback |
| [Mull2Five ERROR] Email non partite da casella@… | Quella casella non manda | Sezione 8, "Le email non partono" |
| [Mull2Five WARNING] Database a N MB | Vicino al limite gratuito di Supabase (500 MB) | Passare a Supabase Pro |

Se il bot è spento, nessun avviso **non** vuol dire che va tutto bene. Per
provarlo: GitHub → Actions → **Stato del sito** → *Run workflow*. Deve arrivare
"✅ mull2five.it sta bene", oppure il riassunto di cosa non va.

---

## 3. Il sito è giù o zoppica

### I log
Render → `mull2five` → **Logs**. Gli errori dell'app sono le righe `ERROR`; un
500 ha il traceback subito sotto. Un avvio riuscito finisce con `Database pronto.` e
`Application startup complete`: se mancano, si è fermato prima. Le singole richieste
non ci sono, di proposito (gli indirizzi contengono i link di reset). Gli eventi di deploy (partito, fallito,
riuscito) sono in **Events**.

### Riavviare
⚠️ Render → `mull2five` → **Restart service**, accanto o dentro il menu
*Manual Deploy*. Riavvia la stessa versione, senza ricostruire.

### Ripubblicare l'ultimo commit
⚠️ Render → `mull2five` → **Manual Deploy** → **Deploy latest commit**.
Se il problema era la cache della build: **Clear build cache & deploy**.

### Chiudere il sito per lavori
Chi apre una pagina trova «Stiamo sistemando il sito»; chi ce l'ha già aperto resta dov'è, e alla
prima richiesta legge «Il sito è in manutenzione: riprova fra poco». Lo stesso nell'app.

⚠️ Resta fuori **chiunque**, admin compreso, e un torneo in corso si ferma: si fa a sale vuote.

1. Render → `mull2five` → **Environment** → `MAINTENANCE` = `true` → **Save and deploy** (non serve
   ricostruire). Vuota non va bene, il deploy fallisce: o `true`, o `false`, o la variabile non c'è.
2. È chiuso quando questo risponde `503`:
   ```powershell
   curl.exe -s -o NUL -w "%{http_code}" https://mull2five.it/
   ```
3. Per riaprire: `MAINTENANCE` = `false` → **Save and deploy**, e lo stesso comando risponde `200`.

Restano aperti `/health` (quindi niente avvisi su Telegram: se ne arriva uno, è un guasto vero), i webhook
di Stripe e PayPal e i file. Stanno fermi la lista d'attesa, le scadenze dei pagamenti, i promemoria e i
nomi delle carte: ripartono con il sito, e le scadenze passate intanto scattano subito dopo. A sito chiuso
`.\m2f sito` segna un errore su ogni pagina: è giusto così.

**Se sono giù il server o il database** la variabile non basta, perché per ripartire il sito aspetta il
database. Render → `mull2five` → **Settings** → **Maintenance Mode**: vale subito, con la pagina
standard di Render. Chiude tutto, `/health` e webhook compresi, quindi su Telegram arriva 🔴.
Va bene anche quando si ripristina un backup sullo stesso database: la nostra pagina promette
che i dati salvati restano al loro posto, e lì non è vero.

### A tutti esce "troppe richieste" (429)

I limiti contano per indirizzo di chi visita (`backend/app/core/visitor.py`). Se
un 429 esce a persone in posti diversi, il sito le sta vedendo come una sola:
vuol dire che non arriva più l'indirizzo scritto da Cloudflare.

1. Render → il servizio → **Restart**: i conti ripartono da zero, e c'è un minuto
   di respiro.
2. Torna alla versione precedente (sezione 4) se è cominciato con un deploy.
3. Altrimenti guarda su `status.render.com`: potrebbe essere cambiato qualcosa
   davanti al sito.

Se invece capita solo in un negozio, è il Wi-Fi condiviso: per il sito chi sta
sulla stessa rete è un indirizzo solo. I limiti (`backend/app/core/limiter.py`):

| Cosa | Per rete |
|---|---|
| Entrare, anche con Google | 60 al minuto, 100 in dieci minuti |
| Account nuovi | 30 al minuto, 60 in dieci minuti |
| Link "password dimenticata" | 10 al minuto, 30 in dieci minuti |
| Aprire la stessa pagina senza essere entrati | 600 al minuto |

Chi è entrato si conta per account, non per rete: 600 richieste al minuto in tutto. Una scheda della
Regia ne fa circa 80, un telefono meno di 10.

Al più dura dieci minuti, e chi è già entrato continua a usare il sito. Chi ha
fretta passa dai dati del telefono, oppure **Restart** del servizio.

### A tutti esce "In questo momento il sito è pieno" (503)

Arrivano più richieste di quante il sito riesca a servirne: chi aspetta da più di 15 secondi riceve
questa risposta, così il sito continua a lavorare per gli altri. Non serve riavviare: quando la gente
cala passa da solo.

- Se succede durante un evento grande, serve più potenza: su Render, il piano del servizio.
- Se succede con poche persone, qualcosa è lento: guarda la CPU nelle *Metrics* di Render, poi il database, qui sotto.
- Quante persone regge lo dice `.\m2f carico`, su una copia in questo computer.

### Uno ha pagato con Stripe e non risulta iscritto

Prima si guarda in Le mie iscrizioni: "Pagamento in corso" vuol dire un metodo lento (SEPA,
Multibanco), e si aspetta. Altrimenti nei log si cerca `Stripe: incassata la pagina`: la riga
porta la pagina di pagamento (`cs_…`) e il conto del negozio (`acct_…`). L'iscrizione non c'è
più, quindi il rimborso lo fa il negozio dal suo pannello Stripe, cercando quel pagamento.

### Il database non risponde
1. Supabase → progetto di produzione: c'è scritto *Paused*? → **Resume project**
   (circa sei minuti), poi su Render **Deploy latest commit**. In produzione non
   dovrebbe succedere: si mette in pausa solo dopo una settimana senza richieste.
2. Status page di Supabase.
3. Render → Environment: `DATABASE_URL` dev'essere il **session pooler**
   (`…pooler.supabase.com:5432`), con `postgresql+psycopg://`. Il collegamento
   diretto è solo IPv6, e Render esce in IPv4.

### Lo staging non parte ("Failed service" su Render)
Di solito il database dello staging è in pausa.
⚠️ Supabase → progetto di staging → **Resume project**, aspettare, poi Render →
`mull2five-staging` → **Manual Deploy** → **Deploy latest commit**.
Lo tiene sveglio `staging-keepalive.yml`, ogni tre giorni.

---

## 4. Deploy, rami e come tornare indietro

`develop` va sullo staging, `main` va in produzione. **Il push su `main` è
l'unico gesto che tocca il sito vero**. Il deploy parte da solo, ma dal
24/11/2026 solo quando la CI di quel commit è verde (Render → *Settings →
Auto-Deploy → After CI Checks Pass*): con la CI che gira passano una decina di
minuti, con la CI rossa non parte. Lo staging invece si aggiorna a ogni push.

### Dov'è il codice
```powershell
git status
```
```powershell
git log --oneline -10
```
```powershell
git fetch origin
git log --oneline -1 origin/main origin/develop
```
Il commit che gira davvero lo dice `/health` (sezione 1).

### Pubblicare sullo staging
⚠️
```powershell
git push origin develop
```

### Portare in produzione quello che c'è su develop
Prima si controlla che `main` non abbia commit che `develop` non ha. Poi `main`
si porta avanti fino a `develop`, senza merge e senza force. Si porta
`origin/develop`, cioè quello che lo staging ha già, non il `develop` locale:
lì possono esserci commit mai pushati, mai passati dallo staging (il 24/11/2026
ce n'era uno di un'altra sessione).
⚠️
```powershell
git fetch origin
git merge-base --is-ancestor origin/main origin/develop
if ($LASTEXITCODE -eq 0) { git push origin origin/develop:refs/heads/main } else { "main ha commit che develop non ha: fermati e guarda" }
```
**Mai `git push --force` su `main`.**

### Il deploy non arriva (⏳, o `commit` vecchio in /health)
1. La CI di quel commit è finita, e verde? Finché gira o è rossa, Render non
   pubblica: è voluto.
   ```powershell
   gh run list --workflow ci.yml --branch main --limit 3
   ```
   Rossa: sezione 5, "La CI è rossa". Per pubblicare lo stesso, sapendo cosa
   si fa: ⚠️ **Manual Deploy → Deploy latest commit**, che non guarda la CI.
2. Render → `mull2five` → **Events**: l'ultimo deploy è *failed*, *canceled* o
   in corso da tanto?
3. **Fallito**: i log del deploy dicono perché. Il sito intanto resta sulla
   versione di prima: non è giù.
   - "Database non pronto": è fallita una migrazione (sezione 6).
   - "SECRET_KEY è quella scritta nel repository pubblico": su Render manca
     `SECRET_KEY`, o è rimasta quella d'esempio. Il sito si rifiuta di partire,
     perché con quella chiunque si firmerebbe un accesso da admin. ⚠️ Render →
     Environment → `SECRET_KEY` = una stringa lunga e casuale, da
     `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Cambiarla
     fa uscire tutti: si rientra normalmente.
4. **Fermo da tanto**, magari con *Timed Out / no open ports*: quasi sempre è
   una migrazione che aspetta un lock (29/09/2026). ⚠️ **Restart service**, e
   subito dopo **Manual Deploy → Deploy latest commit**: l'istanza vecchia
   molla le connessioni, e il lock si libera.
5. Il deploy non è proprio partito, con la CI verde: GitHub → *Settings →
   GitHub Apps* → l'app **Render** deve essere installata sul repository.
   Intanto, **Deploy latest commit**.

### Tornare a una versione precedente
**Strada veloce, da Render.** ⚠️ Render → `mull2five` → **Events** → sul deploy
buono **Rollback**, oppure **Manual Deploy → Deploy a specific commit**. Dopo,
controlla in *Settings* che l'**Auto-Deploy** sia ancora su *After CI Checks
Pass*. Il prossimo push su `main` ripubblica comunque il codice nuovo.

**Strada pulita, da git**: il revert resta nella storia.
⚠️
```powershell
git revert <sha-del-commit-rotto>
git push origin develop
```
Poi si porta in produzione come sopra.

**Attenzione allo schema**: tornare indietro col codice **non** toglie le
migrazioni già applicate. Il codice vecchio con uno schema nuovo di solito
funziona, perché le colonne nuove le ignora; ma prima di un rollback che passa
sopra una migrazione, guarda quale (sezione 6).

---

## 5. GitHub Actions: CI, controlli, backup

Si usa `gh`, già autenticato sul PC.

```powershell
gh run list --limit 10
```
```powershell
gh run list --workflow ci.yml --branch main --limit 5
```
```powershell
gh run view <id-del-run> --log-failed
```
⚠️ Rilanciare solo la parte fallita:
```powershell
gh run rerun <id-del-run> --failed
```

### La CI è rossa
`gh run view <id> --log-failed` dice quale job e quale test. I job sono quattro:
Backend su SQLite, Backend su PostgreSQL, Frontend, E2E (a ogni push, su `develop` e su `main`).
Gli stessi controlli si lanciano in locale (sezione 12). Tre rossi già visti
che non erano bug del sito:
- `ModuleNotFoundError: No module named 'tests'`: un test importa da un altro.
  Lo risolve `pythonpath = ["."]` in `pyproject.toml`.
- `test_locked_dependencies` rosso, o `THESE PACKAGES DO NOT MATCH THE HASHES`: è
  cambiato `pyproject.toml` senza rifare `requirements.lock`. I comandi sono in
  `docs/hosting.md`, "Aggiornare le librerie".
- `Playwright does not support chromium on ubuntuXX`: GitHub ha cambiato
  Ubuntu. Il job E2E è fissato su `ubuntu-24.04` in `ci.yml`.
- Su `main` i test risultano **saltati** ("skipped"): è voluto, quel commit è già verde su
  `develop`. Per rifarli tutti lo stesso: un commit nuovo, che passa da `develop`.

### I lavori pianificati non partono (⏸️, 🗄️)
GitHub **spegne i workflow pianificati dopo 60 giorni senza commit** sul
repository, e nelle giornate storte li fa partire in ritardo o li salta.
```powershell
gh workflow list --all
```
Se uno è `disabled_inactivity`: ⚠️
```powershell
gh workflow enable stato-sito.yml
gh workflow enable backup.yml
gh workflow enable staging-keepalive.yml
gh workflow enable velocita.yml
```

### Lanciare a mano
⚠️ Lo stato del sito: scrive sempre, quindi fa anche da prova del bot.
```powershell
gh workflow run stato-sito.yml --ref main
```
⚠️ La velocità: con la prova scrive su Telegram anche se va tutto bene.
```powershell
gh workflow run velocita.yml --ref main -f prova_avviso=true
```
⚠️ Il backup, sezione 7.

⚠️ La prova dell'avviso di backup fallito: fallisce apposta, il database non viene toccato.
```powershell
gh workflow run backup.yml --ref main -f prova_avviso=true
```

### I segreti di GitHub
```powershell
gh secret list
```
⚠️ Cambiarne uno: chiede il valore e non lo mostra.
```powershell
gh secret set TELEGRAM_BOT_TOKEN
```
I segreti che servono: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`,
`BACKUP_DATABASE_URL`, `BACKUP_PASSPHRASE`.

---

## 6. Database e migrazioni

**Lo schema lo descrivono i modelli e lo applica Alembic.** Niente `ALTER TABLE`
a mano: una revisione nuova in `migrations/versions/`. Le migrazioni girano a
ogni deploy prima che il sito si accenda (`backend/app/prepara_database.py`): se
falliscono il deploy si ferma, e resta su la versione di prima.

### A che punto è
Lo dice `/health`, in `schema.applicata` e `schema.attesa`. In locale:
```powershell
wsl --cd "C:\Users\Zero\Documents\Project\Tournament Organizer" DATABASE_URL=sqlite:///./mull2five_dev.db ./.venv/bin/alembic current
```
```powershell
wsl --cd "C:\Users\Zero\Documents\Project\Tournament Organizer" ./.venv/bin/alembic history
```

### Cosa cambia rispetto alla produzione
**Prima di toccare lo schema**: in produzione gira l'ultimo commit
*pubblicato*, non quello che hai in locale.
```powershell
git diff <sha-di-health>..HEAD -- backend/app/models.py migrations/versions
```

### Una migrazione nuova
Dopo aver cambiato `models.py`:
```powershell
.\m2f migrazione "cosa cambia"
```
Confronta i modelli con un database nuovo, fatto solo dalle migrazioni. Non con
`mull2five_dev.db`: è vecchio, ha differenze sue e finirebbero nel file.
Rileggi il file generato, poi provala su un database **con molte righe**: lo
staging riempito da un backup (sezione 7). Con poche righe gli errori di
unicità non si vedono, ed è la trappola del 23/09/2026.

### Una migrazione fallita in produzione
1. Il sito resta sulla versione di prima: nessun panico.
2. Render → Events → il deploy fallito → log: la riga dopo "Database non
   pronto" dice cosa.
3. Si corregge con una **revisione nuova**, su `develop`; si prova sullo staging
   pieno, poi si porta su `main`.
4. Se il messaggio parla di `lock timeout`: la DDL aspettava un'altra
   transazione. Si rilancia il deploy (sezione 4, "Fermo da tanto").

### Guardare dentro il database di produzione
Supabase → progetto di produzione → **SQL Editor**. Per leggere:
```sql
select pg_size_pretty(pg_database_size(current_database()));   -- quanto pesa
select version_num from alembic_version;                         -- revisione applicata
select id, email, role from users where email = 'qualcuno@esempio.it';
```
⚠️ Rendere admin un account esistente:
```sql
update users set role = 'admin' where email = 'qualcuno@esempio.it';
```
Ogni altra scrittura a mano su produzione: **prima un backup** (sezione 7).

---

## 7. Backup e ripristino

Ogni notte GitHub fa un backup cifrato dello schema `public`, e lo tiene **30
giorni**. "Ogni notte" in pratica vuol dire fra le 8 e le 12, e a volte salta.
Supabase gratuito **non** fa backup suoi.

### Lanciare un backup adesso
⚠️
```powershell
gh workflow run backup.yml --ref main
```
```powershell
gh run list --workflow backup.yml --limit 5
```

### Il backup fallisce
```powershell
gh run view <id-del-run> --log-failed
```
- "Mancano i segreti": `gh secret list`, e rimettere quello che manca.
- `pg_dump: error: aborting because of server version mismatch`: Supabase è
  passato a una versione di PostgreSQL più nuova di 17. Alzare `postgres:17` in
  `.github/workflows/backup.yml`.
- Errori di connessione: il database è giù (sezione 3) o
  `BACKUP_DATABASE_URL` è cambiato. Dev'essere il session pooler con
  `postgresql://`, **senza** `+psycopg`.

### Scaricare un backup
```powershell
gh run list --workflow backup.yml --status success --limit 5
```
```powershell
gh run download <id-del-run> -D C:\temp\backup-m2f
```
Si scarica fuori dal progetto, così un dump non finisce mai in un commit. Il
file `mull2five-AAAA-MM-GG_HHMM.dump.gpg` sta in `C:\temp\backup-m2f`, o in una
sottocartella con lo stesso nome.

### Decifrare (Git Bash)
Chiede la passphrase, quella di `BACKUP_PASSPHRASE` nel password manager.
**Senza passphrase i backup sono illeggibili.** Dalla cartella dove sta il file:
```bash
gpg --output mull2five.dump --decrypt mull2five-AAAA-MM-GG_HHMM.dump.gpg
```

### Ripristinare nello staging, per riempirlo e per provare il ripristino (Git Bash, Docker acceso)
⚠️ Cancella e riscrive lo schema `public` del database indicato.
```bash
docker run --rm -v "$PWD:/backup" postgres:17 pg_restore --clean --if-exists \
  --no-owner --dbname "<URL dello staging, con postgresql://>" /backup/mull2five.dump
```
**Subito dopo** si tolgono i dati personali, da PowerShell. L'URL si scrive a
mano: lo script non lo legge mai da `.env`. Con `--exec` niente shell in mezzo,
così una password con `&` o `$` arriva intera.
```powershell
wsl --cd "C:\Users\Zero\Documents\Project\Tournament Organizer" --exec ./.venv/bin/python scripts/anonimizza.py "<URL dello staging>" anonimizza-davvero
```
Se si ferma a metà, quel database non è utilizzabile: si butta e si rifà. Poi
una password per entrare: la procedura è in `hosting.md`, "Riempire lo staging
da un backup", punto 6.

### Ripristinare la produzione (il giorno brutto)
⚠️⚠️ Solo se i dati di produzione sono persi o rovinati.
1. **Prima** un backup di com'è adesso, anche se rotto: `gh workflow run backup.yml --ref main`.
2. Scegli il backup buono più recente, scaricalo e decifralo (sopra).
3. Due strade:
   - **Stesso progetto Supabase**: `pg_restore --clean --if-exists` come sopra,
     con l'URL di produzione. Prima si chiude il sito con la modalità manutenzione
     di Render (sezione 3, "Chiudere il sito per lavori").
   - **Progetto Supabase nuovo**, a Francoforte: ripristina lì, poi Render →
     `mull2five` → Environment → `DATABASE_URL` nuovo (session pooler,
     `postgresql+psycopg://`). Salvare fa partire il deploy. Va aggiornato anche
     il segreto `BACKUP_DATABASE_URL` su GitHub, e chiusa la Data API del
     progetto nuovo (`hosting.md`, Passo 4).
4. `/health`: `database: ok`, e `schema.indietro` deve tornare `false` (il
   deploy applica le migrazioni mancanti).
5. Quello che è successo dopo il backup è perso: avvisare i negozi.

### Alla fine, sempre
Cancella `mull2five.dump`: è il database in chiaro.
```powershell
Remove-Item -Recurse -Force C:\temp\backup-m2f
```

---

## 8. Email

| | Server | Porta |
|---|---|---|
| Invio (SMTP) | `authsmtp.securemail.pro` | 587, STARTTLS |
| Lettura (IMAP, per gli avvisi 📬) | `pop.securemail.pro` (sì, "pop") | 993, SSL |

Le caselle sono tre: `info@` per l'accesso, `commercial@` per i pagamenti, la
casella admin per tutto il resto. Le variabili `SMTP_*` sono su Render, solo in
produzione: sullo staging sono vuote di proposito.

### Un giocatore dice che non gli arriva niente
Se l'ha iscritto il negozio (al banco o da file) e non è mai entrato, è voluto: per
email riceve solo l'invito. Apre l'account con **Password dimenticata** e la stessa
email, e da lì gli arriva tutto. I dettagli sono in `back-office.md`, "Annunci".

Lo stesso vale per chi si è registrato e non ha aperto il link di conferma: lo rimanda da
**Account → Rimanda il link**, o si conferma scegliendo la password con **Password
dimenticata**. Per vedere se ha confermato (vuoto = no):

```sql
select email, email_confirmed_at from users where email = 'qualcuno@esempio.it';
```

### Le email non partono
- Su Telegram arriva "Email non partite da …"; nei log di Render c'è "Email non
  inviata".
- `SMTPAuthenticationError`: la password della casella è cambiata. Rimetterla
  su Render (`SMTP_PASSWORD`, `SMTP_ACCOUNT_PASSWORD` o
  `SMTP_PAYMENTS_PASSWORD`), poi salvare e far partire il deploy.
- Timeout o connessione rifiutata: register.it ha un problema. Si controlla con
  ```powershell
  Test-NetConnection authsmtp.securemail.pro -Port 587
  ```
- La prova vera: "Password dimenticata" sul sito con un tuo indirizzo.
- Piano B: **Brevo**, già autenticato su `avvisi.mull2five.it`. Come passarci è
  in `hosting.md`, Passo 8, punto 5.

### Una casella non si legge (⚠️ su Telegram)
- `AUTHENTICATIONFAILED` su **tutte** le caselle: `IMAP_HOST` sbagliato. Dev'essere
  `pop.securemail.pro`, non `mail.securemail.pro`.
- Su **una** sola: è cambiata la sua password. Si cambia la variabile `SMTP_*`
  di quella casella.
- Per escludere la password: entra nella webmail di register.it con la stessa.

---

## 9. Accesso con Google

```powershell
Invoke-RestMethod https://mull2five.it/api/auth/rules
```
`google_login` dev'essere `True`. Se è `False`, mancano `GOOGLE_CLIENT_ID` o
`GOOGLE_CLIENT_SECRET` su Render.

Google rifiuta l'accesso? Guarda il `client_id` che il sito manda a Google:
```powershell
(Invoke-RestMethod -Method Post -Uri https://mull2five.it/api/auth/google/start -ContentType 'application/json' -Body '{"next":""}').authorization_url
```
Nell'indirizzo, `client_id=` deve finire con `.apps.googleusercontent.com`. Se
comincia con `GOCSPX-`, ID e secret sono scambiati su Render: correggi, e
⚠️ **rigenera il secret** nella Google Cloud Console, perché è finito in un
indirizzo pubblico.

`redirect_uri_mismatch`: l'indirizzo registrato nella console dev'essere
identico, `https://mull2five.it/api/auth/google/callback`, senza `/` in fondo.

---

## 10. Dominio, DNS, Telegram

### Il dominio
```powershell
nslookup mull2five.it
```
```powershell
nslookup www.mull2five.it
```
```powershell
nslookup -type=mx mull2five.it
```
Deve venire fuori: `mull2five.it` → `216.24.57.1`; `www` → `mull2five.onrender.com`;
la posta → `mail.register.it`. I record si cambiano nel pannello di register.it,
alla voce zona DNS.

Il vecchio indirizzo deve rimandare al dominio:
```powershell
curl.exe -sI https://mull2five.onrender.com/events.html
```
Deve rispondere `301` con `location: https://mull2five.it/events.html`.

Certificato scaduto o non valido: Render → `mull2five` → *Settings* →
*Custom Domains*. Se il dominio non è *Verified*, è il DNS. Il primo
certificato può fallire per qualche minuto, poi Render ritenta da solo.

### Il bot Telegram
- **Il token è finito dove non doveva**: ⚠️ `@BotFather` → `/revoke` → scegli
  il bot. Poi il token nuovo va in Render → `mull2five` → Environment →
  `TELEGRAM_BOT_TOKEN`, e su GitHub con `gh secret set TELEGRAM_BOT_TOKEN`.
- **Il chat id**: scrivi qualcosa al bot, poi apri nel browser
  `https://api.telegram.org/bot<TOKEN>/getUpdates` e leggi il numero dopo
  `"chat":{"id":`.
- **Prova**: GitHub → Actions → Stato del sito → *Run workflow*.
- Gli avvisi dal sito (📬, ⚠️, ⏸️, errori 500) partono solo con
  `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` su Render. Quelli da GitHub partono
  solo con i due segreti omonimi.

---

## 11. L'app Android

È un'app nativa che parla con l'API del sito. Tutto il resto — prima
installazione, chiave, Google Play — in [`android.md`](android.md).

### Il link a un torneo apre il browser, non l'app
Il sito non riconosce la firma dell'app. Cosa dichiara:
```powershell
Invoke-RestMethod https://mull2five.it/.well-known/assetlinks.json | ConvertTo-Json -Depth 5
```
```powershell
Invoke-RestMethod https://mull2five-staging.onrender.com/.well-known/assetlinks.json | ConvertTo-Json -Depth 5
```
- `[]`: manca `ANDROID_CERT_FINGERPRINTS` su Render. In produzione vanno le due
  impronte della Play Console (*Integrità dell'app* → *Firma dell'app*); sullo
  staging quella che stampa `compila.ps1`.
- Pacchetto o impronta diversi da quelli dell'app installata: un APK compilato
  su un altro PC ha un'altra chiave di debug; si aggiunge la sua impronta dopo
  una virgola.

Corretta la variabile, Render riparte; Android ricontrolla quando l'app si
reinstalla o si aggiorna.

### L'app dice "Nessuna connessione"
Sullo staging di solito dormiva: un minuto, poi "Riprova". In produzione si
guarda se il sito risponde:
```powershell
Invoke-RestMethod https://mull2five.it/health
```

### Le notifiche arrivano sul telefono dopo un quarto d'ora, non subito
Firebase manca da una delle due parti (`android.md`, "Firebase"). Alla fine di
`compila.ps1` c'è scritto "Firebase: si" o "Firebase: no": con "no" manca
`android\app\google-services.json`. Sul server serve `FCM_SERVICE_ACCOUNT` su
Render; se c'è ma è sbagliata, nei log di Render si legge `FCM: risposta …` o
`FCM_SERVICE_ACCOUNT non è il JSON di una chiave di servizio`. Nel frattempo le
notifiche arrivano lo stesso, ogni 15 minuti.

### Le notifiche del browser (o dell'iPhone) non arrivano
Prima le chiavi: `enabled` deve essere `True`.
```powershell
Invoke-RestMethod https://mull2five.it/api/push/vapid-key
```
Con `False` mancano `VAPID_PUBLIC_KEY` e `VAPID_PRIVATE_KEY` su Render
(`hosting.md`, "Le notifiche del browser"). Con `True`, nei log di Render si cerca
`Web push: risposta`: un 403 da `web.push.apple.com` vuol dire chiavi o
`VAPID_SUBJECT` sbagliati, o chiavi cambiate dopo che il browser si era iscritto
(lì si disattivano e riattivano dalla campanella). Sull'iPhone funzionano solo
aprendo il sito dall'icona in Home: `https://mull2five.it/iphone.html`.

### Ricompilare
```powershell
powershell -ExecutionPolicy Bypass -File android\compila.ps1 -Ambiente staging
```
⚠️ Quella vera, da caricare su Google Play (chiede la password della chiave;
prima si alza `versionCode` in `android/app/build.gradle.kts`):
```powershell
powershell -ExecutionPolicy Bypass -File android\compila.ps1 -Ambiente produzione
```

---

## 12. Lavorare in locale

### Avviare il sito
L'API, in un terminale. Va riavviata dopo ogni modifica al backend: gira senza `--reload`.
```powershell
wsl --cd "C:\Users\Zero\Documents\Project\Tournament Organizer" DATABASE_URL=sqlite:///./mull2five_dev.db ./.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```
Le pagine, in un altro terminale (http://localhost:5173, inoltra `/api` alla 8000):
```powershell
cd frontend
npx vite
```
Il `.env` punta a un PostgreSQL su `localhost:5432` che è di un altro progetto:
per questo `DATABASE_URL` si scrive sempre a mano. Non aprire
`mull2five_dev.db` dal Python di Windows mentre l'API gira.

### Prima di dire che è fatto
```powershell
wsl --cd "C:\Users\Zero\Documents\Project\Tournament Organizer" ./.venv/bin/python -m pytest -q
```
```powershell
wsl --cd "C:\Users\Zero\Documents\Project\Tournament Organizer" ./.venv/bin/ruff check backend tests migrations scripts
```
```powershell
cd frontend
npm run lint
npm run test:run
npx vite build
```
I test anche su PostgreSQL, come in produzione e in CI (Docker acceso):
```powershell
docker run --rm -d --name m2f-test-pg -p 127.0.0.1:5441:5432 -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=mull2five_test postgres:16-alpine
```
```powershell
wsl --cd "C:\Users\Zero\Documents\Project\Tournament Organizer" DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5441/mull2five_test ./.venv/bin/python -m pytest -q
```
```powershell
docker stop m2f-test-pg
```
I test end-to-end avviano da soli API e pagine. Se la 5173 è occupata, si usa
un'altra porta:
```powershell
cd frontend
$env:E2E_PORT = "5180"
npx playwright test --reporter=line
```

### Fermare un pytest rimasto appeso
Chiudere il terminale di Windows **non** ferma il pytest dentro WSL:
```powershell
wsl pkill -f pytest
```
Mai modificare file mentre pytest gira.

---

## 13. Le regole che hanno già fatto danni

- **Non pushare su `main` senza volerlo**: parte il deploy sul sito vero. Dal
  24/11/2026 aspetta la CI verde, ma la CI non vede tutto.
- **In produzione gira l'ultimo commit pubblicato**, non quello che hai in locale.
- **Mai `ALTER TABLE` a mano**: una revisione Alembic.
- **Mai committare** `reports/`, `*.db*`, `.env`, dump o dati personali: il
  repository è pubblico.
- **Sullo staging**: `DATABASE_URL` sempre il progetto Supabase **separato**,
  chiavi Stripe/PayPal **di test**, `SMTP_*` **vuote**.
- **`/assets/` è in cache per un anno**: lì solo i file con l'hash che crea Vite.
- Il resto delle trappole, con la storia di ognuna: [`storia.md`](storia.md), "Trappole che
  sono già costate tempo".
