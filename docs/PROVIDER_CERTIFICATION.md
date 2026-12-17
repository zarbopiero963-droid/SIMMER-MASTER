# Provider Certification — Simmer $SIM su Agent37

La suite certifica in modo progressivo SIMMER-MASTER sul provider Simmer, verificando direttamente tutto ciò che si può osservare dall'esterno. Al supporto restano solo le questioni non dimostrabili da fuori.

**Obiettivo:** SIM = FULLY OPERATIONAL · LIVE = HARD BLOCKED.

Codice: `tests/provider_certification/` · PR di riferimento: #99 (blocco LIVE + kill switch locale) · MASTER CONTROL: #88.

## 1. Modalità di esecuzione

| Modalità | Cosa fa | Dove gira | Credenziali |
| --- | --- | --- | --- |
| **A. OFFLINE** | Test di catalogo, guardie, client GET-only, runner READ_ONLY/SIM_WRITE su un provider simulato, integrazione con il vero percorso di scrittura del repository (provider simulato) | GitHub CI (`provider-certification-offline.yml`) e localmente | Nessuna |
| **B. READ_ONLY** | Solo GET autenticati: impostazioni, agente, portfolio, posizioni, storico | Manuale su Agent37 | `SIMMER_API_KEY` nell'ambiente |
| **C. SIM_WRITE** | Ordini virtuali $SIM tramite `SimOrders` + `ProviderSimPost` del repository | Manuale su Agent37, **solo dopo un'autorizzazione esplicita dell'owner** | `SIMMER_API_KEY` + file di autorizzazione dell'owner |

La CI esegue **solo** la modalità OFFLINE. I runner B e C rifiutano di partire se trovano marcatori di automazione (`CI`, `GITHUB_ACTIONS`, `BUILDKITE`, …): in quel caso escono con codice 2 e `AUTHENTIC_MODE_IN_AUTOMATION`, e la CI verifica proprio questo rifiuto.

## 2. Protezioni inderogabili (implementate in `safety.py`)

- `sdk_real_trading_enabled` letto da `GET /api/sdk/settings` deve essere **il booleano `false`**. Mancante, `null`, `0`, `"false"` o `true` interrompono la suite. Il controllo viene **ripetuto prima di ogni scrittura**.
- `GET /api/sdk/user/settings` non deve riportare un flag reale in conflitto.
- `GET /api/sdk/agents/me`:
  - l'`agent_id` deve coincidere con il pin;
  - `real_trading_enabled` deve essere booleano (vuol dire solo "claimed");
  - lo stato non deve essere `suspended` (Test Agent risulta sospeso, #88).
- Ogni scrittura passa dal percorso del repository: `venue: "sim"` fisso, nessun redirect, nessun retry, blocco LIVE di PR #99. Senza i controlli di PR #99 nel codice, tutti i casi SIM_WRITE risultano **BLOCKED**.
- **Nessun tentativo LIVE**, nemmeno per osservarne il rifiuto (C04-NV-01).
- Nessun deposito, upgrade, denaro reale, modifica delle impostazioni dell'account o cancellazione di ordini, posizioni o monitor esistenti. L'unica posizione toccata è quella aperta dal run.
- Il client GET-only (`provider.py`) non ha metodi diversi da GET:
  - origine fissa e path/query in allowlist chiusa, con `venue=sim` obbligatorio per portfolio, posizioni e storico;
  - nessun redirect, nessun retry, nessun proxy d'ambiente;
  - body limitato a 1 MiB;
  - una risposta non-200 non viene mai trattata come dato.
- Limiti della suite, sotto qualunque autorizzazione:
  - al massimo 3 BUY per run (default 1);
  - al massimo 10 $SIM per BUY;
  - almeno **125 s** tra due scritture (cooldown SIM 120 s, #88).
- Segreti: la chiave si legge solo da `SIMMER_API_KEY` e non viene mai stampata. Le evidenze sono redatte: chiave, `Bearer …`, indirizzi `0x…` e campi con key/secret/token/wallet/address vengono sostituiti. Directory 0700, file 0600, sempre **fuori dal repository** (il runner rifiuta una directory dentro il checkout).
- Qualunque anomalia ferma tutte le scritture successive. Un esito incerto (`AMBIGUOUS_COMMIT`, timeout) diventa **BLOCKED**: lo stato si riconcilia in sola lettura e non si ritenta mai.

## 3. Procedura su Agent37

Prerequisiti:
- un checkout del repository che contenga PR #99 per la modalità C;
- Python con il pacchetto installato (`pip install .`);
- la chiave nell'ambiente: `export SIMMER_API_KEY=…`, senza scriverla in file o comandi salvati.

**B. READ_ONLY**
```
PYTHONPATH=src:tests python -m provider_certification.run --mode read-only \
  --agent-id <ID Piero Agent> --out ~/simmer-certification/ro-<data>
```

**C. SIM_WRITE**: solo dopo l'autorizzazione dell'owner.
1. L'owner compila un file a partire da `docs/provider-certification/sim-write-authorization.example.json`:
   - un `run_id` nuovo;
   - agente, mercato SIM (UUID), lato e importo;
   - `max_buys`, una scadenza UTC breve e i casi autorizzati.
2. Il comando ripete il `run_id` come conferma:
```
PYTHONPATH=src:tests python -m provider_certification.run --mode sim-write \
  --agent-id <ID Piero Agent> --out ~/simmer-certification/sw-<run_id> \
  --authorization <file owner> --confirm-run-id <run_id>
```
Sequenza:
1. Gate di isolamento.
2. **SW-KILL-01**: switch locale del run HALTED, un ordine di strategia viene negato prima della rete (nessun BUY consumato).
3. **SW-LIFE-01**: BUY manuale con lo switch ancora HALTED (1 BUY); da qui si derivano SW-KILL-02 e SW-PAUSE-01.
4. **SW-IDEM-01**: stesso ordine ripetuto, nessun secondo POST.
5. **SW-LIFE-02**: vendita parziale.
6. **SW-LIFE-03**: chiusura, con il residuo registrato esattamente.
7. Riconciliazioni SW-RECON-01/02 e SW-FREE-01.

Lo switch del run è un file locale nella directory delle evidenze: certifica il meccanismo, non il file dello switch configurato in produzione.

## 4. Evidenze

`evidence.jsonl` (una riga per caso, append-only, fsync), `summary.json`, `REPORT.md`. Ogni riga riporta:
- identificativo, gruppo, modalità, requisito, interfaccia ed endpoint;
- esito (`PASS`, `FAIL`, `BLOCKED`, `NOT_VERIFIABLE`, `NOT_RUN`);
- nota ed evidenza tecnica redatta;
- stato iniziale e finale con il rispettivo SHA-256;
- l'eventuale identificativo della transazione SIM.

Come si correlano le scritture: il repository restituisce `receipt_ref = sha256("simmer-sim-trade:" + trade_id)`. La suite cerca nello storico `GET /api/sdk/trades?venue=sim&market_id=…` il trade nuovo con lo stesso ref: ne serve **esattamente uno** per scrittura.

Un caso non eseguito è `NOT_RUN`, uno non dimostrabile è `NOT_VERIFIABLE`: nessuno dei due è mai un PASS. Atomicità, idempotenza lato provider, persistenza H24 e contabilità completa non sono dichiarate certificate senza prova (vedi i casi `NV`).

## 5. Matrice dei test (generata da `catalog.py`)

### 1. Idempotenza e timeout recovery

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| C01-OFF-01 | OFFLINE | A timed-out or interrupted SIM write is never re-dispatched, also across processes | LOCAL — `journal claim` | Second dispatch refused; state AMBIGUOUS | Evidenza: `tests/test_sim_order_cross_process.py`, `tests/test_sim_provider_restart.py` |
| C01-OFF-02 | OFFLINE | An idempotency key bound to another instruction is refused | LOCAL — `SimOrders` | IDEMPOTENCY_CONFLICT / BLOCKED_AUTHORIZATION | Evidenza: `tests/pr06_sim_order_runtime_test.py`, `tests/test_sim_lifecycle.py` |
| SW-IDEM-01 | SIM_WRITE | Repeating the exact submitted order sends no second POST | REST via SimOrders/ProviderSimPost — `POST /api/sdk/trade (not sent)` | Local refusal (AMBIGUOUS_COMMIT); SIM trade history for the market unchanged | Richiede PR #99 |
| C01-NV-01 | NOT_VERIFIABLE | Provider-side de-duplication of a duplicate POST with the same idempotency_key | REST — `POST /api/sdk/trade` | - | Needs a raw duplicate POST outside the repository's guarded no-replay path; not built. Support cites idempotency_key but did not describe replay semantics (#88, 15/12). |
| C01-NV-02 | NOT_VERIFIABLE | Authentic recovery after a provider timeout | REST — `POST /api/sdk/trade` | - | A provider timeout cannot be induced safely. The procedure (no retry, reconcile via receipt_ref against GET /api/sdk/trades) is exercised by SW-RECON-01. |

### 2. Batch execution e atomicità

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| C02-OFF-01 | OFFLINE | Batch plan, preview and per-leg reconciliation; atomicity never asserted | LOCAL — `execution/batches.py` | Per-leg correlation, 'atomicity: not_asserted' | Evidenza: `tests/pr08_dutch_test.py`, `tests/pr09_orders_test.py` |
| C02-NV-01 | NOT_VERIFIABLE | Authentic SIM batch BUY and its atomicity | REST — `POST /api/sdk/trades/batch` | - | The repository has no provider batch write path (batches.py is preview/reconcile only). Needs a separate write PR; Support confirms batch BUY exists on Free but not its atomicity. |

### 3. SIM emergency kill switch

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| C03-OFF-01 | OFFLINE | Local kill switch: stops automations only, fail-closed, releasable | LOCAL — `execution/sim_kill_switch.py` | Matrix tests green | Evidenza: `tests/test_pr_a_sim_live_matrix.py`; Richiede PR #99 |
| SW-KILL-01 | SIM_WRITE | With the switch HALTED an automated (strategy-grant) order is denied before any network write | LOCAL + REST reads — `POST /api/sdk/trade (not sent)` | POLICY_DENIED/local_kill_switch; SIM trade history unchanged | Richiede PR #99 |
| SW-KILL-02 | SIM_WRITE | With the switch HALTED a manual SIM order still executes | REST via SimOrders — `POST /api/sdk/trade` | SW-LIFE-01 PASS while HALTED | Richiede PR #99; Derivato da SW-LIFE-01 |
| SW-PAUSE-01 | SIM_WRITE | SIM orders execute while the provider account is paused | REST via SimOrders — `POST /api/sdk/trade` | SW-LIFE-01 PASS with trading_paused=true | Richiede PR #99; Derivato da SW-LIFE-01; Only if the account is already paused: the suite never changes account settings. |
| C03-NV-01 | NOT_VERIFIABLE | Provider-side SIM SL/TP monitors stop on a local halt | REST — `/api/sdk/positions/{market_id}/monitor` | - | Support: provider SIM SL monitors keep running while paused; the local switch cannot stop them. Removing monitors is out of scope (no indiscriminate deletion). |

### 4. Isolamento SIM/REAL

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| RO-ISO-01 | READ_ONLY | sdk_real_trading_enabled is the boolean false | REST — `GET /api/sdk/settings` | value is False (exact type) |  |
| RO-ISO-02 | READ_ONLY | Account settings expose no conflicting real-money flag | REST — `GET /api/sdk/user/settings` | absent or False |  |
| RO-ISO-03 | READ_ONLY | The key belongs to the pinned, claimed, non-suspended agent | REST — `GET /api/sdk/agents/me` | agent_id == pin; real_trading_enabled bool (claimed); status not suspended |  |
| RO-ISO-04 | READ_ONLY | The repository's own write preflight admits this account | LOCAL + REST — `sim_order._verify_provider_sim_scope` | No exception | Richiede PR #99 |
| C04-OFF-01 | OFFLINE | Venue fixed to sim; LIVE profile rejected; preflight fail-closed | LOCAL — `sim_order, operating_mode` | Tests green | Evidenza: `tests/test_provider_sim_transport.py`, `tests/fast/test_operating_mode_boundary.py` |
| C04-NV-01 | NOT_VERIFIABLE | A real LIVE attempt is refused | - — `-` | - | Forbidden by policy: no LIVE attempt, not even to observe a refusal. |

### 5. MARKET e LIMIT orders

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| SW-LIFE-01 | SIM_WRITE | MARKET BUY by $SIM amount executes on venue sim | REST via SimOrders/ProviderSimPost — `POST /api/sdk/trade` | Receipt correlates to exactly one new 'buy' trade; SIM position increases | Richiede PR #99; BUY: 1 |
| C05-NV-01 | NOT_VERIFIABLE | LIMIT orders on SIM | REST — `POST /api/sdk/trade` | - | The documented trade schema has order_type (GTC/GTD/FOK/FAK) and price (docs_acquired/Trade.md), but their SIM semantics are undocumented and the repository write path sends only amount/shares market orders. DOCS_UNVERIFIED; needs a separate write PR. |

### 6. Cancellazione e race conditions

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| C06-OFF-01 | OFFLINE | Fixture order cancel/replace with revision fencing | LOCAL — `execution/orders.py` | Stale revision refused | Evidenza: `tests/pr09_orders_test.py` |
| C06-OFF-02 | OFFLINE | Concurrent duplicate submissions claim once | LOCAL — `journal` | One claim | Evidenza: `tests/test_sim_order_cross_process.py` |
| C06-NV-01 | NOT_VERIFIABLE | Authentic cancellation of an open SIM order | REST/MCP — `DELETE /api/sdk/orders/{order_id}` | - | Needs an open SIM order owned by the agent; observed SIM trades fill immediately and the repository has no cancel write path. No cancellation of existing orders. |

### 7. Stop-loss, take-profit e cashout

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| C07-OFF-01 | OFFLINE | Local risk monitors observe only and never send orders | LOCAL — `risk/monitors.py` | Tests green | Evidenza: `tests/pr10_risk_test.py` |
| SW-LIFE-02 | SIM_WRITE | Partial SELL (partial cashout) of the position opened by SW-LIFE-01 | REST via SimOrders/ProviderSimPost — `POST /api/sdk/trade` | One new 'sell' trade; position decreases by the sold shares | Richiede PR #99 |
| SW-LIFE-03 | SIM_WRITE | SELL of the remaining shares (full close) | REST via SimOrders/ProviderSimPost — `POST /api/sdk/trade` | One new 'sell' trade; residual shares recorded exactly (no dust selling) | Richiede PR #99 |
| C07-NV-01 | NOT_VERIFIABLE | Setting SL/TP on a SIM position | REST — `POST /api/sdk/positions/{market_id}/monitor` | - | Support (15/12): the manual monitor endpoint cannot set monitors on SIM positions. |

### 8. Accounting e reconciliation

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| C08-OFF-01 | OFFLINE | Ledger reconciliation oracle and managed accounting isolation | LOCAL — `settlement_sim, storage` | Tests green | Evidenza: `tests/test_sim_ledger_reconciliation_oracle.py`, `tests/r06_managed_accounting_test.py` |
| RO-RECON-01 | READ_ONLY | Every open SIM position has trades in the agent's SIM history | REST via PortfolioReads — `GET /api/sdk/positions, GET /api/sdk/trades` | Each position market appears in the bounded history scan, else reported (not inferred) |  |
| SW-RECON-01 | SIM_WRITE | Each write receipt correlates to exactly one provider trade | LOCAL + REST — `receipt_ref = sha256('simmer-sim-trade:'+trade_id)` | Exactly one match per write | Richiede PR #99; Derivato da SW-LIFE-01 |
| SW-RECON-02 | SIM_WRITE | SIM balance delta equals the cost/proceeds of the run's trades | REST — `GET /api/sdk/portfolio, GET /api/sdk/trades` | Exact equality -> PASS; otherwise numbers recorded as NOT_VERIFIABLE (sell 'cost' semantics undocumented) | Richiede PR #99; Derivato da SW-LIFE-03 |

### 9. REST/SDK/MCP parity

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| C09-OFF-01 | OFFLINE | SDK read adapter preserves the scoped contract | LOCAL — `adapters/sdk_read.py` | Tests green | Evidenza: `tests/pr03_sdk_read_test.py` |
| RO-PAR-01 | READ_ONLY | Repository portfolio projection equals the raw REST SIM bucket | REST raw vs PortfolioReads — `GET /api/sdk/portfolio?venue=sim` | balance, pnl, positions_count equal |  |
| RO-PAR-02 | READ_ONLY | Repository positions projection equals the raw REST rows | REST raw vs PortfolioReads — `GET /api/sdk/positions?venue=sim&status=active` | same (market, side, shares) set |  |
| RO-PAR-03 | READ_ONLY | Python SDK get_portfolio equals REST | SDK vs REST — `SimmerClient.get_portfolio` | equal SIM bucket | Runs only if simmer_sdk is installed on the runner; otherwise NOT_RUN. |
| C09-NV-01 | NOT_VERIFIABLE | Native simmer-mcp parity on Agent37 | MCP — `simmer-mcp 3.5.x` | - | External server, exercised through the Agent37 lease launcher (#88), outside this suite. |

### 10. Free-plan limits

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| RO-FREE-01 | READ_ONLY | Rate-limit headers observed on authenticated reads | REST — `all READ_ONLY GETs` | Headers recorded; no 429 during the run |  |
| RO-FREE-02 | READ_ONLY | Account trading limits are recorded as published | REST — `GET /api/sdk/settings` | sdk_max_trade_amount, sdk_daily_limit, sdk_daily_spent recorded raw | Whether these limits apply to $SIM is undocumented: recorded, not interpreted. |
| SW-FREE-01 | SIM_WRITE | The suite respects the 120 s SIM cooldown and its BUY budget | LOCAL — `Pacer, BuyBudget` | No 429; BUYs used <= authorized maximum | Richiede PR #99; Derivato da SW-LIFE-03 |
| C10-NV-01 | NOT_VERIFIABLE | Provider refusal at the 51st BUY or inside the cooldown | REST — `POST /api/sdk/trade` | - | Not provoked: it would consume the daily BUY allowance. Limits recorded from Support (#88). |

### 11. Crash recovery e continuità H24

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| C11-OFF-01 | OFFLINE | Restart without replay; worker continuity | LOCAL — `journal, ops worker` | Tests green | Evidenza: `tests/test_sim_provider_restart.py`, `tests/hard/test_pr17_worker.py` |
| C11-NV-01 | NOT_VERIFIABLE | H24 continuity on Agent37 | Agent37 — `-` | - | Needs a long-running observation window, not a single certification run. |

### 12. Storico, esportazione e paginazione

| ID | Modalità | Requisito | Interfaccia / endpoint | Atteso | Note |
| --- | --- | --- | --- | --- | --- |
| RO-HIST-01 | READ_ONLY | History contains only the pinned agent's SIM trades | REST via PortfolioReads — `GET /api/sdk/trades?venue=sim&agent_id=pin` | venue sim, agent pin, unique ids |  |
| RO-HIST-02 | READ_ONLY | Pagination is consistent (no duplicates or gaps between pages) | REST via PortfolioReads — `GET /api/sdk/trades limit/offset` | pages(2)+pages(2) == page(4) when the history is stable during the read |  |
| RO-HIST-03 | READ_ONLY | A history timeout answers 504 (Support fix of 10/12) | REST — `GET /api/sdk/trades` | Recorded only if observed | Not provoked; PASS only if a 504 is actually observed. |
| C12-OFF-01 | OFFLINE | Trade history cursor, window and scope validation | LOCAL — `portfolio.py` | Tests green | Evidenza: `tests/pr07_portfolio_runtime_test.py` |

Totale casi: 46 — NOT_VERIFIABLE 11, OFFLINE 12, READ_ONLY 13, SIM_WRITE 10

## 6. Fuori perimetro e decisioni per l'owner

Questi punti richiederebbero nuove scritture e quindi PR separate:
- un percorso di scrittura batch;
- ordini LIMIT su SIM;
- la cancellazione di ordini;
- la deduplicazione lato provider con un POST duplicato.

La suite non li costruisce di propria iniziativa. I limiti Free (50 BUY al giorno, cooldown di 120 s) non vengono mai provocati.
