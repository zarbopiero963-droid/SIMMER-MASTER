# SIMMER MASTER: istruzioni del repository

Segui la [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) e la sola PR di implementazione attiva; #2 conserva la cronologia e #87 le evidenze. Conta ogni capacità una volta; prova REST, SDK e MCP separatamente. Le certificazioni richiedono un registro nominativo con procedura, esito atteso e osservato, numero di chiamate, timestamp UTC, SHA esatto, CI, ricevute redatte, limiti effettivi del piano e revisione indipendente. Usa PASS, FAIL, BLOCKED, NOT_APPLICABLE o NOT_RUN; non promuovere prove parziali. Mantieni i [137 contratti](evidence/provider-coverage-20261209/MCP_137_QUALIFICATION.csv), le 88 operazioni REST, le 505 voci e i [24 gate](evidence/provider-coverage-20261209/HARD_REAL_24_QUALIFICATION.csv) distinti. Non pubblicare credenziali, identità private, payload account o dati di wallet; niente x402, costi, upgrade o ordini reali. LIVE OFF. Un esito commerciale deve essere documentato o osservato esplicitamente, non inferito da un diniego del gateway.

## Scelta della modalità

- Per le operazioni sensibili alla modalità, esigere la selezione esplicita. Nessun default del selettore: la scelta dell’operatore e l’autorizzazione sono separate. Non introdurre limiti operativi arbitrari nel parser; applicare i massimali scelti dall’operatore in configurazione fidata, senza ampliare i permessi del provider. `sim` è la sola modalità operativa autorizzata; `live` è un'intenzione riconoscibile ma non eseguibile. Niente alias impliciti, conversione di modalità, fallback su timeout, errore o dati mancanti.
- Due letture autenticate espressamente SIM, portafoglio e posizioni attive, usano solamente le GET con filtro SIM esatto e verifica d'identità. Il flag generale dell'agente non autorizza altri strumenti e non annulla queste due letture. Se il provider dichiara un ambito incompatibile, rifiutare la risposta, non sostituire i totali.
- Mantenere separati i controlli sulle scritture e sulle letture non esplicitamente qualificate. Non inoltrare alcun ordine LIVE; nessuna prova dispositiva senza l'isolamento effettivo della venue virtuale. Registrare casi negativi e prove autentiche separatamente con SHA, ricevuta e revisione.

## Semantica nativa Simmer

Applicare la [direttiva nativa e il registro delle decisioni](docs/SIM_NATIVE_ARCHITECTURE.md). Eliminare soltanto la ridondanza dimostrata sul contratto e sul percorso effettivo, conservando copertura funzionale, autenticazione, autorizzazioni, pausa, SIM/LIVE, integrità, journal, idempotenza e riconciliazione. Un preflight positivo, anteprima o HTTP 200 in lettura non certifica un ordine.

## Flussi di qualifica indipendenti

Sviluppo, regressioni OFFLINE e collaudi autentici SIM avanzano in parallelo quando le dipendenze lo permettono. Non attendere la fine delle 26 schede e non promuovere prove locali a HARD REAL. Per il SIM autentico scegliere dal catalogo mercati compatibili e variare importi virtuali, esiti e tagli nei limiti del provider e del saldo, senza ID, categorie o importi imposti dal motore. Continuare gli altri flussi se una prova autentica non è ammissibile; LIVE resta OFF.

Non chiudere il rilascio senza esecuzioni SIM autentiche tramite questo MCP e riconciliazione verificata. Registrare gli impedimenti in #87 e #88 senza promuovere le prove OFFLINE. Per il [criterio di rilascio](docs/SIM_CONFIGURATION_POLICY.md#criterio-di-rilascio-demo-sim-autentico) usare risultati del provider, non il successo di una lettura. Non modificare la pausa dell'account e mantenere LIVE OFF.

## Integrazione sequenziale

Una sola PR operativa delimitata alla volta, con CI e revisione indipendente sullo SHA esatto. Aprire la successiva solo dopo il merge; ricerca e test non conflittuali possono proseguire. Il DEMO autentico è un gate del rilascio finale, non di ogni merge di sviluppo. Registra evidenze, criteri e residui nella [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88).

Per la riconciliazione aritmetica BUY, confrontare con il budget autorizzato l’addebito netto comprensivo della commissione effettiva. Accettare il conteggio della transazione solo da un registro verificato e completo per l’intervallo richiesto.

Un grant di strategia SIM proviene dall’operatore e dal journal privato. Verificare finestra, revoca e perimetro al consumo atomico del tentativo. La corrispondenza del grant non modifica gli entitlement Simmer o la pausa.

Conservare il consumo cumulativo al claim anche dopo timeout. Non reinviare un ordine in base al solo esito del confronto automatico con lo storico.
# AGENTS.md — SIMMER MASTER

## Governance permanente — sviluppo sequenziale

Mandato del proprietario, 11 dicembre 2026. Fonte operativa: [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7604132327).

- Una sola PR operativa aperta alla volta, con perimetro delimitato, criteri di accettazione, test, revisione indipendente sullo SHA esatto e merge prima della successiva.
- Integrare la PR #87 alla prima occasione tecnicamente idonea; non accumulare tutte le 26 schede nella stessa PR. Registrare i residui in #88.
- Il DEMO autentico via MCP, con BUY/SELL virtuali, identificativi provider e riconciliazione di saldo, posizioni e registro, è requisito obbligatorio del rilascio finale, non di ogni singola PR. Se non completato in #87, è priorità della prima PR successiva.
- Non dichiarare PASS per prove non eseguite; nessun merge con regressioni o controlli di sicurezza falliti. Attività non conflittuali di ricerca e test possono procedere in parallelo.
- Conservare la governance in AGENTS.md, README, roadmap e manuale operativo anche sui rami di sviluppo e nelle future integrazioni sul ramo principale.
- Budget reale €0, LIVE OFF, solo $SIM autorizzati, nessuna modifica della pausa o dei permessi, nessuna interferenza FUTODDS. Rispettare le restrizioni effettive del provider.
