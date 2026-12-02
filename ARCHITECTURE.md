# SIMMER MASTER · Architettura MCP universale (proposta)

**Stato:** disegno e criteri per la revisione indipendente di ChatGPT. Nessun servizio, installazione, account o capacità operativa è certificato da questo documento. Nessun ambiente FUTODDS o BETWATCH.

## Confini e porte applicative

`Client MCP → trasporto stdio o Streamable HTTP → catalogo tool con schemi chiusi → servizi di dominio con policy comune → adattatori REST/SDK in sola lettura + ledger locale SIM + store dei replay`. Il gateway WebSocket **interno** (se implementato dopo approvazione) legge gli stessi eventi versionati; non è il trasporto MCP e non implica una WebSocket ufficiale Simmer. L'adattatore nativo resta `BLOCKED_PROVIDER_CONTRACT` finché schema, URL, auth, quote e permessi non hanno evidenza primaria e prova autorizzata. Webhook autentici sono un'integrazione separata e opzionale, non un feed lossless.

Un registro di capability governa tutti i trasporti con medesimi nomi semantici, versioni, policy, account e risultati. Per ogni operazione registrare ID, origine, schema, supporto nativo/simulato/documentale, piano e quota per trasporto, scope, prova e timestamp. Nessun proxy generico, opzione arbitraria di routing, override della venue né fallback silenzioso fra REST e SDK. Un dato storico Polymarket/Kalshi non autorizza mai a usare quella venue per operazioni. Nessun wallet reale, firma, claim, deposito, upgrade, x402, integrazione Telegram, pronostici, o passaggio automatico da SIM a reale.

## Modello, autenticazione e resilienza

- Modello canonico: `source`, `source_market_id`, `event_id`, condizioni e outcome distinti, `data_venue`, `execution_mode`, valori e unità originarie, importi decimali, timestamp UTC evento e ricezione, provenienza, scadenza, stato qualità e revisione. Conservare differenze LMSR/CLOB, storico vs libro e dati effettivi vs proxy. Mapping non verificato resta non disponibile.
- Adattatori: host, metodo e percorso in allowlist; nessuna chiave nei log o in base URL, nessun invio di token con redirect verso altri host. Separare token MCP dal token upstream per audience; HTTPS, verifica origine/host e di scope, isolamento account/tenant. Solo connessioni e scope autorizzati. SDK bloccato per versione e in sola lettura: l'[SDK ufficiale](https://github.com/SpartanLabsXyz/simmer-sdk) segnala possibili esecuzioni implicite all'inizializzazione di client live; nessuna variabile wallet e nessuna importazione dinamica di skill.
- Quota per chiave, endpoint e finestra; usare limiti documentati conservativi e registrare il valore `rate_limits` autenticato solo se autorizzato. Timeout e retry limitati con jitter per letture idempotenti, `Retry-After` quando presente, circuit breaker e metriche. Nessun retry cieco di una scrittura. Distinguere 401, 403, 429, aggiornamenti di piano e servizi indisponibili; nessun pagamento di overflow anche davanti a link del provider.
- Ledger locale SIM separato dal provider: seed di fondi virtuali, transazioni atomiche, chiavi idempotenti, revisioni e rollback; non presentare una riga di ledger come prova Simmer. Le operazioni autentiche SIM, se documentate e autorizzate in futuro, usano un adattatore separato e un account SIM dedicato, con guardia fail-closed sulla venue; senza autorizzazione non si invia nulla.
- Event log append-only con versioni, cursor e deduplica; replay deterministico da snapshot/checkpoint, indicazione di dati stantii e gap; arrestare una simulazione che richiede dati mancanti. Limiti su buffer e cursori, backpressure, riconnessione con snapshot quando impossibile riprendere; registrare l'origine `fixture`, `poll` o nativa. Snapshot consistenti e rollback provato con checksum.

## Semantica funzionale e limiti

- Correct Score: verificare match, orario, regola di settlement e copertura degli esiti (incluso Altro/Other quando previsto); il NO di un outcome non è automaticamente il SELL di un altro. Dutching: quote, liquidità, esiti disgiunti, commissioni e arrotondamento espliciti. Niente risultato o profitto garantito per copertura incompleta. Cashout totale/parziale è un'uscita SIM misurata contro esposizione residua e fill; mai equivarrebbe automaticamente a payout nativo.
- Ordini SIM: BUY/SELL distinti da YES/NO; quantità/importo/valuta espliciti, divieto di saldo negativo e overfill. FOK/FAK/GTC/GTD e stop/target sono simulazioni locali se non esiste prova nativa; SL/TP usa eventi timestampati, deduplicati, non una promessa di fill. Batch locale con semantica dichiarata (atomico oppure best-effort) e risultati per riga; non attribuire atomicità upstream da uno schema o claim commerciale. Nessuna certificazione di CLOB nativo in SIM.
- Multi-agente/strategia: account, agent ID, quote, fondi virtuali e attributi segregati. Multi-wallet reale è escluso anche se documentato Elite. Settlement in simulazione riconcilia status e payout, incluse invalidazioni, annulli e risultati discordanti; riscatto reale, firma e wallet esclusi. Backtest/replay H24 è ricerca su dati storici/eventi, senza motore di pronostici; nessuna attivazione schedulata nel presente mandato.

## Contratti client

[Specifiche/SDK MCP](https://ts.sdk.modelcontextprotocol.io/client): stdio per processi locali, Streamable HTTP via HTTPS per remoto; verificare negoziazione di versione e metodo di discovery invece di presumere uno schema universale. SSE legacy solo se una versione client effettivamente lo richiede e dopo prova; WS non equivale a MCP.

| Client | Riferimento | Gate prima di dichiarare compatibilità |
|---|---|---|
| ChatGPT | [Guida connessioni MCP](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) | HTTPS/tunnel autorizzato, scansione, auth e tool read; supporto completo documentato per workspace Business/Enterprise/Edu web, Plus/mobile non provati |
| Codex | [Configurazione](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) | Avvio stdio, configurazione remota e test da CLI/versione esatta |
| Claude | [Claude Code](https://code.claude.com/docs/en/mcp) | Versione Claude Code, locale e remoto; Claude Desktop/web sono distinti e da verificare separatamente |
| OpenClaw | [Configurazione](https://docs.openclaw.ai/tools/mcp) | Verifica transport, whitelist tool e probe su versione fissata |
| Hermes | [Configurazione](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp) | Prove stdio/HTTP, autenticazione e allowlist su versione fissata |
| Altri | Specifica e documentazione del client | Nessun claim senza evidenza per versione, trasporto e auth |

Per ogni riga: SHA, orario UTC, client/versione, trasporto e versione protocollo, discovery/list, tool di lettura autorizzata o fixture, errori negativi e log redatti. Stato corrente: documentato o non verificato, mai dichiarato PASS sulla base di questa tabella.
