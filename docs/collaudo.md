# Il collaudo

`.\m2f test` risponde a "posso pubblicare?". `.\m2f collaudo` risponde a "funziona tutto?": lancia
anche le prove lunghe, non si ferma al primo errore e scrive un report in `reports/`, che non finisce
su GitHub. Serve prima di un'apertura, dopo un lavoro grosso, o una volta ogni tanto.

```powershell
.\m2f collaudo            # tutto, circa 25 minuti
.\m2f collaudo -Veloce    # senza PostgreSQL
.\m2f collaudo -App       # anche i test dell'app Android
.\m2f collaudo -Online    # guarda anche staging e sito vero, in sola lettura
```

Usa database e porte suoi (8010 e 5181): può girare mentre il sito in locale è acceso, tranne le
prove della CI, che vogliono libera la 8000. Nessuna email parte e nessun sito esterno risponde.

## Cosa prova

**Il server** (`tests/`), su SQLite e PostgreSQL:

| File | Che domanda fa |
|---|---|
| `test_every_route.py` | Ogni rotta dell'API: chi non deve entrare resta fuori? L'elenco lo dà l'API: una rotta nuova è provata da subito, e se è pubblica va scritto lì |
| `test_hostile_input.py` | Ogni campo di ogni modulo con dentro la cosa sbagliata: il server dice di no, senza rompersi? È lento: gira solo col collaudo |
| `test_nothing_leaks.py` | Quello che è riservato resta fuori da ogni risposta? |
| `test_any_tournament.py` | Tornei giocati a caso, con la classifica rifatta da un secondo conto |
| `test_forgotten_routes.py` | Le rotte che nessun altro test chiamava |
| tutti gli altri | Una funzione alla volta, quelli di `m2f test` |

`tests/world.py` è il mondo su cui lavorano: un negozio, un rivale, un giocatore, un torneo per ogni
stato e almeno uno di ogni cosa.

**Il sito** (`frontend/suite/`), costruito come in produzione e aperto con Chromium:

| File | Che domanda fa |
|---|---|
| `pages.spec.js` | Ogni pagina, a sei larghezze: si apre senza errori, sta nello schermo, si legge? |
| `opened.spec.js` | Premuto ogni tipo di pulsante, quello che si apre sta nello schermo? Scritte e comandi stanno al loro posto in tedesco, su otto schermi, anche bassi? |
| `notifications.spec.js` | Ogni notifica si legge tutta, in ogni lingua? Porta a una pagina che esiste? Gli avvisi che compaiono in basso coprono qualcosa? |
| `languages.spec.js` | Nelle altre quattro lingue è rimasto dell'italiano? |
| `broken-network.spec.js` | Se la rete cade o il server si rompe, la pagina lo dice? |
| `hostile-names.spec.js` | Un nome con dentro del codice resta un nome? |
| `player-day.spec.js` | La giornata di un giocatore, coi pulsanti veri |
| `organizer-year.spec.js` | Le cose che un organizzatore fa ogni tanto |
| `monkey.spec.js` | Clic a caso, con un seme fisso: lo stesso giro si può rifare |

L'elenco delle pagine è in `suite/pages.js`: una pagina nuova che non c'è fa fallire una prova.
Le misure stanno in `suite/sizes.js`. Mentre `opened.spec.js` preme, niente si salva: il server
risponde di no, quindi le finestre che si aprono solo dopo un salvataggio non le vede.

## Quando qualcosa fallisce

Il report raggruppa per motivo: venti pagine con lo stesso difetto sono una riga sola. Le foto delle
schermate fallite stanno in `%TEMP%\m2f\collaudo\browser`. Per rifare una prova sola:

```powershell
cd frontend; npx playwright test -c playwright.suite.config.js -g "le mie liste"
```

Una prova del server che cade sul PC si rifà da sola, una volta: l'orologio di WSL ogni tanto torna
indietro di qualche secondo, e un token risulta scritto nel futuro. Se passa, il report la mette fra
quelle "passate solo la seconda volta": se è sempre la stessa, va guardata.

## Cosa non prova

Safari e Firefox, i telefoni veri, Stripe e PayPal veri, le email che arrivano davvero, il
back-office del sito online. Queste restano da provare a mano.
