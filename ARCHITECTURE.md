# SIMMER MASTER · Architettura V2: Simmer autentico, SIM come percorso principale

**Stato: proposta documentale.** Non descrive un'installazione, uno stato di servizio o un'implementazione completata. Nessun account, endpoint, portafoglio o ambiente esterno viene toccato nella V2 documentale. Vedere [MASTER_ROADMAP.md](MASTER_ROADMAP.md) e [TEST_MASTER_PLAN.md](TEST_MASTER_PLAN.md).

## Flusso e confini

`Client → Gateway MCP (stdio; Streamable HTTP) → capability registry e policy → servizi consultazione/operazioni → adattatori REST / SDK / eventi → Simmer`. Allo stesso livello, datastore locale per evidenza, checkpoint, preview/replay e isolamento. L'event gateway WebSocket **nostro** consuma lo stesso event log; non è il trasporto MCP e non equivale a una WebSocket ufficiale Simmer. Non fare polling nascosto o dichiarato nativo.

| Percorso | Rete e azioni | Prova che può produrre |
|---|---|---|
| `DOCUMENTATION_ONLY` | Fonti primarie e inventario; nessuna azione sugli account | `DOCUMENTED_ONLY` |
| `AUTHENTIC_READ` | Simmer pubblico o autenticato con scope di lettura autorizzato; niente mutazioni | `PASS_AUTHENTIC_READ` per operazione e account anonimizzato |
| `AUTHENTIC_SIM` | **Percorso operativo primario futuro**: solo Simmer SIM, account isolato, budget virtuale, gate deny-by-default e autorizzazione esplicita | `PASS_AUTHENTIC_SIM` per singola capacità end-to-end con ricevuta e riconciliazione |
| `LOCAL_REPLAY` | Fixture o dati storici acquisiti lecitamente, zero operazioni provider; utile per determinismo, casi limiti e continuità sviluppo | `PASS_FIXTURE`, mai sinonimo di SIM autentico |
| `REAL_FUTURE_DOCUMENTED` | Nessun componente eseguibile o percorso di attivazione; futura approvazione separata e nuova policy | `OUT_OF_SCOPE` nella V2 |

Nessun fallback tra modalità o adattatori dietro lo stesso risultato. Origine del mercato/dato (es. Polymarket/Kalshi) è distinta dalla venue di esecuzione: leggere dati di mercato non autorizza operazioni su quel mercato, e il catalogo non prova disponibilità nativa SIM. `UNKNOWN_MODE` deve essere rifiutato, non interpretato come SIM. Un 2xx, un SDK importato, un segnale di disponibilità commerciale o una fixture non sono una certificazione della modalità.

## Gate e autorizzazioni per operazione

Ogni capability ha ID stabile, origine e riferimento, modalità, input/output schema, adapter e operazione vincolati, scope, piano minimo, quote, livello di evidenza, e politica di rollback. Il criterio di ammissione di un'operazione provider è congiuntivo:

1. Idoneità del contratto e del piano più controllo della quota effettiva per account/chiave quando autorizzato. Registrare `BLOCKED_PROVIDER_CONTRACT`, `BLOCKED_PLAN` o `BLOCKED_AUTHORIZATION` separatamente; non trasformare il 429 in un invito a pagare.
2. Scope consentiti e identità/tenant attesi, URL/metodo/percorso in allowlist, niente proxy arbitrario né auth condivisa tra MCP e upstream. Non esporre token nei log, negli URL o ad altri host.
3. Per scritture future: preflight nuova esplicita autorizzazione, account **SIM** isolato e attestato, nessuna variabile/chiave wallet, venue impostata e verificata a ogni operazione, tetto virtuale per richiesta e sessione, idempotency key e kill switch. Niente deduzioni da `dry_run` o dal prefisso del token; verificare il contratto nativo della preview. Un account potenzialmente reale o un esito ambiguo blocca le mutazioni.
4. Registrare prima/dopo, ricevuta, idempotenza, versione SDK/API, fondi e posizione virtuali attesi/osservati, eventuale gap o errore; senza riconciliazione niente retry di mutate. Nessun reset/claim/acquisto/upgrade automatico.

Il [repository SDK ufficiale](https://github.com/SpartanLabsXyz/simmer-sdk) segnala che l'inizializzazione ordinaria di un client live con credenziali wallet può inviare uscite di rischio. Bloccare versione, usare modalità esplicitamente in sola lettura ove applicabile, depurare l'ambiente e intercettare anche richieste implicite. Nessun ramo live eseguibile, firma o endpoint di wallet nel gateway del progetto. Anche import o webhook non legati a denaro possono mutare stato, e richiedono scope/consenso espliciti.

## Modello, riconciliazione ed eventi

- Preservare IDs evento/mercato/outcome, source, regole settlement, venue dati/operativa, unità e precisione decimale, UTC, stato feed e revisione. Cashout virtuale tramite SELL non equivale a payout nativo; SL/TP è un trigger, non garanzia di fill. Batch atomico ed esecuzione best effort sono contratti differenti. Per FOK/FAK/GTC/GTD e CLOB nativo, non dedurre le semantiche SIM da quelle di un'altra venue.
- Correct Score: collegare sola partita e regole combacianti, esiti reciprocamente esclusivi e Others esatto; combinare dutching solo con quote compatibili e modellare fee, liquidità, incompletezza e rischio di una sola gamba. È un toolkit su quote e risultati, non un motore di pronostici.
- Registro durevole con intent, receipt e checkpoint segregati per agent/strategy e modalità. Atomicità locale per idempotenza/cursor/risultato; se la mutazione provider ha esito incerto, tenere stato `PENDING_RECONCILIATION` fino a rilettura autorizzata. Mai duplicare né compensare automaticamente con operazioni esterne. Riconciliare P&L, disponibilità e settlement virtuale con unità e fonte chiaramente marcate.
- Cursori/event ID, ordinamento dichiarato, deduplica, snapshot, resume e backpressure limitati. Feed WS nativo `BLOCKED_PROVIDER_CONTRACT` in assenza di URL/schema/scope/quote verificati. Webhook autentico è un contratto separato, con source e lacune; non attivarlo senza autorizzazione della destinazione. Stato di staleness/gap/unknown distinto e conservato nel replay.

## Superfici e operatività

- stdio con log su stderr; Streamable HTTP remoto con HTTPS, auth/scopes, controllo Host/Origin e sessioni per tenant. Usare [riferimento transports MCP](https://ts.sdk.modelcontextprotocol.io/client) e provare versioni reali, non compensare un client che non supporta una feature. SSE legacy solo se una versione richiede e testata.
- [ChatGPT](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt), [Codex](https://learn.chatgpt.com/docs/extend/mcp?surface=cli), [Claude Code](https://code.claude.com/docs/en/mcp), [OpenClaw](https://docs.openclaw.ai/tools/mcp), [Hermes](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp): pubblicare matrice per versione, OS, protocollo, auth, discovery e chiamata effettiva autorizzata. Full custom MCP ChatGPT documentato per Business/Enterprise/Edu web, Plus/Android non certificati da queste fonti. Claude Desktop/web distinti da Claude Code.
- Futuro H24 solo SIM/lettura una volta approvato: runtime distinti Linux, Windows e Docker, configurazione validata all'avvio, secret provider separato dall'artefatto, un solo writer per partizione/chiave, health/readiness (sorgente stantia ≠ pronta), rate budget, recovery da checkpoint, log ruotati e redatti, arresto ordinato e restore verificabile. Nessun uso VPS o runner/altri progetti autorizzato da questo disegno.
- Multi-wallet, signing e redemption reali soltanto inventario e gate futuri. Non c'è transizione automatica da SIM al reale. Anche una futura ampiezza Enterprise o Elite non concede autorizzazione; servirebbe percorso separato per valuta reale, fondi, custody, scope, audit e azioni personali del titolare. Nessun Telegram, ordini reali o upgrade.

L'architettura è accettabile solo se una capacità limitata può essere consegnata e verificata in SIM autentico senza aspettare tutte le altre PR. La PR18 verifica e campiona prove già svolte, non è il primo contatto con Simmer.

## Copertura totale e versionamento delle capacità

La [FULL_COVERAGE_MATRIX.csv](FULL_COVERAGE_MATRIX.csv) collega ciascuna capacità della baseline provider a un adapter, una funzione diagnostica o una specifica futura e alla PR responsabile. L'obiettivo è mappare il 100% senza esclusioni arbitrarie. L'impossibilità attuale di testare o attivare wallet, funzioni reali, piani superiori o contratti non pubblici non le elimina dal disegno. Mantenerle nel registro come capacità condizionate, con separazione progettuale futura e nessuna nuova via di esecuzione nel gateway SIM. Le capacità che non richiedono un tool proprio sono comunque tracciate alla prova del gruppo o alla diagnostica che ne dimostra la gestione.

Trattare il contratto provider come input versionato. L’eventuale confronto periodico è solo una futura proposta: due manifest immutabili, diff e impatto su capability, autorizzazioni e prove HARD; la variazione non modifica automaticamente attività operative, rate budget o configurazioni. La roadmap definisce quattro denominatori distinti (documenti, capacità eleggibili, capacità tecnicamente esponibili, capacità testabili); non presentare una percentuale aggregata e indicare separatamente i denominatori ignoti.

Per il futuro collaudo operativo: [piano VPS, systemd, watchdog e rollback](DEPLOYMENT_PLAN.md).

## V3: prima fetta end-to-end

PR02 introduce gateway STDIO minimale e [servizio Atlas H24 con scambio GitHub](tests/openclaw/GITHUB_HANDOFF_SPEC.md) sullo SHA esatto. PR15 lo consolida, PR16 qualifica Streamable HTTP. Separare [policy dei contratti](contracts/mcp/CONTRACT_POLICY.md), osservazioni autentiche e fixture. Le capacità wallet/venue sono divise in [PR19–26](FUTURE_IMPLEMENTATION_PLAN.md), con gate espliciti e non attivi. [Governance V3](roadmap/GOVERNANCE.md).
