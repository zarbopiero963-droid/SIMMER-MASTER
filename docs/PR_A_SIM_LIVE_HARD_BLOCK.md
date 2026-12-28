# PR-A — SIM pienamente operativo, blocco strutturale LIVE

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md). Il kill switch locale è invece in uso: per i comandi vedi [SX Bet Toronto, invio singolo](SX_TORONTO_SINGLE_SEND.md).

Obiettivo: **SIM resta completamente operativo, LIVE resta completamente impossibile.** Il kill switch SIM è locale, separato e controllabile; non è il blocco LIVE.

Fonte della semantica: risposta di Simmer Support del 15/12/2026, registrata nella MASTER CONTROL #88.
- `trading_paused` non blocca BUY/SELL SIM né le uscite automatiche SIM (SL); `ok_to_trade` dell'MCP non la legge.
- Il flag del denaro reale è `sdk_real_trading_enabled` su `GET /api/sdk/settings` e deve restare `false`.
- `real_trading_enabled` su `GET /api/sdk/agents/me` significa solo "agente claimed".
- `venue="sim"` è obbligatorio su ogni ordine.

## 1. Regressioni corrette

| Origine | Effetto su `main` 5dcfd508 | Correzione PR-A |
| --- | --- | --- |
| #93 (`sim_order.py`, merge su develop senza review con CI rossa) | Rimosso il controllo `sdk_real_trading_enabled is not False`: il preflight non rifiutava più un account con il denaro reale attivo | Ripristinato come blocco obbligatorio, fail-closed (§2) |
| #93 | Rimossi anche i controlli sulla pausa, senza test aggiornati (su `main` molti test falliscono offline: vedi §7 per i conteggi misurati e l'ambiente) | La pausa resta deliberatamente non bloccante per SIM, come confermato da Support; i test sono riscritti per dichiarare il nuovo comportamento |
| #94 (`account-pause.mjs`) | Helper con resume e setter pubblico; 2 test Node falliti | Ripristinata la versione pre-#94: solo pausa, anteprima, nessun resume |
| #95 (develop→main) | Merge con `ci/residual-r19-hard` rosso (`ModuleNotFoundError: hard`) | Nuovo workflow `sim-live-hard-block.yml`: suite completa con `-t tests` (pacchetti `hard`, `fast` importabili) |
| Assenza di CI su `main` | Nessun workflow su push/PR verso `main` | Il workflow gira su `push: main` e `pull_request: main` |

## 2. Blocco strutturale LIVE (`execution/sim_order.py`)

Il preflight `_read_sim_write_settings` legge, in quest'ordine e con trasporto senza retry, redirect né ambiente:
1. `GET /api/sdk/user/settings`: se il documento contiene `sdk_real_trading_enabled`, il valore deve essere `false`, altrimenti c'è un conflitto e l'ordine è rifiutato. `trading_paused` è ignorato.
2. `GET /api/sdk/settings`: `sdk_real_trading_enabled` deve esistere ed essere **esattamente** `False`. Mancante, `null`, `0`, `"false"`, lista, oggetto o `true` significano rifiuto. L'identità non viene nemmeno letta.
3. `GET /api/sdk/agents/me`: `real_trading_enabled` deve essere booleano (solo "claimed"; non seleziona mai una venue) e `agent_id` deve coincidere con il pin (`hmac.compare_digest`).

Qualunque errore (HTTP ≠ 200, compressione, budget di byte o tempo, JSON non valido, errore di rete, eccezione inattesa) produce `BLOCKED_AUTHORIZATION` con fase `local_preflight`, **prima** di journal, claim e POST. `_verify_provider_sim_scope` riverifica il flag (difesa in profondità).

Gli altri vincoli restano invariati:
- `Order.parse` accetta solo `venue == "sim"` (altrimenti `POLICY_DENIED`);
- il wire scrive sempre `"venue":"sim"`;
- la rotta è fissa (`POST /api/sdk/trade`), con `follow_redirects=False` e `retries=0`;
- il profilo operatore accetta solo `SIM/sim`.

## 3. Kill switch locale delle automazioni SIM (`execution/kill_switch.py`)

- Ferma **solo** gli ordini automatici (grant di strategia, compresi i cashout di strategia) prima di journal, letture provider e rete. Errore: `POLICY_DENIED`, fase `local_kill_switch`. Per il cashout di strategia (`SimClose`) il controllo avviene all'inizio della chiusura, prima del preflight e della lettura `/api/sdk/positions`, su entrambi i canali (`SimPost` e `ProviderSimPost`): 0 GET, 0 POST, nessun journal.
- Gli ordini SIM manuali (intent singolo autorizzato) non sono mai bloccati.
- **Fail-closed sul ciclo di vita del file:** un file assente vale `HALTED_UNINITIALIZED`, cioè automazioni ferme. Questo vale sia alla prima inizializzazione sia dopo una perdita accidentale (file o directory cancellati, restore, nuovo container, percorso sbagliato): le due situazioni non sono distinguibili, quindi nessuna riattiva le strategie. La riattivazione è sempre esplicita: l'owner esegue `--resume` (crea il file `RUNNING` a 0600) oppure `--halt`. Lo stato viene riletto a ogni ordine di strategia due volte: prima di grant, journal e rete, e di nuovo dopo il preflight, subito prima di `prepare`/`claim` nel journal, così un `--halt` arrivato durante il preflight ferma anche l'ordine in corso. Ogni lettura usa controlli e lettura sullo stesso descrittore aperto (`O_NOFOLLOW`, nessuna finestra tra verifica e lettura). Un ordine già inviato al provider (POST partito) non viene annullato dallo switch.
- Un file non valido (symlink, permessi group/world, JSON non valido, campi errati, oltre 256 byte) vale come `HALTED_INVALID`, cioè fail-closed sulle automazioni.
- Configurazione: argomento di avvio `--sim-automation-kill-switch-file PATH` di `mcp_stdio`. È un file locale fidato, mai un argomento MCP.
- **Obbligatorio con le strategie (cambio di comportamento dichiarato):** con `--sim-provider-strategy-grant` l'avvio è rifiutato (exit 2), prima di stato di profilo, journal, preflight, server o rete, se manca `--sim-automation-kill-switch-file` oppure se il file non è inizializzato o non è valido (`HALTED_UNINITIALIZED`/`HALTED_INVALID`). Un file valido `HALTED` è accettato all'avvio: le automazioni restano ferme fino a `--resume`. Se il file viene perso dopo l'avvio, gli ordini di strategia successivi sono negati (`POLICY_DENIED/local_kill_switch`).
- Il cashout e gli ordini SIM manuali restano operativi in tutti questi casi, sempre soggetti al preflight LIVE e all'intent esatto.
- Limite noto (non bloccante): a livello di libreria `SimOrders.for_strategy` accetta ancora `kill_switch=None` per i chiamanti interni e i test; l'unico punto di ingresso operativo (`mcp_stdio`) lo rende obbligatorio.

```
python -m simmer_master.execution.kill_switch PATH --status
python -m simmer_master.execution.kill_switch PATH --halt
python -m simmer_master.execution.kill_switch PATH --resume
```

La pausa account del provider (`account-pause.mjs`, solo anteprima) **non** sostituisce questo switch: secondo Support non ferma SIM.

### 3.1 Limiti: monitor SL/TP del provider

Il kill switch è **locale**: agisce solo sugli ordini che questo repository invia tramite `SimOrders`. Non ha effetto su ciò che gira lato provider.
- I monitor stop-loss/take-profit già attivi sulle posizioni SIM sono eseguiti **dal provider**. Secondo Support continuano a funzionare anche con l'account in pausa; il kill switch locale (`--halt`) **non** li ferma né li modifica.
- Il monitor manuale `POST /api/sdk/positions/{market_id}/monitor` non imposta monitor sulle posizioni SIM. PR-A non lo usa e non espone tool per crearli, modificarli o cancellarli.
- La gestione dei monitor esistenti (elenco, disattivazione) è **fuori scope** di PR-A. Un'eventuale chiusura indotta da un monitor del provider è un evento esterno: le letture `positions`/`trades` la riflettono, ma non passa dal journal locale come ordine di strategia.
- Per fermare tutto ciò che è automatico serve quindi sia `--halt` (automazioni locali) sia un intervento dell'owner sui monitor nel provider, che PR-A non può eseguire né verificare (`NOT_VERIFIABLE` offline).

## 4. Matrice percorsi

| Percorso | Modalità | Controllo di sicurezza | Test |
| --- | --- | --- | --- |
| MCP STDIO `sm_*` ordini manuali → `SimOrders` → `ProviderSimPost` | SIM | `Order.parse` solo sim; preflight LIVE (§2); intent esatto (`permit`) | test_pr_a_sim_live_matrix, test_provider_sim_transport, test_sim_provider_mcp_gate |
| MCP STDIO ordini di strategia (`for_strategy`) | SIM | Come sopra + grant durevole + kill switch | test_pr_a_sim_live_matrix, test_sim_strategy_grants, test_hrm14_local_strategy_grant |
| Cashout `SimClose` (manuale e strategia) | SIM | Stesso `SimOrders._call`; kill switch per la strategia; preflight | test_provider_sim_transport (close), pr07_portfolio_runtime_test |
| Listener HTTP MCP | — | Nessun percorso di scrittura provider esposto | hard.test_pr16_http, hard.test_r24_private_gateway |
| SDK Python (`adapters/sdk_read.py`) | solo lettura | Nessun client di trade costruito; allowlist delle letture | pr03_sdk_read_test, hard.test_sdk_startup_boundary |
| Bridge Agent37 (`integrations/agent37-sim-chat`) | solo lettura | `mode!=='SIM'` → `LIVE_DISABLED`; POST trade → `OPERATION_NOT_EXPOSED`; allowlist GET con `venue=sim` | `*.test.mjs` |
| `account-pause.mjs` | anteprima | Solo pausa; setter che lancia eccezione; non collegato al dispatcher | `*.test.mjs` |
| Dutching, batch, risk monitor, strategy jobs | calcolo/osservazione | Non inviano ordini; eventuali ordini passano da `SimOrders` | pr08_dutch_test, pr10_risk_test |
| MCP nativo `simmer-mcp` installato su Agent37 (esterno) | provider | Non controllato da questo repository: la protezione dipende da `sdk_real_trading_enabled=false` lato account e da `venue="sim"` | Non eseguito (vedi §6) |

## 5. Limiti Free (seguito, fuori scope)

Support indica 50 BUY al giorno e un cooldown SIM di 120 s sul piano Free. Li applica il provider. PR-A non aggiunge limiti locali, per non introdurre blocchi SIM non richiesti; un eventuale contatore locale è un seguito separato. Dutching nativo: non esiste. Il monitor manuale `POST /api/sdk/positions/{market_id}/monitor` non imposta monitor sulle posizioni SIM.

## 6. Registri HARD REAL / MCP

Nessun esito HARD REAL o MCP viene promosso: PR-A è verificata **solo offline**, senza credenziali né chiamate a Simmer. I test autentici restano `NOT_RUN`:
- BUY/SELL SIM reali con account in pausa;
- lettura reale di `GET /api/sdk/settings`;
- verifica dell'agente (Piero Agent claimed, Test Agent sospeso);
- MCP nativo su Agent37.

Le righe G02/G03 del [registro gateway](SIM_NATIVE_GATEWAY_REGISTER.md) e G02.1 del [registro granulare](SIM_NATIVE_RESPONSIBILITY_REGISTER.md) sono aggiornate con la decisione documentale, non con un pass operativo.

## 7. Conteggi dei test (misurati, offline)

Comando: `python -m unittest discover -s tests -p '*test*.py' -t tests`, con `PYTHONPATH=src:tests`, ambiente pulito (`env -i`), nessuna credenziale.

| Codice | Ambiente | Esito |
| --- | --- | --- |
| `main` 5dcfd508 | Python 3.13, guardia socket che consente solo loopback | 516 test: 59 FAIL, 6 ERROR, 34 skip |
| `main` 5dcfd508 | Python 3.13, senza guardia socket (rete esterna non raggiungibile) | 516 test: 59 FAIL, 5 ERROR, 34 skip |
| PR-A (questo branch) | Python 3.13, guardia loopback, Node 22 nel PATH | 547 test: OK, 33 skip |
| PR-A (questo branch) | CI GitHub (Node disponibile) | stessa suite: OK, 33 skip |

Senza Node nel PATH gli skip salgono a 34: la differenza dipende solo dalla presenza di Node: `test_agent37_sim_chat` viene saltato quando `node` non è nel PATH. Gli altri 33 skip richiedono SDK pinnato, PostgreSQL, campagna R22 o JSON Schema runner, come dichiarato nei rispettivi decoratori. Le misure su `main` sopra sono state prese senza Node nel PATH.

Il numero di ERROR su `main` dipende dall'ambiente (rete e tempi): nelle revisioni indipendenti sono stati osservati anche 60 FAIL / 5 ERROR e 60 FAIL / 14 ERROR. Il conteggio precedente "59 FAIL e 15 ERROR" non è riproducibile ed è stato sostituito da questa tabella. Il dato stabile è che su `main` la suite fallisce, mentre su PR-A passa per intero.

Il passo "matrice" del workflow `sim-live-hard-block.yml` esegue 49 test: 26 (`test_pr_a_sim_live_matrix`) + 17 (`test_provider_sim_transport`) + 6 (`test_sim_operator_configuration`). I test aggiunti per il kill switch obbligatorio (`test_sim_provider_mcp_gate`) e per il cashout di strategia con switch HALTED (`pr07_portfolio_runtime_test`) girano nel passo della suite completa.
