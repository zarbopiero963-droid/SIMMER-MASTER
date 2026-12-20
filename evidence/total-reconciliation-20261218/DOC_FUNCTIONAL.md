# DOC-FUNCTIONAL — verifica funzionale

**Checkpoint 20, non candidato al merge.** Base `8e0814ad2b0eba6c7163de25e9c28dea3fe97648`; continuità con #112, #88, #97 e #113 M01/M02. Nessuna modifica applicativa, di contratti ufficiali, credenziali o AGENTS.md. Nessuna scrittura SIM, DEMO o LIVE. FU-102-JD e MP-CORE restano non avviate.

## Evidenze e limiti

| Filone | Evidenza | Stato verificabile |
|---|---|---|
| Fonti Simmer | [Matrice funzionale](SIMMER_SOURCE_FUNCTIONAL_REVIEW.csv), note individuali e intervalli nel bundle | 92/92 lette integralmente, con note funzionali per fonte. Nessuna probe provider da parte dei revisori delle fonti. |
| OpenAPI | [Registro B](B_PROVIDER_OPERATIONS.csv) | 88 contratti indicizzati, 88 note di instradamento statico a diversa profondità, di cui [88 approfondimenti campo per campo](OPENAPI_FIELD_GAPS.md); 49 riferimenti candidati a chiamate dirette SDK 0.27.3 e 12 JavaScript native MCP 3.5.13 storico. Non sono indicatori di supporto runtime della release corrente. |
| MCP e CLI | [Traccia 131 elementi](MCP_FUNCTIONAL_TRACE.csv) | 97 gateway Python, 30 operazioni CLI Node, 1 HTTP fixture, 3 PAPER. Riferimenti candidati statici e dispatch. Tranche offline: Python 81 PASS/4 skip, Node 46 PASS. Nessuna frazione 131/131 di prove. |
| GitHub | [Decisioni aperte e 26 schede](DOC_FUNCTIONAL_GITHUB_AND_CARDS.md) | 12 issue aperte, 325 commenti delle issue e 399 elementi delle timeline PR nel perimetro rilevato. 724 URL distinti (include review/inline; non paragonabile a 674 commenti storici). 724 analisi semantiche, nessun residuo per estratto o solo acquisito nello snapshot corrente. 12/12 corpi delle issue aperte e 98 descrizioni PR lette; 4 PR senza descrizione. [Archivio PR](GITHUB_PR_BODY_REVIEW.md). Checkpoint 16: 737 URL verificati (332 issue + 405 PR), inclusi 13 aggiornamenti di avanzamento senza nuove decisioni; 724 resta lo snapshot precedente. |
| Documentazione interna | [Inventario](INTERNAL_DOCUMENTS.csv) e [perimetri M01/M02](M01_M02_PROVIDER_BOUNDARIES.md) | 240 documenti del progetto classificati staticamente, 94 provider/mirror e 6 template storici distinti; nessun duplicato byte per byte riscontrato. Solo i rilievi motivati contano come semantici: 58 confronti raggruppati nel registro semantico, non 58 file distinti. Copertura integrale ancora aperta. |
| Piano E | [DAG candidato](E_EXECUTION_DAG_CANDIDATE.md) | 41 candidate e 7 condizionali separate; 25 e 39 + 5 sono stime storiche. Conteggio da ricalcolare dopo le review e il [crosswalk V3/#88](V3_MASTER_CONTROL_REQUIREMENTS_CROSSWALK.md). Dopo merge, CI verde su `main` e rapporto con confronto a `0154855`, si procede una PR alla volta solo nel perimetro invariato già approvato. Le variazioni sostanziali richiedono un nuovo assenso. Si applica la [decisione del 20/12](E_OWNER_DECISION_20261220.md). |

## Chiamate offline per singolo strumento

[Registro delle 16 osservazioni](MCP_OFFLINE_OBSERVATIONS.csv): 7 strumenti distinti, 7 risposte fixture partial, 3 VALIDATION_ERROR, 3 POLICY_DENIED, 2 SCHEMA_MISMATCH da fixture malformate, 1 BLOCKED_PROVIDER_CONTRACT. Discovery locale: 15 tool nel profilo catalogo STDIO e 3 nella configurazione registry Streamable HTTP esercitata da harness STDIO (non trasporto HTTP autenticato). Il metodo di rete è sostituito da fixture; socket connect/connect_ex/getaddrinfo del processo sono negati. Nessun provider o scrittura.

## Difformità documentali che incidono sulle prove

- `SIM-DOC-26` vs `63`: `resolution_criteria` per catalogo, presunta presenza di default vs opt-in. Non attribuire null, assenza o provenienza per supposizione.
- `16`, `63`: storico 300/min vs 30/90/300; conflitti anche per context, positions, import e redemption. I massimi pubblicati non sono quota assegnata.
- `38`, `65`, `78`: stop-loss .50 vs .20; changelog 19 maggio conserva configurazioni esistenti. 15 minuti vs reazione WS: non desumere frequenza operativa. `34/35/81`: eventuale azione del wrapper briefing diversa dal metodo HTTP GET.
- `46`, `65`, `89`: fonte di prezzo del dry-run Polymarket e comportamento Kalshi divergenti per endpoint/versione; 0.25.2 Kalshi SDK blocca prima di quote/sign/submit. Nessun test di scrittura giustificato dalla parola dry-run. Changelog: cache idempotenza REST 24h e 503 fail-closed in casi documentati; non prova propagazione via SDK o diritto a retry.
- `59/62/63`: distinguere POST `/api/sdk/settings`, legacy PATCH settings citato in prosa, PATCH `/api/sdk/user/settings` e settings agente. Non interpretare alias come contratto testato.
- `67`: valore totale del portafoglio non equivale a spendibile; fonti e timestamp del P&L differiscono per venue.
- `50`: un GET può allocare un nonce. Non eseguire endpoint di bootstrap, briefing/context, test webhook, troubleshoot con modalità non accertata o strumenti che alterano stato. Segregare scope, trasporto e prova.
- `56/71/72/86/87/88`: enum skill documentali, diritti Free/Pro e strumenti nativi non intercambiabili; il World Cup è esplicitamente ritirato nonostante esempi persistenti. Il bridge Node non è un server MCP.
- `81`: `live=false` non è un guard universale; costruttore/SDK readonly non provano assenza di effetti. `83`: `ensure_can_trade` verifica Polymarket, non certifica readiness SIM.
- Bridge Node `universal.mjs:121–149`: enum, range, tipi e schema risposta non validati uniformemente dal dispatcher. `mcp:simmer_trade` è riferimento correlato, non un handler Node. `local:polymarket_stream_watch` muta la watchlist locale, escluso dalle chiamate read-only.

## Ripresa

Ampliare traccia statica di parametri/campi e limiti concretamente confermati, distinguere `NOT_RUN` da `BLOCKED`, continuare lettura delle timeline, aggiornare A–E e solo dopo la chiusura del perimetro eseguire revisione indipendente sullo SHA finale. Le prove autentiche precedenti (incl. #111 finestra A) restano valide solo nel loro perimetro.

### Tranche 4 · nuovi riscontri
- [Mappa di 19 capacità nominate dalla guida ufficiale](MCP_OFFICIAL_CAPABILITY_CROSSWALK.md): non è un censimento del pacchetto nativo installato. Le nove risposte negative delle prove offline erano attese; la lacuna di validazione uniforme del bridge CLI rimane statica.
- [Seconda verifica di sottosezioni dense](DENSE_SECTION_COVERAGE.md): ancore per cinque guide, non equivalente a prova capillare di tutte le 92 fonti.
- Il precedente minimo di 25 PR dopo #114 appartiene a questo snapshot storico: i nuovi scarti di questa tranche ricadono nelle schede già mappate, non giustificano da soli nuove PR.

### Tranche 5
- 21 nuovi confronti campo per campo: 12 identità/storico SIM e 9 skill/creator. Non confondere gli endpoint JWT aggregati con il client API-key, né il catalogo skill filtrato localmente con la query ufficiale. Nessuna chiamata autentica.
- [Indice navigabile delle sottosezioni](SIMMER_SECTION_INDEX.csv): intervalli e titoli estratti per 92 fonti; `INDEX_ONLY` non equivale a verifica manuale. [Guida Agents e Agent Support](DENSE_SECTION_COVERAGE.md) ora riconciliate con note per sezione; restano le sezioni non annotate.

### Tranche 6 · #104, wallet e vincolo di completamento
- [Disponibilità, custodia e attivazione](KALSHI_AND_WALLET_INDEPENDENCE.md): Kalshi diretto REST/WS/DEMO, via Simmer e tokenizzato distinti. Blocco documentato dei nuovi BUY Kalshi su Jupiter, non esteso a SELL/riscatto, Kalshi diretto o DEMO; nuova lettura pubblica del solo status produzione.
- +15 confronti OpenAPI su contesto, briefing, rischio, alert e webhook. +40 letture storiche e +8 aggiunte post-snapshot, tutte lette integralmente; verifica dell'intera cronologia repository ancora aperta.
- Direttiva storica 18/12/2026 11:52–11:53 CET (sul nuovo assenso post-merge, superata per il perimetro invariato dalla [decisione del 20/12](E_OWNER_DECISION_20261220.md)): nessuno sviluppo, modifica di configurazione o altra PR applicativa. La revisione indipendente sullo SHA finale deve verificare la **copertura** di tutti i mandati, non solo il contenuto presente. Nessuna evidenza documentale rinviata. Dopo merge, CI main e rapporto con roadmap e conteggio definitivo, fermarsi fino all'approvazione esplicita dell'owner.

### Tranche 7 · parità statica e dipendenze operative
- [Matrice delle dipendenze esterne e continuità](EXTERNAL_DEPENDENCIES_PROVIDER_CONTINUITY_MATRIX.md): l'avviso verificato al browser non nomina il fornitore in chiusura. Ruoli storici Polynode accertati separatamente, nessuna attribuzione del nuovo avviso né supposizione di cessazione dell'azienda. Aggiornamento Simmer atteso entro il 15 gennaio 2027, non una riapertura.
- [Confronti OpenAPI](OPENAPI_FIELD_GAPS.md): ultimo gruppo di 24 operazioni, 88/88 confronti documentali registrati, a profondità diversa nei campi senza schema tipizzato. La [crosswalk](OPENAPI_REVIEW_CROSSWALK.csv) copre gli ID ufficiali una volta ciascuno, non certifica parità runtime.
- +40 discussioni: 280/712 lette integralmente, 10 estratti, 422 acquisite non lette; l'audit generale resta aperto. Il piano E resta proposta incompleta e non autorizza alcuno sviluppo.

### Tranche 8 · letture e riconciliazione bidirezionale
- 107 nuove letture integrali, inclusi i 10 corpi prima analizzati per estratto e 6 aggiornamenti post-checkpoint. Restano 331 timeline PR nel ledger corrente e la verifica della scansione integrale.
- [Fonti 03–16 verificate](DENSE_SECTION_COVERAGE.md), con limiti di discorso/OAS/implementazione; aggiunta distinzione `resolved_at` / `resolves_at` e campi scartati da Fast Markets.
- [14 confronti sui documenti interni](INTERNAL_DOCUMENTATION_SEMANTIC_REVIEW.md), distinti da classificazione statica; resto del corpus non ancora verificato bidirezionalmente.
- [Rabby/USDC/Polygon](KALSHI_AND_WALLET_INDEPENDENCE.md): annotati Mesh / standard deposit / bridge pUSD e discrepanza dell'esempio sul contratto USDC. Nessun trasferimento.

### Tranche 9
- 139 nuove letture integrali, inclusa la nuova disposizione nella #114. Il residuo corrente è 195 timeline PR, separato dall'audit dei corpi e dei documenti.
- Fonti bundle 17–31 approfondite con confronto codice; altri 14 confronti bidirezionali interni. I tool expiring locali derivano da /positions, non supportano automaticamente la route ufficiale /positions/expiring.
- [Verifica conteggio e sequenza E](E_SEQUENCE_REVIEW.md): minimo proposto 25 = 15 tecniche + 5 certificazioni + 5 dipendenti dall'esterno, al netto delle opzioni. Sequenza esplicita di lavoro da verificare a fine audit, non autorizzata e non definitiva.

### Tranche 10 · completate le letture del ledger corrente
- 195 originali storici residui e 3 nuovi checkpoint letti e annotati: **724/724 URL** nello snapshot riconciliato, nessun ACQUIRED_ONLY. Non equivale alla copertura dell'intero repository: servono scansione conclusiva e controllo separato dei corpi PR/issue e decisioni collegate.
- [Fonti 32–65](DENSE_SECTION_COVERAGE.md) verificate con riferimenti di riga e differenze rilevanti. Distinguere GET che alloca un nonce, POST di test che invia callback, ed evento trade.executed che può indicare solo invio.
- Nessun gate operativo promosso, nessuna modifica al conteggio provvisorio; procedere con fonti 66–92, corpo delle PR, corrispondenza documenti↔codice e copertura HARD REAL prima dell'audit finale.

### Tranche 11–13 · perimetro e riqualifica dei gate

- [Fonti 01–92](DENSE_SECTION_COVERAGE.md): tutte con note di sezione; l'indice meccanico non è prova di completezza semantica per ogni intestazione.
- [Issue aperte](GITHUB_OPEN_ISSUE_BODIES_12.csv): 12/12 corpi originali analizzati separatamente dal ledger delle discussioni e dalle descrizioni PR. [Documenti interni](INTERNAL_DOCUMENTATION_SEMANTIC_REVIEW.md): confronti aggiuntivi su governance, sicurezza, collector e profili MCP, non ancora copertura totale.
- [Crosswalk HARD REAL](HARD_REAL_24_CURRENT_CANDIDATE_CROSSWALK.csv): riscontro 24/24 contro il registro originale del 9 dicembre, con stato, candidato e fonte. I 9 PASS, 2 BLOCKED e 13 NOT_RUN restano storici. Esito operativo sul main di riferimento: **24 NOT_RUN** in questo audit, non 24 FAIL. La crosswalk assegna il criterio di riqualifica e la scheda E per ciascun gate senza cambiare lo snapshot.
- HRM-11/13 e rilascio DEMO richiedono un mandato SIM_WRITE nuovo; la riqualifica di trasporto, installazione, recovery e raccolta dati non dipende tecnicamente da quel mandato. OpenClaw previsto come profilo facoltativo per l’architettura #113: l'eventuale variazione del criterio HRM-06 è decisione dell'owner, non un PASS implicito. SM-SAFE-SDK-INIT è un sottogate obbligatorio nei relativi profili, non un venticinquesimo HRM.
