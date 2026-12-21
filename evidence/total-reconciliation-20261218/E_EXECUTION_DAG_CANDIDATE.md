# E-DAG1 — Prima sequenza deduplicata dopo SX30

Base codice `8e0814ad2b0eba6c7163de25e9c28dea3fe97648`. [Sequenza a unità e dipendenze esplicite](E_EXECUTION_DAG_CANDIDATE.csv). Perimetro approvato in anticipo secondo [decisione #88](E_OWNER_DECISION_20261220.md); non è rapporto finale o via libera prima della chiusura della #114. Le unità riusano il registro E, cui la vista è complementare. Ciascuna riga ha un proprietario di perimetro primario; legami trasversali non sono nuove PR. Gli indici non sono numeri GitHub futuri.

## Conto verificabile

| Categoria primaria | Base | Esterne previste | Condizionali opzionali | Non stimabili |
|---|---:|---:|---:|---:|
| COMUNE | 3 | 0 | 0 | 0 |
| SIMMER | 3 | 0 | 0 | 0 |
| CONTABILITA | 2 | 0 | 0 | 0 |
| MCP | 5 | 1 | 0 | 0 |
| WS_H24 | 4 | 1 | 0 | 0 |
| SIMULATORE | 1 | 0 | 0 | 0 |
| STRATEGIE | 3 | 0 | 0 | 0 |
| CERTIFICAZIONE | 2 | 4 | 0 | 0 |
| SX_BET | 3 | 2 | 0 | 0 |
| ESTERNA | 0 | 5 | 3 | 0 |
| KALSHI | 1 | 2 | 0 | 0 |
| POLYMARKET | 2 | 0 | 0 | 0 |
| OPZIONALE | 0 | 0 | 4 | 0 |
| DOCUMENTAZIONE | 1 | 0 | 0 | 0 |
| COMMERCIALE | 0 | 0 | 0 | 1 |
| Totale | 30 | 15 | 7 | 1 |

**45 PR pianificate distinte**: 30 BASE e 15 con condizioni esterne o autorizzazioni per il completamento. Le 7 condizionali rimangono distinte e fuori dal conteggio pianificato; COMM-89 non è stimabile. Il CSV contiene 53 voci, fino a 52 unità contando tutte le condizionali ed escludendo #89. Lo [snapshot #115](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/115#issuecomment-7908588076) riporta 26 integrate e 18 residue pianificate; non è un contatore in tempo reale.

### Priorità operativa Toronto del 21 dicembre 2026

Le posizioni storiche 01–49 e i relativi ID non cambiano. Le posizioni 50–52 identificano tre aggiunte, **non** il loro ordine di esecuzione rispetto al lavoro residuo: dopo la corrente unità già completata, la priorità autorizzata è **TOR-READ-RUNTIME → TOR-MCP-REMOTE-READ → TOR-REALTIME-RUNTIME**; riprendere le altre unità secondo il grafo e la disponibilità effettiva dei prerequisiti. Gli archi aggiunti ai gate precisano che la qualifica client di Toronto e il realtime non si deducono dalle fixture. U17 e U24 conservano i rispettivi criteri e non sono sostituiti.

- **TOR-READ-RUNTIME**: runtime locale STDIO isolato, sola lettura, uso facoltativo di una credenziale personale Toronto; [configurazione e verifiche](../../docs/SX_TORONTO_READ_RUNTIME.md).
- **TOR-MCP-REMOTE-READ**: superficie remota protetta di sola lettura; sottoporre l'architettura al proprietario prima di qualsiasi esposizione. Verificare i client separatamente.
- **TOR-REALTIME-RUNTIME**: connessione Toronto persistente, continuità, sincronizzazione e recupero; senza aggiornamenti osservabili non si certificano quote o liquidità realtime.

**U53 — TOR-OAUTH-BASIC-COMPAT**, aggiunta separata autorizzata il 21 dicembre: corregge soltanto la codifica `client_secret_basic` dell'introspezione HTTPS introdotta nel percorso Toronto #144, con regressioni offline. Per il profilo con ID risorsa URI, U53 è un prerequisito della prova client reale HRM-05/U17; non certifica ChatGPT, Claude o un issuer. La valutazione di capacità, ripristino e portabilità self-hosted resta nei requisiti esistenti #77, #98, U17 e M17; non è una seconda nuova PR autorizzata e non consente deploy o esposizione.

La pianificazione delle scritture Toronto (singole, maker/taker, RFQ, cancellazioni, settlement, riconciliazione e strategie) è separata: nessuna nuova unità di scrittura è contata o autorizzata con questo aggiornamento.

Ponte dal vecchio 25: mantenute 25 unità; aggiunte 7 unità SX core (incl. WS e qualifica), 1 attribuzione ledger, 2 strategie (backtest e runtime), 3 Kalshi (WS, Demo, risultati esatti), 1 ramo Polymarket WS→PAPER. Rispetto alle 39+5, aggiunti U-98-ADMIN e MC88-MANUAL come unità base, SIMMER-SETTINGS-WRITE e SIMMER-IMPORT-WRITE come unità condizionali. Nessuna eliminazione. Le unità cross-provider sono attribuite per categoria primaria: per leggere ad esempio **SX Bet** includere le 7 unità storiche della fase 1, le aggiunte 50–53 e i prerequisiti comuni; non sommare di nuovo MCP, WS e certificazione. Account/privacy/partner è condizionale e fuori dalla fase 1. Recupero tokenizzato resta ambito legacy; un eventuale nuovo percorso esecutivo non è stimabile senza contratti/supporto, condizioni e un mandato separato.

## Traguardi e prove minime

| Traguardo | Ultimo gate della proposta | Prova o condizione |
|---|---|---|
| Installazione VPS | 07 U-98-INSTALL | Distribuzioni target reali; portabilità non significa qualunque host non collaudato. |
| Collegamento ChatGPT, Claude, altri | 17 HRM-05 | Qualifica ogni superficie concretamente. ChatGPT Android non attestato; non impedisce certificazione server o Claude web. |
| Mercati SX Bet disponibili | 23 SX-MCP | SX-V3-READ copre le famiglie documentate; il certificato Toronto non può promettere tutti i mercati in ogni momento. |
| Aggiornamenti SX in tempo reale | 19 SX-V3-REALTIME; via MCP 23 SX-MCP | Connessione, book, freschezza, seed e recupero; test Toronto nel relativo gate. |
| Operazioni virtuali Toronto e singole | 24 SX-TORONTO-CERT | Permessi e prova virtuale autorizzati, nessun accesso mainnet. |
| Multiple Toronto via MCP | 22 SX-RFQ (binding isolato) + 23 SX-MCP (profilo base) → 24 SX-TORONTO-CERT (sottogate RFQ per ruolo) | Le singole non dipendono da 22; prima fixture e qualifica isolata, poi esposizione del solo ruolo qualificato; la creazione bettor non è attestata via API pubblica e non diventa promessa da una demo GUI. |
| Strategie configurabili | 13 R101; riproducibilità in 14 R101-BACKTEST | Definizioni configurabili, revisione e gestione separate dall'attivazione. |
| Strategie automatiche H24 | 15 R101-RUNTIME | Prove offline/recovery; per Toronto ulteriore 24; non sufficiente per abilitare azioni monetarie. |
| Toronto per ChatGPT/Claude, due livelli | 24 SX-TORONTO-CERT + HRM-05 per quel client | **Singole sul client**: solo subgate TOR-SINGLES e proof client per singole. **Toronto perimetro completo supportato sul client**: ciascuna capacità/ruolo applicabile deve risultare verificata sia lato server sia nello specifico client sullo SHA esatto. [Matrice](E_SX_TORONTO_CLIENT_CAPABILITY_ACCEPTANCE.csv). Il percorso RFQ bettor non attestato resta BLOCKED e non invalida il livello singole. |
| Simmer $SIM | 33 DEMO-SIM-RELEASE | 102-C su Piero Agent con nuova autorizzazione, e prova accettata per scope. Non dipende da Kalshi o Polymarket diretti. |
| Kalshi Demo | 36 R104-DEMO | Ambiente ufficiale segregato; nessun percorso tokenizzato richiesto. |
| Dutching esatti Kalshi | 37 R104-EXACT-DUTCH | Verifica mercati effettivi per ambiente/competizione; se non disponibili nessuna promessa di certificazione operativa. |
| Polymarket con simulatore | 39 POLY-WS-PAPER | Dati pubblici diretti e prova PAPER, nessun capitale o esecuzione reale. |

Il gate HARD-FINAL registra esiti per profilo senza trasformare un blocco esterno in un requisito di disponibilità per tutti. L’ordine proposto per i rami esterni è una preferenza, non una dipendenza del resto: HRM-05 o RFQ bloccati non fermano gli altri traguardi non dipendenti. La priorità SX non rende Simmer obbligatorio per SX e non rimuove nessun ramo storico.

**Da convalidare prima di consolidare il conto:** incrocio gap→PR per tutti i registri A–E, #101–#104/#113/#115, condizioni ufficiali effettive e revisione indipendente di completezza. Il grafo è stato controllato per ID unici, prerequisiti precedenti nel percorso e criterio compilato. Nessuna suite o prova autentica in questa tranche.

### Perimetri e prove da usare nel candidato corrente

I perimetri REST/WS/Demo non si sovrappongono: vedi [attribuzione primaria e casi #103/#113](E_PROVIDER_SCOPE_AND_ACCEPTANCE.md). Il CSV DAG e questa specifica prevalgono sulla bozza storica E_MASTER_PR_EXECUTION_PLAN.csv ai fini della nuova proposta. Corretto E-02 in attesa di revisione; restano gli archi per ruolo/client e il conto definitivo.

[Variazioni motivate rispetto al candidato 39 + 5](E_ASSIGNMENT_DELTA.md).

[Archi di accettazione Toronto per ruolo, Safe e client](E_SX_TORONTO_SUBGATE_DEPENDENCIES.csv): le prove manuali lato server non dipendono da RFQ o dalle strategie H24; nessun PASS transita da una superficie client all’altra.

## Delta REV6–REV7 rispetto a `0154855`

La revisione storica successiva a SX30 conservava 49 ID e posizioni (41 previste, 7 condizionali, #89 non contata) e 13 traguardi; le tre aggiunte del 21 dicembre sono trattate nella priorità sopra. Il grafo aggiunge due prerequisiti espliciti alla sola verifica trasversale `HARD-FINAL`: `U-98-HOST-RECOVERY` e `U-98-ADMIN`, già a monte in sequenza. Sono verifiche documentate dello scenario M17, non nuove unità né autorizzazioni: l’aggiornamento fra versioni supportate e il rollback si provano esplicitamente in U-98-HOST-RECOVERY. Le accettazioni M13/M14 passano dagli obiettivi generali a prove esplicite del mandato #113; `102-C` conserva il pre-gate operativo #111 B/C. Le letture client Toronto restano qualificabili senza una singola; le mutazioni mantengono prove per ruolo. Pubblicare il confronto finale al proprietario; qualunque effetto sostanziale sull’ordine/perimetro o sulle abilitazioni va sottoposto a decisione esplicita prima di applicarlo.
