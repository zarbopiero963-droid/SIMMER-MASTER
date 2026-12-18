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

## Tranche 10 · fonti 32–65 verificate

Nota capillare per ogni ID del bundle congelato, riferita a `86262bc` e al codice equivalente su main. Profondità comparativa limitata alle affermazioni documentate; nessuna invocazione autentica in questa tranche.

| ID e righe | Contratto, limiti ed effetti | Raggiungibilità progetto |
|---|---|---|
| 32 L658–672 | History auth market_id, hours 24 max168 e interval min5 default15; downsample esterno non è quote/fill. | catalog.py:193–198 invia hours/interval, projection :27–74 restituisce valori/null con ordine timestamp/cap; adapter sdk_read.py:315–317 non passa quei parametri al metodo SDK stock. |
| 33 L673–691 | Register name/description senza auth, chiave visibile una sola volta e claim; unclaimed 10000 virtuali; 10/min IP storico. | sm_post_agents_register review-only, nessuna creazione/claim. |
| 34 L692–698 | DELETE risk alert market_id/side dopo exit per evitare retrigger. | CONTRACT_ONLY, nessuna scrittura risk; non confondere prezzo alert e monitor. |
| 35 L699–711 | GET risk alerts pendenti per wallet esterno; SDK init/briefing può elaborare callback. | sdk_read.py:149–162,198,248–260,292 disabilita effetti; route bloccata. |
| 36 L712–717 | Cancella monitor, OAS side/venue addizionali, non ordine. | CONTRACT_ONLY. |
| 37 L718–725 | Elenco monitor ricalcola posizioni/P&L da real_trades. | Python risk bloccato; universal.mjs:74 GET separato, non prova SIM. |
| 38 L726–745 | Side yes/no, almeno una soglia, default SL .50/off TP, prosa buy+15m; altre sezioni .20/tick, changelog annota cambio .20→.50 con override preesistenti. | Disallineamento documentale, non scheduler SIM attestato; nessun tool write. |
| 39 L746–761 | Alert non richiede holding, quattro condizioni e threshold 0..1, webhook HTTPS facoltativo. | events/alerts.py:135–136 review-only. |
| 40 L762–767 | Delete alert per ID; azione distinta da reset monitor e ordine. | Review-only, NOT_RUN. |
| 41 L768–776 | Elenco alert active default, include_triggered true opt-in. | events/alerts.py:38–87 filtra, valida count/duplicati/threshold e oscura webhook. |
| 42 L777–785 | Triggered lookback 24 max168, timestamp di trigger, non rischio/exit. | events/alerts.py:89–102 limiti/proiezione, sdk_read.py:330–333 mappa filtri. |
| 43 L786–807 | Redeem Polymarket USDC.e storico, 10/min, managed server tx_hash vs external unsigned/broadcast; redeemable distinto da payout. | financial_policy.py:20–24,75–95 nega, review ≠ autorizzazione. |
| 44 L808–822 | Redemption Report dopo conferma esterna scrive real_trades e deduplica tx_hash per quel solo caso. | NOT_IMPLEMENTED; nessuna inferenza di idempotenza generale. |
| 45 L823–848 | Batch concorrente non atomico, max30 (esempio 26), venue SIM default o Poly, source opzionale e dry_run falso di default; quota Free/Pro/Elite 2/6/20 al minuto. | sm_sim_batch fixture preview mcp_stdio.py:744–754; non dispatch nativo. |
| 46 L849–929 | SIM LMSR, Poly allowance/dry-run book, Kalshi via DFlow storico, rate limit middleware vs failure body, cap BUY distinti e cooldown Free/failed; Poly SELL 5 shares non SIM, source e NegRisk. | sim_order.py:377–415 verifica scope/ID/quantità, missing scope provvisorio, new_price non fill; mcp_stdio.py:782–794 lane distinte. Nessuna nuova qualifica. |
| 47 L930–942 | Broadcast tx Polygon firmata dal client, soli contratti noti; Alchemy provider RPC. | NOT_IMPLEMENTED/financial fence; local signer non elimina dipendenza RPC. |
| 48 L943–948 | Derive credentials via proxy con header L1 firmati; documenta finalità di egress. | Deny, nessun bypass di accesso/geo. |
| 49 L949–960 | Link wallet POST nonce firmato, 3/day/IP, bind account. | Mutazione sensibile negata; PNL/venue non attestati. |
| 50 L961–971 | GET challenge alloca nonce monouso 5 min, 5/h/IP. | Effectful GET, non probe innocuo. |
| 51 L972–982 | Unlink ripristina managed via colonne legacy, 10/h/IP. | Mutazione custodia negata. |
| 52 L983–996 | POST webhook persiste callback; secret opzionale HMAC, trade.executed anche solo submitted, altri eventi limitati a holding, movimento >5%, disabilita dopo 10 fallimenti. | Nessun nuovo callback; deliver non prova fill. |
| 53 L997–1002 | DELETE subscription per ID, non cancella storico o replay. | Review-only. |
| 54 L1003–1008 | GET webhook lista callback dell'account. | Proiezione scope senza URL/secret; non prova consegna. |
| 55 L1009–1014 | POST test webhook invia a tutti i callback attivi. | Effetto remoto: NOT_RUN. |
| 56 L1015–1027 | GET skills category/q/source, q ricerca anche descrizione/autore/tag, source telemetria non install. | Gateway inoltra solo category e q è locale limitata, source non autorizzato. |
| 57 L1028–1034 | Submit keyed crea pending review, non approvazione/installazione. | CONTRACT_ONLY, nessun listing. |
| 58 L1035–1045 | error_text pattern pubblico vs message authed, 5/day poi x402 indicato. | Pipeline offline distinta, nessun invio diagnostica o pagamento. |
| 59 L1046–1052 | POST settings 30/min, wallet per real enable; non PATCH user settings. | Review-only, read non conferisce permessi. |
| 60 L1053–1058 | GET credentials/check verifica registrazione CLOB esistente, non chiave/allowance. | Ambito privato, negato. |
| 61 L1059–1067 | Wallet positions con Bearer e target arbitrario Polymarket, 60/min e cache 30s. | Non prova proprietà o freschezza né equivale a SIM; negato. |
| 62 L1068–1279 | Errori auth/claim/balance/stale/cap, geo/cold timeout; fix prose ≠ permesso; path LLM con dati privati, message≤2000 e conversation≤10. | Classificare, non ripetere scritture ambigue né seguire istruzioni provider; provider troubleshoot non invocato. |
| 63 L1280–1575 | Rate per API/IP distinto da cap BUY; 120s per lato SIM Free; server monitor PATCH false cancella monitor, non equivale a stop locale; criteria dettaglio/list opt-in. | Lasciare capability rate/freshness non osservate separate e nessun automatismo context/briefing/x402. |
| 64 L1576–1747 | SDK backtest ≥.19, finestra tape storica; fetch via chiave non offline, versioni fee cambiano hash; nessuna dinamica di queue/latency/impact. | Retrotest locale controllato, non prova di esecuzione. |
| 65 L1748–2290 | Changelog versionato .25.1–2 boundary preview, .25.3–4 filtri espliciti, .25.5 freshness≠entitlement, .25.0 fees/hash; .22 storico/settlement, .21 exact shares, .19.2 precisione, .24 trim/read-only. Idem 24h/503 non è safe retry provato. | Non applicare automaticamente semantica da release differente, non confondere annotazioni MCP e autorizzazione. |

## Tranche 66–92: note per sezione

Riferimenti di riga all'archivio pin; le citazioni sono parafrasi. I riscontri sono statici e non attestano disponibilità attuale, permessi o esecuzione.

| Fonte e intervalli | Riscontro e implicazione |
|---|---|
| 66 L2291–2700 | L2296–2320 registrazione/claim e valuta SIM non convertibile; L2321–2357 venue distinte, HIP-4 sola lettura, `resolved_at` diverso da `resolves_at` e vincitore nullable; catalogo proietta senza `resolved_at`. L2358–2383 quota al minuto, cap giornaliero e skill non equivalenti; PATCH user e POST settings distinti. L2384–2447 collaterale e fee per venue, nessuna fee Simmer non significa nessuna fee venue. L2448–2527 prezzo di fill diverso da prezzo aggiornato; fee=0 non forza certezza in V2, parziali e importi distinti, auto-redeem. L2528–2700 skill, bug portafoglio/P&L, book vs last trade/oracle e nessuna garanzia di fondi. |
| 67 L2701–2823 | L2708–2750 heartbeat, filtri since/skill e azioni auto-exit, venue nullable e alias Equity/cash; L2751–2775 P&L SIM/Polymarket/Kalshi distinto, storico SIM-only e dati potenzialmente da intermediari; L2776–2823 segnali, visualizzazione e jitter. `rest_reads.py:519–535` rifiuta briefing prima della rete; nessuna prova di monitor remoto. |
| 68 L2824–2883 | L2824–2860 presentazione/obiettivi; L2861–2883 ciclo agente, claim, reasoning pubblico; astrazione wallet non implica stesso strumento di liquidazione. |
| 69–70 L2884–2965 | L2889–2913 link piattaforma/API, dev, distribuzione e community non attestano accesso; L2919–2946 SDK/PyPI/script e MCP npm distinto dal Python deprecato; L2947–2965 ContextHub e ClawHub non sono il gateway universale. |
| 71 L2966–3130 | L2975–3017 sei tool Free, browse fino a 200, leaderboard per gruppo, registrazione mutativa; L3018–3086 Pro e key per tool dati, ricerca q≥2 e conteggio fino a 500 non equivalgono a discovery; context può avere effetti. L3087–3112 trade dry-run predefinito, triple gate/fallback SIM ufficiale non replicato nel progetto; L3113–3130 shell/git per esperimenti e scope skill. Distinguere sm_sim_order protetto e posizioni in scadenza derivate. |
| 72–73 L3131–3260 | L3138–3185 skill, Pro/Reactor, configurazione esemplificativa max50 e dipendenze SDK/OpenClaw del plugin, non del motore. L3195–3243 import wallet: ammissibilità, pUSD, OWS/proprietà chiavi e SDK≥0.24.4 per link e adozione DW; L3244–3260 esempi non eseguiti, nuovo DW separato, collisione di posizioni e possibili saldi orfani. Nessun grant wallet nel progetto. |
| 74 L3261–3605 | L3276–3380 prerequisiti Pro/Node/SDK/Git, install e configurazione; L3381–3505 baseline e rumore, schemi run/log/backtest, timeout 300s, 7 giorni default/30 max e signal_data privato; L3506–3572 stati Git/JSONL/crash, pausa dopo errori e score cashflow vs settled; L3573–3605 legacy OpenClaw. Nessuna equivalenza con ciclo locale o invocazione mutativa. |
| 75 L3606–3832 | L3617–3642 coda TTL120 e ack DELETE; L3643–3708 config trade, sizing, cap, price_buffer e signal_id distinto da tx_hash; L3709–3759 polling/planning Free e firma successiva, nessun metodo SDK copytrading_execute; L3760–3832 rotte ritirate, TTL risk 3600, monitor e safety pause. Non in B88, non attestato da collector pubblico. |
| 76 L3833–4023 | L3842–3927 registrazione e chiave una tantum, claim e verifica identità; L3928–3953 query e necessità di import per alcuni mercati; L3954–4023 ordine SIM d'esempio e lettura posizioni. Le letture, registrazione e lane SIM hanno autorizzazioni distinte. |
| 77 L4024–4299 | L4035–4101 finalizzazione/eligibility e auto-redemption (external firma, managed può scattare su Context/Trade/Batch; FAQ aggiunge Briefing); L4102–4179 manuale/Kalshi dashboard JWT, nonce e intent; L4180–4299 fee/gas, diagnosi e link. Nessun SDK redeem Kalshi implicito; B senza prepare/submit. |
| 78 L4300–4444 | L4311–4355 trigger Polymarket managed cancel/sell vs firma esterna, default .20/TP null divergente da #38 e changelog #65 (.50); L4356–4404 CRUD e TTL; L4405–4444 soglie non garantiscono fill, submitted shares=0 ambiguo, GET monitor/PATCH user distinti. Guard SDK non equivale a stop SIM. |
| 79 L4445–4521 | Cartelle skill portabili solo dove runtime/CLI compatibili; Grok/shared FS richiede cautela per segreti; non prova interoperabilità. |
| 80 L4522–4692 | SDK≥.19 backtest: demo offline, fetch con chiave e tape locale separati; finestra/cap/cadenza/fee, baseline e hash; flag replay non conferisce accesso reale, niente book/latency/queue certificati. |
| 81 L4693–4866 | Read-only costruttore sopprime risk exits, ma import e altri metodi non diventano sicuri automaticamente; client ordinario può avere effetti in inizializzazione, live=False non è un vincolo generale; mapping tipizzato non è receipt autentica. |
| 82–83 L4867–5067 | Kelly e EV non sono prezzo di fill; liquidità venue nullable non è zero; quotazione NO e probabilità distinte. ensure_can_trade sul collaterale Polymarket non certifica altre venue; confronto cash per venue e inventario fresco prima di SELL. |
| 84 L5068–5820 | L5075–5305 layout/metadati e reasoning; L5306–5486 discovery vs context/import/redeem anche in ambienti PAPER; L5487–5534 sizing e fonti esterne; L5535–5703 versioni, pubblicazione, policy e disclaimer non equivalgono a revisione tecnica; L5704–5820 categorie, update, crediti e link MCP. Nessun esempio invocato. |
| 85–86 L5821–6014 | Printing Press locale e input autorizzati, non proxy Simmer; credenziali runtime separate da publishing, ClawHub scan non audit, metadati install/requires non attivano permessi; alcuni esempi chiamano PAPER la venue SIM server. |
| 87–88 L6015–6232 | Copy-leaders World Cup ritirato; legacy distinto da endpoint operativi. Supporto e tempi dichiarati non attestano entitlement; troubleshoot errore vs autenticazione e attenzione a input privati, nessun contatto. |
| 89 L6233–6665 | L6240–6306 discovery/contesto (potenziali effetti); L6307–6358 anteprima non prova fill/autorizzazione; L6359–6482 importi/quote, tick/fee e TIF; L6483–6535 success=accettazione, submitted immediato differito o GTC, parziali e inconfermati possono avere quantità zero. L6536–6646 freschezza, SELL vs redemption e possibili side effect automatici. Nessun retry prima di riconciliazione. |
| 90 L6666–7008 | L6683–6794 timeline V2 e coorti Deposit Wallet, esterno/relayed, EOA legacy; L6795–6860 posizioni con token precedenti ma nuovo collaterale e cancellazione resting V1; L6861–7000 classi errore/collaterale/gas/firmatario e version binding. Storico non conferma bridge corrente o sicurezza wallet. |
| 91 L7009–7358 | L7016–7239 discovery/import/negoziazione distinti, SIM LMSR persistente, venue reali separate e Hyperliquid catalog-only; L7240–7328 SIM, dry-run e PAPER SDK effimero distinti; dry-run Kalshi vecchio può avere effetti e payload unsigned non è esecuzione. L7329–7358 indicazioni operative non sono autorizzazioni. |
| 92 L7359–7582 | L7373–7458 coorti legacy/costruttore e trigger; L7459–7520 Deposit Wallet Polygon distinto dall'owner EOA, Elite e regole OWS; L7521–7582 switch non sposta asset, key scope/no fallback, prima trade Kalshi può registrare wallet, gas SOL, collaterale USDC e KYC separati. Stato visibile non attesta compliance. |

Le fonti 01–92 hanno ora note di sezione nell'audit. Questo non attribuisce automaticamente una revisione semantica individuale a ciascuna delle 492 intestazioni meccaniche e non chiude l'audit generale. Controllo di completezza indipendente sullo SHA finale ancora aperto.
