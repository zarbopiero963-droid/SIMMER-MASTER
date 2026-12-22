# MCP26-PORT · seam SDK1 e impronte del protocollo legacy

Mandato [#88, 22/12/2026](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7960774214), 78 unità principali + 19 condizionali. Base esatta `6f1437ebb417340b57656ca79c707ed0bc42edde` (#166 post-CI verde). PORT precede MCP26-WIRE e HRM-05. Questa è sola preparazione SDK: **mcp==1.29.0 invariato**, nessuna dichiarazione di supporto 2026-07-28, nessun servizio, provider, credenziale, ordine reale o virtuale. LIVE OFF, MAINNET OFF, €0. Pilota chiuso. L'errore effettivo ChatGPT precedente non è attribuito alla versione o agli scope senza evidenza client.

## Inventario dei binding diretti modificati

Il modulo `simmer_master.mcp.sdk_compat` è un delegato rigoroso al SDK v1, senza fallback, decisione auth o riscrittura di risultati. Le importazioni SDK nel delegato sono lazy; le funzioni decorator ritornano esattamente il decorator del SDK, e la sostituzione del delegate conserva la stessa classe richiesta. Non sposta il call path oltre il guard esistente e non cambia parametri, schema, annotazioni o errore. Nessuna modifica alle classi repository che applicano autorizzazione, policy, account/provider/ambiente e limiti. I 18 file modificati sono:

| File | Superficie |
|---|---|
| `mcp_stdio.py` | Gateway Simmer: costruttore, list/call, errore contratto |
| `mcp/http.py` | Fixture HTTP privata, costruttore e list/call |
| `mcp/toronto_http.py` | Catalogo e discovery Toronto, due binding e due delegate |
| `mcp/toronto_account_http.py` | Account Toronto, binding e delegate |
| `mcp/admin_stdio.py` | FastMCP admin locale, costruttore e cinque decorator |
| `mcp/resources.py` | List resources/templates, read resource, errore e ReadResourceContents |
| `strategy_config_stdio.py` | Configurazione locale, list/call |
| `strategy_management_stdio.py` | M1, list/call e delegate |
| `paper_mcp_stdio.py` | Ispezione PAPER locale, list/call |
| `events/collector_stdio.py` | Collector locale, list/call |
| `multiprovider/stdio.py` | Bootstrap providerless, list |
| `multiprovider/fixture_accounting_stdio.py` | Report storico fixture, list/call e delegate |
| `multiprovider/polymarket_paper_stdio.py` | Osservazione PAPER, list/call e delegate |
| `multiprovider/sx_toronto_orders_read_stdio.py` | GET ordini owner, list/call e delegate |
| `multiprovider/sx_mcp.py` | SX V3 isolato e discovery, list/call e input schema |
| `multiprovider/sx_rfq_qa.py` | RFQ fixture QA, list/call |
| `multiprovider/d1_fixture_reference.py` | Lettura alias schema in riferimento sintetico |
| `sim_history_collector.py` | Client native relay: alias schema/output strutturato |

15 costruttori low-level, 15 registrazioni list_tools, 14 call_tool (4 validazione SDK e 10 custom), 7 coppie get/set delegate, 3 decorator resource, 5 FastMCP admin tool; accessi SDK1 `inputSchema`, `outputSchema`, `structuredContent` delegati senza modificare valore. `types` (incl. constructor alias), `ClientSession`/`StdioServerParameters`, server STDIO/run, `StreamableHTTPSessionManager` e security settings restano SDK v1 in PORT: WIRE li riconcilia con API SDK2 effettive e test di wire, incluse differenze di handler/context, errori, mode e cache. Node native external Simmer e schema provider restano invariati. Nessun meccanismo che finga la nuova versione o aggiri la validazione di un header.

## Regressioni verificabili

`tests/test_mcp_sdk_port.py`: impronte SHA-256 dei descrittori completi (ordine di lista, nomi, descrizioni, input/output schema, annotazioni e campi serializzati per alias, JSON canonico). Snapshot originale generato prima sul tarball immutabile di main, con la stessa funzione `snapshot` e senza import del nuovo adapter; esecuzione candidato confrontata con tutte le impronte. 35 varianti legacy, 323 **occorrenze** di descrittori (non strumenti unici; sovrapposizioni di profili intenzionali). Gateway base/composito/score/scope HTTP copre le 97 righe gateway con `test_mcp_profile_registry`; Toronto catalogo/market/account/ordini e discovery, SX completo/fixture/RFQ, PAPER/collector/report, configurazioni e report M1, ruoli admin, HTTP fixture consentita/negata, providerless vuoto. Diverse varianti sono testate con SDK session in memoria; providerless su reale STDIO, HTTP versioni su loopback con fixture. Provider non interrogati. Client reali non verificati. Non sommare con il registro dei 131 elementi o certificazioni.

Prove adapter diretto SDK1 vs seam: stesso risultato/error envelope, validazione true e false, rifiuto custom prima del delegate, argomenti e risultati; rigettare tool ignoto. Negoziazione: versioni HTTP già supportate 2025-03-26/2025-06-18/2025-11-25 esplicite; 2024-11-05 e 2026-07-28 forzate su HTTP restano negate (400, non ampliare l'allowlist); STDIO providerless preserva versioni legacy supportate dall'SDK. Nessuna chiamata provider nelle prove. Tutti gli altri test legacy originali restano immutati. CI obbligatoria sullo SHA esatto e post-merge; revisione indipendente in nuova sessione. WIRE dovrà verificare regressioni di tutti gli strumenti, stessi contratti wire e risorse, header matchup, auth per call e revoca in coda, no-store/cache private, installazione offline e migrazione dipendenze SDK2; HRM-05/Q5 separano client autentici e scope. Non riaprire automaticamente il pilot.

Risultati autore locale: 35/35 impronte, 323 descrittori-occorrenze identici; 4/4 nuovi test dopo la modifica finale, incluse quattro versioni STDIO e tre versioni HTTP ammesse + tre negate; Node 69/69 PASS. Suite Python pre-golden sul refactor: 1265 test, 1227 PASS, 37 SKIP, 1 ERROR `test_root_agents_md_is_the_only_instruction_file` perché l'archivio GitHub non contiene il metadata `.git` necessario per `git ls-files`. Nessun test eliminato o alterato per questo errore; CI su checkout Git reale deve essere verde. Censimento riprodotto dai 262 path precedenti più il nuovo adapter (263), senza modificare i registri storici dei contratti. La suite definitiva del candidato, review indipendente e CI post-merge sono gate separati.
