# Regole per gli agenti

Valgono per chiunque scriva codice qui, insieme a `CLAUDE.md`, che lo richiama.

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
