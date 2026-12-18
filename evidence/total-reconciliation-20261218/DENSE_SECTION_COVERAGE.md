# Seconda verifica: sottosezioni delle guide dense Simmer

I 92 record in SIMMER_SOURCE_FUNCTIONAL_REVIEW.csv attestano lettura e nota per fonte. Questa seconda verifica, più granulare, per ora copre **solo gli intervalli indicati** e non certifica ogni sottosezione, capacità o eccezione delle 92 fonti. Righe del bundle `docs/llms-full.txt` sul main di riferimento. Prove provider NOT_RUN. Le istruzioni d'installazione e gli esempi non sono stati eseguiti.

| Fonte e righe | Dettaglio funzionale / eccezione | Conseguenza per il progetto |
|---|---|---|
| 84 · 5164–5250 | AgentSkills metadata piatti; ClawHub requires.env, primaryEnv, envVars distinti | Presenza skill non prova entitlement o invocabilità; governance esterna. |
| 84 · 5341–5396 | Cap 1000 prima dell'offset, total limite di finestra, truncated e capped_at_limit | Restringere la ricerca prima di paginare; non equiparare browse pubblico e query autenticata. |
| 84 · 5397–5468, 5511–5530 | Viste portfolio/context per venue; il flat legacy può perdere origine; condition_id nullable nei mercati associati; CLOB YES/NO token non è l'argomento holders | `sm_market_holders` CONTRACT_ONLY in C e nessuna operazione holders nell'OpenAPI 88; `sm_get_context_market_id` bloccata. |
| 84 · 5563–5818 | Pubblicazione/distribuzione, scanner e metadata pubblico | Stato di pubblicazione non misura parità provider o diritti. |
| 89 · 6273–6358 | Context con più viste, possibili effetti; Kalshi non supporta la stessa preview REST, SDK >=0.25.2 nega, POST quote genera transazione non firmata | Non usare context o quote come probe puro; quote Polymarket senza book non implicano dato fresco. |
| 89 · 6406–6535,6572–6646 | BUY amount / SELL shares, step/precisione, FAK/GTC/FOK/GTD, submitted non implica fill; la nota confirmed diverge da filled nell'enum; sell/redeem/exit distinti | Postazione e receipt in 102-C; nessuna prova di un eseguito da success o costo pending zero. |
| 90 · 6690–6800,6904–7000 | Collaterale e account V1/V2, cutover vs wrap; EOA e deposit wallet con gas/relay diversi. Struct/exchange/domain EIP712 cambiati | Confini M01/M02: specifiche di firma e custody non sono primitive universali o prove MCP. |
| 91 · 7016–7027,7070–7178,7234–7339 | HIP-4 read-only; Gamma ID, condition ID, token CLOB, Simmer UUID e Kalshi ticker distinti; SIM server LMSR persiste, dry-run no, SDK PAPER locale | Canonicalizzare per tipo e provenienza senza tradurre per somiglianza; PAPER non prova SIM. |
| 92 · 7373–7458,7459–7530,7530–7579 | External vs legacy/managed e auto-exit; UUPS storico vs BeaconProxy più recente; dedicated wallet Elite e regole OWS storiche; switch/KYC toccano account | #113 M01/M02: confinare custodia/credenziali; nessun tentativo operativo utile per l'audit read-only. |
| 01 · 1–26 · Introduzione/risorse | llms.txt è indice, llms-full un bundle, skill.md onboarding; MCP e ContextHub sono canali distinti; snippet di caricamento non è test di parità. | Nessun download/adattamento autorizzato dalla fonte stessa. Confrontare release e sorgenti archiviate. |
| 01 · 27–37 · Troubleshooting | POST error_text; guida cita 5 gratuite/giorno, poi x402; contesto su agente/ordini/saldo non riducibile a diagnostica offline. | Nessuna chiamata a pagamento o mutativa; sm_post_troubleshoot non certifica la route. |
| 01 · 38–43 · Lingua | Documentazione in inglese; traduzione/hosting è proposta, non API prodotto. | PROVA NON APPLICABILE; conservare fonte originale per le parole del contratto. |
| 02 · 44–52 · Introduzione | Identità, chiave, saldo e storico; dettagli di account privati distinti dal leaderboard. | Non usare classifica pubblica come fonte di portafoglio. |
| 02 · 53–70 · Lifecycle | Register consegna credenziale una volta e saldo iniziale SIM; unclaimed solo virtuale, claim richiede operatore/dashboard e cambia eligibilità; active non prova un wallet operativo. | Quattro fasi distinte; registrazione e claim NOT_RUN. |
| 02 · 71–90 · Status/asset | Unclaimed/active/broke/suspended; API key, posizioni multivenue, storia privata, limiti e skill pianificati. | Non usare stato agent come prova di autorizzazione di esecuzione o di un particolare piano. |
| 02 · 91–110 · Una chiave e multiagente | Una chiave ↔ un agente; Elite distingue primary/dedicated; deploy wallet, approvazioni e cache credenziali separati; legacy OWS funziona ma non accetta nuovi wallet per agente. Pin primary incide solo sul manuale in dashboard, un solo primary. | Separare custodia/credenziali, non inferire ripercussioni sulla strategia o cambio automatico; #113 M01, nessuna modifica account. |
| 02 · 111–124 · Materiale collegato | Quickstart/trading/skills/wallets sono riferimenti, non nuove capacità della pagina Agents. | Fuori dal conteggio delle funzioni di questa pagina; verificare negli ID delle fonti destinazione. |

## Tranche 8 · sezioni ufficiali 03–16

Revisione del testo completo dei singoli riferimenti corti e confronto con main `8e0814a`. Gli intervalli sono inclusivi nel bundle; disponibilità statica distinta da certificazione provider. Per schema e route consultare il CROSSWALK e il registro B.

| ID e righe | Contratto, esempi e limiti | Riscontro su main e piano |
|---|---|---|
| 03 L125–135 | PATCH impostazioni agente usa API key e auto_redeem_enabled. Non è PATCH user settings né flag SDK LIVE; nessun default/esempio nel prose. | sm_patch_agents_me_settings review-only; FU-98-B7. |
| 04 L136–154 | Briefing unisce heartbeat/portafoglio/posizioni/opportunità/performance; since ISO facoltativo, prosa 24h, Bearer. FAQ L2514 descrive possibili effetti di redemption. | policy.py:121–129 e rest_reads.py:519–535 bloccano pretrasporto; fixture non equivalente; FU-98-B7. |
| 05 L155–160 | DELETE tutti gli ordini via PolyNode relay storico, nessuna query/esempio nell'estratto. | CONTRACT_ONLY, nessuna evidenza che l'avviso corrente nomini il relay; FU-98-B4. |
| 06 L161–166 | DELETE per market id; OAS aggiunge side opzionale, non nel testo breve. | CONTRACT_ONLY; FU-98-B4. |
| 07 L167–172 | DELETE un ordine per id via relay documentato. | mcp_stdio.py:744–754 fixture e metadati di provenienza; PREVIEW_ONLY, FU-98-B4. |
| 08 L173–181 | Esattamente un URL/condition_id/ticker; ricerca non consuma quota import. | catalog.py:234–257/SDK adapter :334–335 valida singleton e proietta exists/id/title-status, non prova negoziabilità o scrittura; FU-98-B7. |
| 09 L182–218 | Ultimi cinque trade con reasoning, prezzo/risoluzione, basis/P&L per venue, edge/slippage/warnings; my_probability [0,1], venue all, bucket tutti serializzati e vista flat; 300/min documentato. | catalog.py:402–404 e policy.py:121–129 bloccano vista mista/effectful; runner non chiama API; FU-98-B7. |
| 10 L219–259 | Copy execute usa Dome; pesi per dimensione, conflitti, auto-import e rebalance, max USD posizione 50 e buy_only=true; whale exits limitate al source; dry_run non documenta categoricamente zero import; 30/min. | sm_post_copytrading_execute solo review; FU-98-B7/R101. |
| 11 L260–298 | Asset ricerca titolo, finestre 5m/15m/1h/4h/daily, venue e sort, limit=50, market_status live/upcoming; open orderbook diverso da live countdown; freshness e sim_tradeable indipendenti. | catalog.py:259–277 cap 100 e scarta has_fresh_venue_price/sim_tradeable, volume/resolves_at; SDK adapter :336–339 non mappa venue; FU-98-B7-PROJECTION. |
| 12 L299–312 | Status/balance/P&L/claim per API key; include CSV opt-in P&L, cache auth 60s in prosa. | rest_reads.py:422–430,510–517 nega include e proietta ref hash/tier ignoto/quota non attestata; FU-98-B7-PROJECTION. |
| 13 L313–325 | Risoluzione si verifica con resolved_at non nullo, non status; esiti binari fratelli, outcome/outcome_name/event_id/event_name/event_ref. | catalog.py:60–71,186–191 conserva resolves_at (scadenza prevista, non resolved_at); scarta finalità, outcome/event_name/ref; FU-98-B7-PROJECTION. |
| 14 L326–343 | GET autenticato 60/min; solo GTC/GTD CLOB inoltrati da Simmer, può essere stale ed esclude esterni. | mcp_stdio.py:744–754 fixture locale, nessuna assenza di ordine autentico dimostrata; FU-98-B3/B7. |
| 15 L344–355 | SDK wallet/limiti; prosa API key o Dynamic JWT 60/min e hint web user_email/dynamic_user_id/wallet, OAS GET senza query. | sm_get_settings contract-only; Node e check interni SIM separati; non inferire permessi PATCH; FU-98-B7. |
| 16 L356–386 | Default all unisce SIM e real; alias deprecati, filtri market/data; include_failed aggiunge terminali real non superseded e causa. OAS limit 1–200=50, offset=0, agent_id solo SIM. | policy.py:32,84–96, rest_reads.py:490–508, portfolio.py:256–290 pin SIM/agente, cursor e finestra; all/real e include_failed non disponibili; SDK adapter :320–327 non ha agent_id nativo; FU-98-B7-PROJECTION. |

Nuovo approfondimento puntuale: `resolved_at` è distinto da `resolves_at` nel confronto OpenAPI; nessun cambiamento del contratto locale in questa PR.

## Tranche 9 · lettura documentale delle fonti 17–31

Bundle congelato `docs/llms-full.txt`; note ricontrollate su main `8e0814a` e sul codice equivalente della #114. L'eventuale prova autentica storica nel registro D è separata dalla lettura.

| ID e righe | Contratto, esempi e limiti | Riscontro su main e piano |
|---|---|---|
| 17 L387–392 | Health senza auth, DB e upstream. | policy.py:24/rest_reads.py:400–402 proiettano up/status; non qualifica dipendenze/entitlement, C111-AVAIL. |
| 18 L393–412 | Import Kalshi da API key, tracker pubblico, quota documentata 10/min e 10/day (50/day Pro); ticker ≠ UUID Simmer. | markets/import_review.py:66–73,108–137 draft e duplicate checks, execution_permitted=false, nessun import reale; R104/B7. |
| 19 L413–442 | Import Polymarket 10/min/10/day; shared true pubblica per claimed, implicitamente SIM-only per unclaimed; explicit false SIM-only, reimport non consuma quota e header X-Imports. Overflow x402 documentato ma vietato qui. | Draft shared=false, condition ID separato da UUID; nessun header quota né POST; B7. |
| 20 L443–451 | Kalshi quote POST prepara transazione BYOW non firmata; SDK può proseguire con signer locale quando configurato. | venues/contract_matrix.py:19 fixture, non pura lettura per definizione e non prova della route, R104. |
| 21 L452–460 | Kalshi submit trasmette transazione già firmata a Solana RPC e registra trade. | venues/contract_matrix.py:20–21 SIM non supportata localmente/LIVE bloccato; niente firma, no conclusione provider, R104. |
| 22 L461–469 | Classifica combinata in quattro gruppi, limit opzionale; prose breve senza default. | catalog.py:296–314 default 20, 1..50, array o object.entries, metriche aggregate senza identità; B7-PROJECTION. |
| 23 L470–478 | Classifica agenti SDK, P&L SIM e almeno un trade. | mcp_stdio.py:586–592 scoped streamable HTTP; catalog.py:340–367 default 1, non proietta identity/status/total_agents. B7-PROJECTION. |
| 24 L479–491 | Polymarket/Kalshi, trader_type human/agent/all=all e limit 20 max50. | mcp_stdio.py:578–585 e catalog.py:369–399 scoped, forza agent e default1, pubblica solo metriche aggregate. B7-PROJECTION. |
| 25 L492–505 | Importable: open e non già importati, min volume; min_volume/limit/category/venue/q. | catalog.py:279–286 default 10000/50, limit≤100 e 5 campi, nessuna scrittura autorizzata. B7. |
| 26 L506–555 | /markets API key; alias venue/import_source e deprecati, q≥2, max50 IDs, tags/sort; tradeable_only=true salvo modalità esplicite; cap1000 dopo filtri e richiesta cap500, default50. Empty reason/hint, warning parametro, finalità, seconds_to_resolution nullable e freshness. | catalog.py:60–71,151–184 cap200, rifiuta analytics e doppioni; proietta empty_reason ma non hint/pre-filter, seconds/flags/resolved_at/outcome/criteria. rest_reads.py:443–460 ancora più ristretto. resolution_criteria default qui vs opt-in #63: conflitto documentale, non risoluzione runtime. B7-PROJECTION. |
| 27 L556–561 | My Skills, invii privati con contatori trade, autenticazione. | sm_get_skills_mine CONTRACT_ONLY/blocked_auth; catalogo pubblico non sostituisce, B7/#89. |
| 28 L562–592 | Opportunity ranking edge+liquidità+urgenza; venue/all, 10/max50, min divergence 0.03; side da segno, source oracle/crowd e freshness distinta. | catalog.py:288–294 proietta freshness/SIM ma non recommendation/source/score/divergence. B7-PROJECTION. |
| 29 L593–619 | Portfolio per venue (all default) e total multi-unità; legacy positions_count Polymarket-only. | portfolio.py:151–174/rest_reads.py:462–479 pin SIM, respinge altri bucket, normalizza balance/exposure/P&L/count/as-of; non multiprovider. B7-PROJECTION. |
| 30 L620–641 | Positions source partial, venue/status active default con closed/resolved/all; alias deprecati e 300/min documentato. | rest_reads.py:462–479 forza SIM+active, portfolio.py:176–219 scompone YES/NO/esclude zero, P&L omesso, paginazione locale senza cursor. B7-PROJECTION. |
| 31 L642–657 | Endpoint ufficiale /positions/expiring, hours 24 max168 e countdown. | Route diretta NOT_IMPLEMENTED. Tool sm_positions_expiring deriva da /positions active + orologio locale (portfolio.py:221–242), missing deadline partial/unverified. Non segnare parità per nome. B7-PROJECTION. |
