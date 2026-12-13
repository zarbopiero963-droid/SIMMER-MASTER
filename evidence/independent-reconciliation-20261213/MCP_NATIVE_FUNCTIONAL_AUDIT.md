## Addendum — collaudo funzionale nativo MCP Agent37, 13/12/2026 14:34 CET

### Endpoint, versione e handshake

- Istanza Agent37 autorizzata `d11aw1y8t6`; lease read-only valida fino a `2026-12-14T11:51:21.278Z` (12:51 CET). Il servizio MCP non espone un endpoint HTTP pubblico: il trasporto effettivo è **STDIO locale**, avviato tramite il launcher autorizzato `/home/node/simmer-mcp-supervisor/lease.mjs`.
- Client: `@modelcontextprotocol/sdk` `Client` + `StdioClientTransport`; server ufficiale `simmer-mcp` 3.5.13; entrypoint SHA-256 `5864b42afbf7054a4c50b265a72214d4fb9fd8caaa2809520f275c22fd62f604`; digest dist SHA-256 `4d23a32c178d3e6c802feeca3f0c4b7355f63946b0377448ef7a6c1d1135bda1`. Protocol version `2025-11-25` (cross-check del launcher/documentazione registrato nel commento #88 7671642726).
- `initialize`: PASS, server/version coerenti. `tools/list`: PASS, 24/24 strumenti, 24 schemi input, nessun `nextCursor`; inventario completo. Il server non pubblica schemi output nativi. Riferimenti handshake/list: `733c5a6d-08f7-405e-8fcb-092b1b1fff22`, inventario `b3da3cf6-3b52-46cf-844e-d47bd7fdeb89`.
- È una vera chiamata MCP: il launcher crea il client MCP e invoca `connect` e `callTool` su STDIO. Non è un client REST sostitutivo. Il server ufficiale usa REST come backend provider, come previsto dal suo contratto. Eccezione da dichiarare: per `get_portfolio`, il supervisor intercetta la GET nativa non scoped e la inoltra al percorso fisso `GET /api/sdk/portfolio?venue=sim`; quindi la chiamata è MCP autentica ma non dimostra la semantica nativa non scoped del tool.

### Matrice 24 strumenti

Creato `MCP_NATIVE_TOOL_MATRIX.csv`, una riga per tool con disponibilità, invocabilità, risultato atteso/osservato, stato, scope, request_ref, SHA pacchetto, trasporto e prova. Esito della tranche: **10 PASS**, **1 FAIL**, **12 BLOCKED**, **1 NOT_RUN**. Non sono 24 certificazioni.

- Tre letture Piero SIM autentiche: `get_portfolio` (identità verificata, bucket SIM e saldo presenti, con rewrite scoped sopra descritto), `get_positions` (identità verificata, 0 posizioni), `simmer_get_markets` (5 mercati, venue SIM, nessuna quota eseguibile certificata).
- Due letture pubbliche: leaderboard PASS; browse **FAIL di conformità limite**: richiesti 5, restituiti 8 (`provider_limit_exceeded=true`). Un precedente riscontro indipendente aveva 13/5: anomalia provider riprodotta, non corretta dal launcher.
- Sei riferimenti documentali locali PASS (skill catalog/docs e quattro guide); nessun accesso account.
- 12 strumenti restanti eseguiti soltanto con fixture isolate: NATIVE_ERROR e blocco di rete/processo; nessun account access, nessuna esecuzione remota. Include trade, cancel, register, autoresearch, briefing/context, expiring positions, fleet e preflight. `troubleshoot_error`: fixture offline ha risposto, ma la chiamata diagnostica pubblica non è stata ripetuta in questa tranche; resta NOT_RUN qui (la precedente HTTP 200 pubblica è nel commento #88 7671936779).

### Errori, timeout, sessioni e recovery

- Fixture: 13/14 NATIVE_ERROR, 1/14 NATIVE_RESPONSE_OFFLINE; tutte con `account_accessed=false` e `remote_execution=false`. Gli HTTP/PROCESS riportati sono tentativi bloccati dal guard, non richieste provider eseguite.
- Sessione: ogni azione apre una sessione STDIO nuova. Dopo il lotto fixture, nuovo `tools/list` e nuovo `get_positions` sono riusciti con request_ref nuovi (`db66bc0d-0afc-46fa-a65f-a9cf2046bc3a`, `25beaa1b-e5a0-4fcb-8eff-76f6e8bd9e9e`): **fresh-session recovery PASS**. Recovery della stessa sessione dopo errore e timeout MCP nativo: NOT_RUN.
- Timeout provider nei test offline PR #96: PASS per `test_timeout_and_abrupt_exit_do_not_redispatch_in_new_process`, `test_auth_rate_limit_and_timeout_fence_both_sides_across_processes`, `test_concurrent_duplicate_and_timeout_cannot_retry`, `test_timeout_remains_consumed_and_cannot_repeat_after_restart`. Non equivale a timeout di trasporto MCP live.

### PR #96 e CI alla fonte

- #96 resta aperta, non merged, base main `5dcfd508e595b00db20ba1e5d8a0783732cf2298`, head `8bbe2df8a0a25425b5b749011d6b58517859c090`, 17 commit ahead / 0 behind, 35 file modificati. Nessun nuovo SHA dalla precedente revisione.
- GitHub Actions run `49107806271`, job `151060371943`, completed/success. Log alla fonte: Node **69/69 PASS, 0 fail, 0 skip**; Python **200 test, 2 skip**. Skip: letture SDK che richiedono SDK fissato; hook SDK che richiede verifica separata SDK 0.27.3. Le suite 36/1 citate in altra tranche sono una misura distinta e non vengono sommate.
- Il diff mantiene un rilievo già comunicato: `accountPause(..., previewOnly=false, authorized=true)` ha default permissivo; il test fixture chiama il helper con setter mock senza passare `authorized:true`. Il dispatcher pubblico `planAccountPause` resta preview-only e i test provano un solo GET/no PATCH. Il rischio è nel helper esportato, non prova di PATCH pubblico; hardening fail-closed ancora non presente nello SHA #96.
- Rerun locale FAST/HARD su SHA #96: NOT_RUN. Il checkout Agent37 disponibile non è il commit esatto (HEAD `e33609a3471047ff39118e86f6f0f5cd1bdae54f`); disco Agent37 al 95% con 414 MB liberi. Non clono né installo dipendenze su disco critico. CI GitHub è la prova per questo SHA; non dichiaro una mia esecuzione locale.

### Nove aree protette e funzionalità finanziarie

| Area | Stato corrente verificabile | Lacuna |
|---|---|---|
| SDK protetto (SDK 0.27.3) | PARTIAL / NOT_CERTIFIED | Guard/probe e test fixture presenti; due skip CI impediscono certificazione dell'hook/letture SDK reali. |
| MCP nativo | PARTIAL | 24 tool scoperti; 3 letture Piero SIM autentiche e 6 documenti locali; browse oltre limite; 12 tool solo fixture/blocked; nessuna prova ChatGPT nativa. |
| Cashout totale | PARTIAL | Check quantità offline; residuo/fee/payout provider e settlement integrale non qualificati. |
| Batch SIM | NOT_RUN autentico | Fixture e contratto non provano esecuzione multi-gamba; nessuna atomicità presunta. |
| Dutching | PARTIAL offline | Allocazione/test locali; nessuna prova di batch SIM autentico o ordini. |
| SL/TP | NOT_RUN | Nessun monitor esecutivo attivato o uscita SIM provata. |
| Strategie SIM | PARTIAL locale | Scheduler/intent ledger locale; non esegue ordini e non certifica strategie operative provider. |
| Idempotenza server | NOT_PROVEN | Journal locale e no-replay dopo esito ambiguo; idempotenza provider/server non dimostrata. |
| Contabilità integrale | PARTIAL | REST BUY/SELL autentici e history osservata in evidenze precedenti; saldo esatto, fee, dust e settlement completo restano aperti. |

### Riconciliazione semantica e indicatori

- Main resta unico riferimento: `5dcfd508e595b00db20ba1e5d8a0783732cf2298`. `CANONICAL_CAPABILITIES.csv` blob `33495916ea5d50ff936c384b12ade9bebecb8726`: 137 gruppi, 116 FUNCTIONAL_CANDIDATE, 16 SUPPORT_ONLY, 5 CONTROL_PLANE; tutti i campi legacy riportano `NON_IMPLEMENTATA_V3` / `NOT_RUN`, non sono una misura aggiornata del runtime V2/V3 integrato.
- `FULL_COVERAGE_MATRIX.csv` blob `69d443ad144342a50b3625cb5457fbdb163eabc1`: 545 record totali, 367 INVENTORY. La revisione automatica dei riferimenti segnala **44/137 gruppi** con più di un riferimento REST/SDK/MCP: sono una coda di equivalenza semantica, non altrettante nuove feature. Creato `SEMANTIC_GROUP_REVIEW_QUEUE.csv` con 137 righe, conteggi e refs per decidere composto vs atomico; nessun gruppo viene promosso o fuso automaticamente.
- Registro HARD REAL JSON blob `2266f024b4ee7b5865f472b4f9f90d6643bd84de`: 9/24 PASS; stati `{"PASS":9}`. Nessun nuovo gate HARD REAL viene promosso da queste prove MCP o dalla CI offline.
- Sette indicatori globali: tutti **NON DETERMINABILI** fino alla chiusura della revisione semantica, stato implementazione su SHA main, prova provider/SDK e deduplicazione gap. Non usare 137, 367, 24 tool o 33 tranche come denominatore di completamento. PR residue: 92 PR esistenti (89 merged, 2 chiuse senza merge, 1 aperta #96) non equivalgono a PR nuove residue; R01–R34 sono promosse via #95; #92 non appartiene alla catena main. Il numero di PR nuove resta ND.
- #88/26 schede e #89 commerciale restano separati. Nessuna modifica a main, nessun merge, nessun ordine/cancel/register/PATCH, nessun wallet/deposito/upgrade. LIVE OFF, Free, €0, FUTODDS intatto.
