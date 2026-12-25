# Roadmap attuale e prodotto finale — 25/12/2026

Richiesto dal proprietario il 25/12/2026. Descrive differenze: **non aggiunge unità,
non modifica la roadmap e non autorizza nulla**. LIVE OFF, MAINNET WRITE OFF, budget
reale €0. Stato delle unità: [audit delle 78](ROADMAP_AUDIT_78_20261225.md).

## 1. Risposta breve

La [roadmap approvata](E_EXECUTION_DAG_APPROVED.csv) termina con gli adattatori
Production **disabilitati**. La #98 originale chiede anche che l'amministratore
possa **attivare** il LIVE dal pannello o da MCP, senza modificare il codice. Nessuna
delle 78 unità ha oggi quell'attivazione fra i criteri di accettazione. Completare
le 78 unità non basta quindi per scommettere con denaro reale.

## 2. Cinque traguardi distinti

| Traguardo | Che cosa significa | Che cosa lo dimostra | Stato |
|---|---|---|---|
| **Roadmap attuale completata** | tutte le 78 unità chiuse sui loro criteri | revisione, CI e, dove richiesto, prova autentica per ciascuna | 42 integrate, 36 residue |
| **Completezza funzionale del software** | ogni funzione chiesta nelle issue esiste ed è collegata a un programma avviabile | un percorso completo eseguito, non test isolati | parziale: il motore non è ancora avviabile |
| **Certificazione PAPER H24** | 24 ore sulla VPS, dati pubblici autentici, denaro finto, client AI scollegati | soglie fissate prima, riavvii e disconnessioni provati, conti riconciliati | NOT_RUN |
| **Predisposizione Production disabilitata** | `LIVE-GUARD`, `EX`, `RC` e `WIRE` presenti ma non attivabili | prove offline, nessuno strumento esecutivo raggiungibile | da sviluppare |
| **Operatività reale** | ordini con denaro reale secondo le strategie del proprietario | non ottenibile da test, PAPER o Demo | fuori dalla roadmap attuale |

Un traguardo non implica il successivo.

## 3. Che cosa dicono le fonti sul LIVE

| Fonte | Testo |
|---|---|
| DAG, `LIVE-GUARD` | «Protezione produzione comune e disabilitata»; «Nessun send automatico» |
| DAG, `WIRE-SX` | «nessun tool esecutivo raggiungibile»; «mai chiavi o firme reali» |
| DAG, `QUAL-SX-R` | «attestazione finanziaria non autorizzata» |
| DAG, `HARD-FINAL` | «verifica WIRE disabilitati; nessuna QUAL reale obbligatoria» |
| #98, chiarimento del proprietario | «LIVE deve essere attivabile dall'amministratore con un flusso esplicito»; senza «una modifica/reinstallazione» |
| #98, profilo LIVE | «OFF per default»; abilitazione con «consenso esplicito e separato» |
| #101 | «Eventuale LIVE futuro richiede progetto e autorizzazione separati» |
| #113, M18 | «Qualsiasi attivazione richiede un mandato separato e l'effettiva idoneità» |
| `AGENTS.md`, §10 e §13 | progettare il flusso di attivazione è ammesso; resta OFF finché il proprietario non lo abilita |

Le fonti non si contraddicono: la #98 descrive la capacità finale, le altre fissano
quando e con quale consenso. Manca l'unità che le collega.

## 4. Requisiti mancanti rispetto al prodotto finale

### Già nella roadmap, da completare

| Requisito | Unità |
|---|---|
| motore con regole, budget, limiti e strategie simultanee | `Q4`, PR 1 |
| programma H24 con feed autentici e più provider | `Q4`, PR 2 |
| creazione, avvio, arresto e report da MCP | `Q4`, PR 3 |
| notifiche recapitate, aggiornamenti e servizio permanente | `PRODUCT-OPS` |
| installazione guidata da VPS pulita | `PRODUCT-SETUP` |
| uso da ChatGPT e Claude reali | `HRM-05`, `Q5` |
| contratti e riconciliazione Production offline | `LIVE-GUARD`, `EX`, `RC`, `WIRE` |

### Chiesti nelle issue, senza un criterio esplicito nel DAG

| Requisito | Fonte | Nota |
|---|---|---|
| attivazione LIVE da parte dell'amministratore | #98 | `U-98-ADMIN` e `WIRE` si fermano a LIVE OFF |
| esecuzione automatica reale delle strategie | obiettivo del proprietario | da definire: ordine per ordine oppure limiti firmati e revocabili |
| firma isolata degli ordini Production | #113, M18 | `WIRE` esclude chiavi e firme reali |
| certificazione con fondi reali | — | le unità `QUAL` la escludono |
| trailing stop e hedging in simulazione | #101, RB19 | requisiti originali ancora aperti: RB19 li assegna a `R1`/`T1`, integrate senza |

### Dipendono da altri

- funzioni non offerte dal provider: per esempio LIMIT nativo per Simmer SIM;
- idoneità legale e territoriale di ciascun servizio: da verificare prima di
  qualsiasi uso reale, senza aggirare restrizioni;
- termini, piani, quote e disponibilità dei provider.

## 5. Quattro capacità da non confondere

| Capacità | Che cosa comprende | Situazione |
|---|---|---|
| Protezioni di diniego | consensi, limiti, revoca, kill switch, rifiuto di dati vecchi o esiti ambigui | parziale; `LIVE-GUARD` |
| Contratti descrittivi | campi, precisione, commissioni e rifiuti previsti dal provider, senza invio | da completare; `EX` |
| Riconciliazione offline | confronto a posteriori di ordini, fill, commissioni e regolamento su casi noti | da completare; `RC` |
| Invio reale | firma e trasmissione di un ordine con denaro reale | assente, non autorizzato, fuori da questo documento |

Le prime tre non portano alla quarta. I criteri delle unità `WIRE` restano quelli del
DAG e restano aperti: questo documento non li riduce, non li assegna e non ne attesta
la realizzabilità completa.

## 6. Decisioni riservate al proprietario

Nessuna è urgente e nessuna ferma il lavoro in corso. Si propone di affrontarle dopo
la certificazione PAPER H24:

1. se inserire nella roadmap l'attivazione LIVE chiesta dalla #98;
2. con quali limiti, consensi e provider.

Trailing stop e hedging in simulazione non richiedono una nuova scelta: sono requisiti
originali e restano lacune da chiudere.
