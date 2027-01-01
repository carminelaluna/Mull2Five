# Per il legale

Quello che va fatto vedere a un legale prima di aprire Mull2Five ai negozi, in
un incontro solo. Ogni punto dice cosa c'è oggi e cosa gli chiediamo. Lo stato
si segue in `TODO.md`, "Da monitorare".

## 1. Privacy, termini e cookie

Le pagine pubblicate (`frontend/privacy.html`, `termini.html`, `cookie.html`, e
`elimina-account.html`, che Google Play vuole) sono **bozze scritte da noi**. Da rivedere per intero.

- **Titolare**: mancano nome, indirizzo, email e partita IVA. Si mettono nei
  valori `LEGAL_NAME`, `LEGAL_ADDRESS`, `LEGAL_EMAIL`, `LEGAL_VAT_ID` su Render
  (`core/config.py`); finché sono vuoti le pagine dicono "[titolare da
  completare]".
- **Fornitori fuori dall'UE**: l'informativa nomina Render, Supabase, Firebase
  Cloud Messaging (dal 01/12/2026), Google per l'accesso, Stripe e PayPal.
  Chiedere se i trasferimenti sono descritti bene.
- **La posizione per "vicino a me"**: il sito e l'app chiedono la posizione
  approssimativa per ordinare i tornei per distanza. Non è salvata, ma
  l'informativa non la nomina ancora, e le coordinate passano nell'indirizzo
  della ricerca (quindi nei log del server). Chiedere come dichiararla.
- **I profili dei minori**: un genitore crea e gestisce il profilo del figlio
  (iscrizioni, pagamenti, liste) dal proprio account; il minore non ha un
  account suo (`docs/pubblico.md`, "Le mie iscrizioni"). Chiedere se basta, e
  da che età serve altro.
- **Unione degli account con Google**: un'email verificata da Google uguale a
  quella di un account esistente diventa lo stesso account (`docs/storia.md`, "si
  entra anche con Google"). Chiedere se va scritto nei termini.

- **L'Elo personale**: un punteggio calcolato dai risultati, che vede solo il giocatore
  (`docs/storia.md`). Chiedere se basta dirlo nell'informativa o serve poterlo spegnere,
  e se si può mostrare per i minori: adesso ai loro profili non c'è.
- **Il file per EventLink**: nei tornei di Magic il negozio può caricare sul servizio di
  Wizards il nome degli iscritti e l'email Wizards che hanno scritto. L'informativa lo
  dice; chiedere se basta, e che ruolo ha Wizards, che ha sede fuori dall'UE.

## 2. Pagamenti

Oggi in produzione si paga solo al banco; l'online (Stripe e PayPal, con
Stripe Connect verso i negozi) è pronto ma spento, e si accende **dopo** il
legale (`docs/hosting.md`, "Pagamenti"). Dal 30/12/2026 con carta incassa il negozio,
sul suo conto Stripe: noi non teniamo soldi di altri, tratteniamo una percentuale. Così
è scritto nei termini, da rileggere. Chiedere:

- se basta dire nei termini che la quota è un contratto fra negozio e giocatore, e che
  rimborsi e contestazioni sono del negozio;
- come va detta la percentuale che tratteniamo (oggi 5%), e che accordo serve col negozio;
- cosa scrivere nei termini su annullamenti, rimborsi e lista d'attesa;
- coi **biglietti** (2027) il negozio può vendere con l'iscrizione anche una cena o un
  tappetino: chi risponde del cibo e degli oggetti, chi fa lo scontrino, e se la nostra
  percentuale può prendersi sull'intero biglietto. La riga nei termini è da rileggere.

## 3. Il nome e il marchio "Mull2Five"

**La situazione (01/12/2026).** Su TMview (EUIPO, ufficio tedesco DPMA, UIBM)
non risulta nessun marchio "Mull2Five". Esiste però una squadra competitiva di
Magic di Amburgo che si chiama "Mull to Five", anche "Mull2Five" o "M25", nata a
inizio 2026, con un'organizzazione su GitHub (`github.com/mull2five`) e un sito
(`mull2five.github.io`). Usano il nome da prima di noi, ma non l'hanno
registrato. Loro sono giocatori, noi una piattaforma per tornei in Italia.

**Le prove del nostro uso**: il nome compare nel repository dal 21/09/2026; il
sito è online su `mull2five.it` dal 23/11/2026; ci sono le fatture di
register.it e Render. Da conservare, con qualche schermata datata.

**Cosa chiediamo:**

1. Il deposito all'**UIBM** come marchio **denominativo** (solo la parola), nelle
   classi **41** (organizzazione di tornei e competizioni di giochi) e **42**
   (piattaforma software online), forse **9** (l'app). Le classi giuste le
   decide lui.
2. Se e quando estendere all'**EUIPO** entro i sei mesi di priorità, sapendo che
   la squadra tedesca potrebbe opporsi con il suo uso anteriore.
3. Se scrivere alla squadra di Amburgo, e cosa, dopo il deposito.
4. Se il nome "Magic: The Gathering" e la dicitura su Wizards of the Coast, che
   il sito già riporta, sono usati correttamente. Il sito non usa i loghi di
   Magic e non deve usarli.

**Quando**: il deposito va fatto al più tardi prima del primo di questi
momenti: la pubblicazione su Google Play, l'apertura ai negozi, qualunque spesa
in pubblicità. Da lì il nome gira, e cambiarlo costerebbe molto più del
deposito (circa 100 € per l'UIBM, più le classi in più).

## 4. Google Play

Lo sviluppatore è un account personale dichiarato "non commerciante". Chiedere
se, con pagamenti online accesi e negozi come clienti, va cambiato in
commerciante (dati pubblici sullo store, per il Digital Services Act).
