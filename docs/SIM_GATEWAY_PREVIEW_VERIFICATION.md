# SIM gateway authorization and account preview

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Baseline: `main` at `5dcfd508e595b00db20ba1e5d8a0783732cf2298`.

- The Python STDIO provider profile checks its local SIM intent or strategy-grant binding before starting provider preflight or registering tools. This is existing local order authorization, not a second account pause. HTTP and mismatched identity remain excluded; the SIM wire remains fixed to `venue: "sim"`.
- The Android bridge operation `local:account_pause_preview` only reads current settings. It cannot supply a mutation transport and reports `patch_attempted: false`, `provider_http_status: null`, and `execution_authorized: false`. There is no new PATCH route.
- The standalone transport helper retains the current branch's contract. The tests cover the explicit booleans and the existing default. An omitted value is not a suitable operator input for an account change.
- Offline fixtures separate local authorization denial from an observed provider response, and verify that account flags cannot turn the explicit SIM order wire into a LIVE order, or retry a refusal. These are not authentic order certification.

## Piero Agent: authentic read-only observation

2026-12-13 00:23:11 UTC: the provider returned `trading_paused=true` and `sdk_real_trading_enabled=false`. The SIM portfolio was readable with 10,000 virtual units and no open SIM positions. This read does not certify write entitlement.

The [official settings reference](https://docs.simmer.markets/api/overview#settings) describes the active switch as pausing all trading and does not document a SIM exception there. The previously observed HTTP 400 concerned the account resume PATCH, not a SIM order. For this run, BUY, receipt, follow-up position, SELL and end-to-end reconciliation were **not run**: no trade request or settings mutation was submitted. No QA-agent outcome was substituted.

## 2026-12-13: evidence levels and receipt reconciliation

The read-only observation above predates a separate
[authentic REST SIM BUY/SELL](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7663077864).
The later run observed both trades in authenticated SIM history while the
account pause remained active. That is evidence for the tested Piero Agent
and REST contract, not for unpausing, all agents, or native MCP/SDK writes.

| Operation / contract | Qualification | Implementation and evidence |
| --- | --- | --- |
| [POST /api/sdk/trade](https://docs.simmer.markets/api-reference/sdk-trade/trade), explicit SIM | Authentic REST BUY/SELL observed; full reconciliation open | The native REST adapter accepts a safe receipt reference as **pending** when the successful reply omits scope echoes. Present contradictory or null echoes are rejected. No filled quantity, execution price, or confirmation is exposed from this path. |
| Authenticated REST SIM history, bounded by market and time | Authentic pair observed; matching logic exercised offline | Checks the scoped identity, receipt hash, action and side. A truncated page is incomplete even if it contains the expected reference. No match or mismatch permits order replay. |
| SIM portfolio and positions (REST / SDK / MCP) | Authentic read checks; not write parity | [Read parity and residual](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7663154737). The receipt records a small nonzero residue; the provider's portfolio rounds the displayed balance. Exact balance, fees, dust threshold and full settlement remain unqualified. |
| SDK and official MCP SIM writes | Not certified | No native write parity implied by REST receipts or by tests of SIMMER MASTER's own STDIO gateway. |
| LIVE read-only | Separate qualification | No reuse of SIM results as evidence of LIVE read coverage. |
| LIVE execution isolated without real funds | No authentic LIVE execution | Fixture safety checks do not certify real-money execution. LIVE remains OFF. |

The tests use synthetic IDs and no real credentials. They exercise the
provider-shaped BUY and SELL through the STDIO entry point, explicit scope
contradictions, incomplete history and no replay after consuming a durable
attempt. Test classes: `test_provider_sim_transport`,
`test_sim_provider_mcp_gate` and `test_sim_provider_restart`.

## Schede monetarie per operazione

Questa tranche qualifica **12 righe** del [registro esistente](../FULL_COVERAGE_MATRIX.csv), non 12 certificazioni. Le colonne del registro conservano il contratto, i puntatori a parametri e schemi e i gate di rilascio. Gli esiti sotto si riferiscono soltanto al campione e alla superficie indicati. Riferimenti fissati: [OpenAPI documentata](https://docs.simmer.markets/openapi.json), SHA-256 `ae38aedafd82c48578d210b003bdbb3fc04c2a8b63bdf7716247e03d533bb4c1`; [SDK 0.27.3](https://pypi.org/project/simmer-sdk/0.27.3/), sdist SHA-256 `28890f7244afed4444f98fe05822924d00483b0d1a91591953334305bbaefdf0`; [indice MCP 3.5.13](SIMMER_OFFICIAL_MCP_3_5_13.json), upstream `fe049c2a6318bac4bbe36265cf4d05936d0d3c25`. Non si tratta di una ricerca di nuovi endpoint in produzione.

- **A =** [esecuzioni REST virtuali](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7663077864). **B =** [letture e riconciliazione parziale](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7663154737). Le esecuzioni A sono una prova diretta dell'API ufficiale, non di una build del gateway.
- **C =** [fix receipt `0bd1eedc`](https://github.com/zarbopiero963-droid/SIMMER-MASTER/commit/0bd1eedc6d16d922d2d64afc59fbb06f77ed55ef), [CI 49051932286](https://github.com/zarbopiero963-droid/SIMMER-MASTER/actions/runs/49051932286) e [revisione indipendente 49/49 offline](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7663734153). C non è un esito del provider.
- Nelle schede, **PASS campione** non chiude il contratto a livello integrale: autorizzazioni, limiti, rami d'errore e paginazione non osservati restano **NOT_RUN**. **DEMO** indica server SIM autentico; **LIVE lettura** non implica scritture; **LIVE isolato** indica solo test locali di rifiuto/separazione, non di esecuzione monetaria; **PAPER** è locale e non eredita PASS DEMO.

| ID del registro | Contratto e implementazione | Prova, esito e limite |
| --- | --- | --- |
| `REST-POST/api/sdk/trade` | `SDKTradeRequest`: schema richiede mercato e lato; il gateway fissa anche azione, venue SIM, `dry_run`, chiave e campo monetario appropriato. `execution/sim_order.py` / `settlement_sim.py`. | A: BUY/SELL **PASS campione DEMO**; cashout totale, saldo esatto, fee effettiva e idempotenza server aperti. C: `test_provider_sim_transport`, `test_sim_provider_restart`, `test_sim_provider_mcp_gate` **PASS offline**; no replay, risposte incomplete in attesa, nessuna deduzione di fill. LIVE isolato: rifiuto venue sbagliata, nessun invio monetario. |
| `REST-POST/api/sdk/trades/batch` | `SDKBatchTradeRequest`: lista obbligatoria; ogni gamba dichiara `market_id,side,amount`; niente ID gamba o chiave documentati nello schema. `venue,dry_run,atomic,max_slippage` non garantiscono disponibilità Free o recupero. Non delegato. | **BLOCKED_PROVIDER_CONTRACT** per parità col journal: correlazione non attestata, nessuna assunzione di atomicità o reinvio. Batch DEMO **NOT_RUN**; fixture di dutching non equivalenti. |
| `REST-GET/api/sdk/trades` | `venue,limit,offset,agent_id,market_id,since,until,include_failed`; `PortfolioReads.trades` valida scope, mercato, finestre e pagine prima della correlazione. | B: coppia storica SIM **PASS campione**. C: `test_sim_provider_mcp_gate` copre pagina incompleta e trade concorrenti; `pr07_portfolio_runtime_test` copre paginazione e scope offline. LIVE lettura: verifica post-ciclo limitata al mercato, non allo storico intero. |
| `REST-GET/api/sdk/portfolio` | Filtro `venue`; proiezione `PortfolioReads.portfolio` rifiuta totali legacy o non attribuibili. | B: saldo e P&L esposti **PASS campione SIM**; saldo contabile completo non osservato. LIVE lettura: verifiche limitate a Polymarket/Kalshi post-ciclo. `pr07_portfolio_runtime_test`: bucket e fixture negative. |
| `REST-GET/api/sdk/positions` | `source,venue,status`; `PortfolioReads.positions` usa scope SIM e filtri espliciti. | A/B: apertura osservata e nessuna riga attiva finale; **PASS campione** letture, non prova di azzeramento quote o semantica contatore. LIVE lettura post-ciclo limitata. `pr07_portfolio_runtime_test`: scope e normalizzazione offline. |
| `SDK-simmer_sdk/client.py:SimmerClient.trade` | SDK 0.27.3, `client.py:2733–3228`: non offre `idempotency_key` nella firma o nel payload; non sostituisce la singola scrittura REST già qualificata. | **BLOCKED_PROVIDER_CONTRACT** per sostituzione; scrittura SDK DEMO **NOT_RUN**. SDK PAPER (`live=False`) distinto; nessun PASS da prove REST o STDIO. |
| `SDK-simmer_sdk/client.py:SimmerClient.get_trades` | `client.py:4277–4398`; `venue` ha default `all`: testato con SIM esplicito, non con default. | B: **PASS campione** per gli stessi due record, lato e venue; nessuna attestazione di ogni cursore, filtro o errore. |
| `SDK-simmer_sdk/client.py:SimmerClient.get_portfolio` | `client.py:4464–4502`; `venue` esplicito nel ramo remoto. | B: **PASS campione** per saldo/P&L esposti in SIM, non per precisione interna; `pr07_portfolio_runtime_test` per route SDK/REST su fixture. |
| `SDK-simmer_sdk/client.py:SimmerClient.get_positions` | `client.py:3555–3634`; `live=False` usa il registro PAPER locale; qualifica remota con trasporto bloccato a un solo GET SIM. | B: **PASS campione SIM remoto** per lista attiva vuota post-ciclo. Non certifica la posizione non vuota, il filtro `source` o ordini SDK. |
| `MCP-simmer_trade` | [Strumento ufficiale](SIMMER_OFFICIAL_MCP_3_5_13.json), distinto da `sm_sim_order`; non inoltra `idempotency_key`. | **BLOCKED_PROVIDER_CONTRACT** come rimpiazzo del journal; `audit/native-sim-trade-fixture.test.mjs` è offline. DEMO nativa MCP **NOT_RUN**: non trasferire A o C. |
| `MCP-get_portfolio` | [Strumento ufficiale](SIMMER_OFFICIAL_MCP_3_5_13.json) senza filtro venue; la proiezione SIM è responsabilità del lettore, non prova di feed nativo SIM-only. | B: **PASS campione** sul saldo SIM esposto; nessuna copertura automatica dei bucket reali o delle autorizzazioni di scrittura. |
| `MCP-get_positions` | [Strumento ufficiale](SIMMER_OFFICIAL_MCP_3_5_13.json) con argomento venue, senza filtro status; l'adattatore del progetto mantiene la propria validazione SIM. | B: **PASS campione** lista attiva vuota post-ciclo; non prova una posizione non vuota o chiusura integrale. |

Verifica aggiuntiva offline sullo SHA C: dalle due ricevute già conservate
sono state riprodotte soltanto le forme dei campi, con identificativi sostituiti
e i numeri JSON alla precisione originale. Per entrambe il parser provider
restituisce solo il riferimento provvisorio; il parser rigoroso rifiuta i
campi di ambito mancanti. **2/2 forme**, rete bloccata. Questo non aggiunge una
nuova esecuzione DEMO e non prova l'accuratezza del saldo o delle commissioni.

## Errori e autorizzazioni della scrittura SIM

Casi qualificati **offline** per la scheda `REST-POST/api/sdk/trade`.
Il nome MCP sotto è quello del **gateway SIMMER MASTER**, non lo strumento
nativo Simmer. Nessun limite è stato provocato sul conto Free.

| Punto osservato | Fixture e numero di chiamate | Esito atteso e verificato |
| --- | --- | --- |
| GET del preflight a monte del journal | HTTP 403 o 429 sul primo GET delle impostazioni; un GET, zero POST | `BLOCKED_AUTHORIZATION` / `local_preflight`, senza stato HTTP di scrittura, senza hint di retry e senza claim. Il test non attribuisce al server un rifiuto dell'ordine. |
| POST già tentato | HTTP 403 oppure 429 (con header `Retry-After`); un singolo POST fittizio per BUY/SELL e scenario | `AMBIGUOUS_COMMIT`; a livello adapter `provider_response` con HTTP osservato. Il gateway STDIO riporta solo il codice HTTP, non body, header o consigli di retry. |
| POST già tentato | Timeout dopo il tentativo; un singolo POST fittizio per BUY/SELL | `AMBIGUOUS_COMMIT` senza inventare uno stato HTTP. Nessuna ricevuta o conferma dedotta. |
| Stesso intento dopo riavvio | Per entrambe le azioni e i tre errori, nuovo processo riapre lo stesso journal; zero POST aggiuntivi | Stesso intento ancora ambiguo, chiave riusata con quantità diversa in conflitto. Nessuna pretesa di idempotenza osservata lato server. |

Test: `test_provider_sim_transport` (preflight), `test_sim_provider_restart`
(sei sottocasi su processi separati), `test_sim_provider_mcp_gate` (STDIO,
status e assenza di suggerimento di retry). I test di lettura possono
trattare un 429 diversamente: un'attesa su una GET non è un permesso di
ripetere una scrittura. Gli errori autentici di scrittura, le quote Free
effettive e la parità delle scritture SDK/MCP restano **NOT_RUN**.

## Conteggio e pagine vuote nello storico SIM

Scheda `REST-GET/api/sdk/trades`, prova **offline** con trasporto fittizio.
Se una pagina non contiene righe e `total_count` supera l'offset richiesto,
`PortfolioReads.trades` restituisce `unverified`, mantiene `truncated=true`
e non inventa un cursore. Il gateway `sm_get_trades` via MCP STDIO restituisce
`partial` e `complete=false`; una pagina vuota al termine resta
`empty_documented`. Si verifica anche il rifiuto di un conteggio non
intero, negativo o inferiore a offset più righe ricevute quando non vuote.
La correlazione con una ricevuta continua a richiedere una pagina non
troncata; nessun esito nuovo sul server e nessuna garanzia di uno snapshot
stabile attraverso pagine successive. Suite: `pr07_portfolio_runtime_test`
e `test_sim_provider_mcp_gate`.

## Commissioni e residuo dopo una vendita

Prove **offline** per `REST-POST/api/sdk/trade`, `REST-GET/api/sdk/trades` e
`REST-GET/api/sdk/positions`. Una quantità SELL correlata e un delta coerente
possono accompagnarsi a un residuo positivo, anche minimo: non sono prova di
cashout totale. Solo la posizione esplicitamente a zero nella rilettura può
essere descritta come tale, e solo a delta coerente. Una riga assente, un delta
incoerente o la quantità mancante non confermano la chiusura. Il gateway
distingue l'osservazione non confrontabile da una discrepanza osservata.

Il test inietta `fee_rate_bps: 0` nello storico, ma senza un addebito commissione
osservato, né semantica lorda/netta attestata per `cost`: il confronto della
cassa resta indeterminato. La prova del SELL non cambia stato del journal.
Questo non certifica il saldo contabile, il P&L, una soglia dust del provider
né il cashout integrale del ciclo DEMO già registrato.

## Dutching e contabilità non atomica

Qualifica **offline** collegata alla scheda `REST-POST/api/sdk/trades/batch`:
il controllo locale delle gambe del dutching rifiuta riferimenti duplicati,
valuta diversa da SIM, quote di budget non intere in centesimi e una somma
delle poste diversa dal piano. Prima, una gamba duplicata poteva sovrascrivere
silenziosamente la prima durante la lettura del piano. Le osservazioni
sintetiche restano per singola gamba: parziale, annullata, eseguita o ignota.
Nessuno stato certifica un saldo di gruppo, né una commissione non osservata.

`pr08_dutch_test` ricontrolla anche `sm_sim_dutch_order` via STDIO: solo preview.
`pr09_orders_test` conserva la prova separata di riapertura del journal con
gambe miste, senza reinvio o compensazione. Il batch nativo resta non
delegato: queste fixture non attestano né correlazione/idempotenza del
provider né atomicità sul piano Free.
