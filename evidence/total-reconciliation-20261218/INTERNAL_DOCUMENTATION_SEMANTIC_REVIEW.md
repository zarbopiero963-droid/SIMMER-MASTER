# DOC-FUNCTIONAL · documentazione interna e codice su main

Tranche 8: 14 confronti mirati, pin `8e0814a`. Dalla frase al codice e viceversa. Non implica lettura completa degli altri documenti o certificazione runtime. Conservare storia, aggiungere ancore attuali; perimetro documentale fino al via libera del proprietario.

| Documento e codice | Esito e limite | PR collegata |
|---|---|---|
| ARCHITECTURE.md:5–18,30–45 ↔ mcp/http.py:122–185; operating_mode.py:16–31 | Descrive Simmer primario V2; separazione gateway/profili già presente, stream Polymarket diretto già parziale. Storico valido, non rappresenta il core #113 e non prova H24. | MP-CORE/R103 |
| DEPLOYMENT_PLAN.md:3–16 ↔ Dockerfile:9–10; ops/simmer-master.service:13–14 | Piano systemd/Windows/Docker vs launcher locale offline. Non dimostra Windows su host reale o H24 autonomo; restore non annulla fill upstream. | U-98-INSTALL/R103 |
| PROJECT_STATE.md:3–18 ↔ mcp_stdio.py:493; registri #112 B/C | Stato preimplementazione è snapshot V3/V3.1, non corrente. 137 gruppi non equivalgono a 97 tool gateway. #88/#97/A restano fonte corrente. | DOC-FUNCTIONAL |
| docs/OPERATING_MODE_BOUNDARIES.md:21–43 ↔ operating_mode.py:16–31 | Richiede mode esplicito e venue coerente. Metadata LIVE non è percorso operativo, READ_ONLY non autorizza azioni. | MP-CORE |
| docs/PAPER_MCP_INSPECTION.md:3–37 ↔ paper_mcp_stdio.py:27–63,75+; execution/paper.py:264 | MCP ispeziona ledger locale già esistente; execute interno non è tool e non fornisce prova provider. | C111-OWNSIM/FU-98-A |
| docs/PR06_OFFLINE_PREVIEW.md:3–20 ↔ execution/sim_preview.py:68–88+ | Preview richiede SIM/dry_run e controlla amount vs shares. Assenza di registrazione dichiarata era vera per il solo slice storico; oggi non prova assenza di gateway. | FU-98-B7 |
| docs/PR03_OFFLINE_SDK.md:3–33 ↔ adapters/sdk_read.py:226–240; rest_reads.py:539+ | Shim/fonte e SDK controllato via trasporto fixture sono prove distinte. Nessuna autorizzazione di rete o equivalenza client unrestricted. | FU-98-B7/MP-SIMMER-OPTIONAL |
| docs/SIM_PROVIDER_TRANSPORT.md:3–18 ↔ execution/sdk_sim_guard.py:18–86; rest_reads.py:61–104,226–243 | Lane SDK protetta distinta da REST fisso, opt-in STDIO e non HTTP nel contratto descritto. Auth e risposta autentica non provate dal test guard. | 102-C/MP-SIMMER-OPTIONAL |
| docs/SIM_RECONCILIATION.md:9–42,75–99 ↔ sim_reconciliation.py:141+; #110/#111 | Ack distinto da match univoco e conferma; durable claim locale non è idempotenza provider. Storico incompleto mantiene esito incerto, non causa retry. | FU-102-JD/102-C/C111-RESTORE |
| docs/PR_A_SIM_LIVE_HARD_BLOCK.md:21–83 ↔ execution/sim_kill_switch.py:48–113 | Kill switch locale fail closed, distinto da pausa remota e permessi; fixture storiche non costituiscono gate HRM nuovo. | HARD-FINAL/MP-CORE |
| docs/SIM_NATIVE_ARCHITECTURE.md:5–18 ↔ adapters/sdk_read.py:226–240, execution/sdk_sim_guard.py:18–86, rest_reads.py:61–104 | Equivalenza semantica da cercare, non default SDK nativo; guard diversi, non duplicati intercambiabili. | MP-CORE/MP-SIMMER-OPTIONAL |
| docs/SIM_AUTHENTIC_QUALIFICATION.md:10–22,88+ ↔ sim_reconciliation.py:141+; #110 | Ricevuta di invio non prova lo storico; corrispondenza da provider, esito cumulativo e saldo/posizione distinti. #87 storica non certifica 102-C. | 102-C/C111-RESTORE |
| docs/SIM_CONFIGURATION_POLICY.md:34–70,85–116 ↔ mcp_stdio.py:1045+ | Limiti legano intenti e namespace/journal/grant/kill switch, non ampliano entitlement. Preview, wallet e replay fixture non abilitano LIVE. | R101/102-C/HARD-FINAL |
| docs/SIM_GATEWAY_PREVIEW_VERIFICATION.md:5–8,39–45,69–124 ↔ integrations/agent37-sim-chat/account-pause.mjs:3+; execution/sim_preview.py:68–88+ | Anteprima account Node distinta dal SIM dry-run; campioni REST storici non qualificano il build gateway o una pagina incompleta. | FU-98-A/102-C/C111-RESTORE |

## Tranche 9 · altri 14 confronti mirati

| Documento e codice | Riscontro / accettazione | Piano |
|---|---|---|
| README.md:5–8,29,35,41–48,52,58–64 / pyproject.toml:13–16 | Quattro entry point installabili, non solo VPS/npm. Intestazione modello/host e link PROJECT_STATE storici; roadmap corrente #88/#97/E. PRESERVARE gate DEMO e SHA storico HARD. | DOC-FUNCTIONAL/U-98-INSTALL |
| docs/FASE2_ANALISI.md:5–19,24–55 / execution/batches.py | Endpoint /api/sdk/batch obsoleto vs /api/sdk/trades/batch non implementato; piano/reconcile fixture, non invio. Checkmark USD/order type non autorizza SIM/LIVE. | B7/FU-98-B1 |
| docs_it/01-integrazione-simmer.md:5–16 / events/feed.py; public-stream.mjs:9–10 | Eventi locali separati da stream Polymarket; webhook non fill e discovery non autorità. Riconciliare effetto context/briefing e timeout senza fallback. | R103/MP-CORE |
| docs/SIM_CONFIGURATION_MATRIX.md:12–34,42–49 / ops/rollback.py:39–55,66+; storage/checkpoint.py:30–51+ | Rollback replay pinned distinto da restore journal in ispezione; entrambi locali e non riaprono il provider. | MP-LEDGER/U-98-INSTALL |
| docs/SIM_DEV_CHECKPOINT.md:3–20,22–38 / rest_reads.py; storage/checkpoint.py:30–51 | Coda storica #90, non worker attivo; read history filtrata e restore scoped non H24. | C111-RESTORE/B7 |
| docs/SIM_NATIVE_GATEWAY_REGISTER.md:3–21,34–47 / mcp/registry.py; execution/sim_order.py | 24 famiglie/75% storici non 24 gate o 97 tool; discovery native non sostituisce grant sm_*. | B7/FU-98-A |
| docs/SIM_NATIVE_RESPONSIBILITY_REGISTER.md:3–5,21–28,36–46 / catalog.py:193–200; execution/batches.py | 28 responsabilità non 24 famiglie; GET history hours/interval, quota e adapter non equivalenti; batch offline separato. | B7/MP-SIMMER-OPTIONAL |
| docs/PROVIDER_CERTIFICATION.md:19–48,94–107,119–126 / sim_reconciliation.py:141+ | Ricevuta POST trade_id e id storico distinti; prova delle uguaglianze su provider richiesta, no resend. | 102-C/HARD-FINAL |
| TEST_MASTER_PLAN.md:5–31,56–68 / replay/backtest.py:8+; ops/rollback.py:39–66 | Gate V3 sono criteri non risultati; replay deterministico locale testabile senza Simmer, Atlas storico non è deploy attuale. | HARD-FINAL/U-98-INSTALL |
| docs/SIMMER_OFFICIAL_MCP_3_5_13.md:1–55 / universal.mjs:121–171 | Versione archivio 3.5.13 distinta da osservazione 3.5.14; discovery MCP e CLI non si sommano; futura verifica negotiate/effects. | FU-98-A/B7 |
| integrations/agent37-sim-chat/README.md:31–57,84–112,129–143 / universal.mjs:137–171 | Funzioni CLI locali, niente import dispatch e GET portfolio/posizioni non atomiche. Stream distinti da dati V2 o quote eseguibili. | FU-98-A/C111-INDEP |
| adapters/sites/README.md:3–8,19–28,30–51 / adapters/sites/worker/index.mjs:59+; mcp/http.py:183–185 | Worker translation è limitato, health v2026 front-door non prova gateway o OAuth/Android; prove owner/denied scope/revoca ancora separate. | U-98-INSTALL/HRM-05 |
| D_PROVIDER_CONTINUITY.csv:3–6,15–21 / public-stream.mjs:9–10; venues/kalshi.py:25 | Letture WS pubbliche dirette vs avviso Simmer; Kalshi quote fixture. Corretto separatore DEMO/#113, nessuna prova B/C. | C111-AVAIL/R104 |
| MASTER_REMAINING_PR_ROADMAP.md:47–66 / ops/rollback.py; storage/checkpoint.py | Dated baseline, nessuna addizione a E; backup/recovery riusabili ma non migrazione provider provata. | DOC-FUNCTIONAL/MP-LEDGER |

## Tranche aggiuntiva: governance storica, sicurezza e confini MCP

Verifica statica bidirezionale sul main `8e0814a`, nessun test o servizio invocato per questi riscontri. Le affermazioni storiche rimangono datate.

| Documentazione | Riscontro in main e limite |
|---|---|
| `docs/{IDENTITY,USER,SOUL,TOOLS,MEMORY}.md`, `docs/memory/2026-12-02.md`, `docs/openclaw-templates/openclaw-workspace-AGENTS.template.md:5–44,133–212` | Profili Atlas, memorie e template storici, non direttive attuali. MEMORY indica completamento di un ambito storico mentre TOOLS non registra MCP configurato. AGENTS §0.1 e `tests/test_agent_instruction_files.py:19–24,46+` non attribuiscono autorità ai template né comprovano deployment. |
| `docs/provider-certification/sim-write-authorization.example.json` | `tests/provider_certification/safety.py:104–166` e `test_catalog.py:63–67`: l'esempio è intenzionalmente rifiutato; legame a run/agente/mercato/lato/importo/cap/expiry/casi. Contratto del test ≠ permesso operativo. |
| `docs/security/financial_boundaries.md:5–10,12–38` | `financial_policy.py:14–24,56,75–95` e `mcp_stdio.py:738–741`: review non eseguibile; blocchi su segnali di firma/config. `test_pr19_profiles.py:39`, `test_pr26_review_boundary.py:18`. Piano Pro/managed storico non prova entitlement o dipendenza obbligatoria. |
| `docs_it/00-guida-audit.md:13–23` | `execution/sim_order.py:377–415`, `operating_mode.py:16–31`: SIM server, dry/PAPER e ack/fill distinti; eccezione autorizzativa odierna non divieto architetturale permanente. |
| `docs/SIMMER_OFFICIAL_FULL_AUDIT.md:5–16,96–110` e indice sorgenti JSON | 9/2/13 e 62 livelli sono storico delimitato. `execution/paper.py:264+` e `paper_mcp_stdio.py:27–63`: ledger simulato distinto dal PAPER upstream e MCP PAPER di lettura. Non qualificano SHA o continuità attuali. |
| `roadmap/GOVERNANCE.md:9–30`, `DELIVERY_SEQUENCE.md:5–24`, `HARD_MATH_QA.md:5–16` | Governance V3 storica separata da #88/E/#113 e precedenza root AGENTS; 100k combinazioni matematiche seedate non sono gate autentici. Nessun ADR formale censito come tale sul tree pin. |
| `roadmap/UNIVERSAL_PORTABILITY.md:3–33` | `mcp/http.py:122–185,197,233–256`, `storage/checkpoint.py:30–51` e Sites worker: componenti riutilizzabili, non qualifica PostgreSQL, Windows, TLS e continuità H24. OAuth locale health-only; scope LocalGrant e opt-in espliciti. CLI non è OAuth, R24 descrive obiettivo. |
| `integrations/agent37-sim-chat/PUBLIC_STREAM_REPLAY.md:3–10` | `public-stream.mjs:90–192,337–408,411+`: finestra fingerprint pari millisecondo limitata per token; conflitti di quantità richiedono snapshot; watermark al riavvio non è tape storico. Mancano evidenze di sequenza totale e compatibilità universale dei tetti. R103/C111-INDEP. |
| README bridge L114–126 | `stream-supervisor.mjs:19–102`: criterio documentabile ≥86400s, intervallo massimo/finale ≤90s, no stale/restart/gap e fino a 1500 righe; il lock appartiene al launcher, non al processo Node in isolamento. R103/HARD-FINAL. |
| README bridge L33–43 | `build_registry.py:27–111` inventaria e pinna le fonti, non abilita tool. `universal.mjs:121–165` valida oggetto/modalità/chiavi/obbligatorietà/oneOf al centro, tipi/range/enum e risposte dipendono anche dagli handler. B7/FU-98-A. |
| `audit/SM_DEC_0007_PROVIDER_PARITY.md:3–20` | `mcp_stdio.py:611–633,700–710,791–875`, `execution/sim_order.py:243–310,461+`: snapshot storico non riflette il wiring corrente SIM/close protetto; non promuovere a match transport o certificazione. Distinguere WS pubblico e WS provider storico bloccato. |
| `audit/SM_DEC_0007_SIM_IDENTITY.md:5–34+` | `rest_reads.py:344–393,418–441,510–539`: stessa rotta, scope distinto tra identità/letture/intento di scrittura ed endpoint potenzialmente effettuali. Il flag non dimostra l'origine storica del valore Atlas né autorizzazione. |
| `roadmap/HARD_REAL_MCP.md:3–42` | `mcp/http.py:122–185,233–256`, `mcp/registry.py:48–96`, registro HARD REAL: NOT_RUN del piano iniziale non sovrascrive le evidenze storiche, né loopback/registry attestano OAuth remoto, Android o deploy su Atlas. HRM-05/HARD-FINAL. |
| `GOOGLE_DRIVE_SETUP_GUIDE.md:3,26,83` e `SETUP_GOOGLE_DRIVE.md:3,31` | Guide Fase 0B/PrimeClaws con percorsi OpenClaw d'archivio; non sono prerequisiti per installazione autonoma del gateway. U-98-INSTALL. |

## Tranche 18 · documenti radice: risultati storici, contratto e gate

Confronto statico sul main `8e0814a`. Le ancore sorgente sono relative a `src/simmer_master/` ove non indicato. Nessun test upstream o verifica amministrativa GitHub eseguita.

| Documento | Evidenza bidirezionale e classificazione | Destinazione |
|---|---|---|
| `CHANGELOG.md:3–16,18–33` | `catalog.py:60–74,135+` distingue normalizzazione e pagina; non incorpora né promette l'inventario osservato 580→137 del 2 dicembre. `execution/sim_order.py:345–349,421–461` ha lane protetta distinta dal dry-run datato. **Storico**, non regressione della classificazione Correct Score né certificazione corrente. | MP-CORE; 102-C |
| `DOCUMENTATION_AUDIT.md:9–17,23–32,36–43` | **Snapshot**: preservare collisioni 90/92 pagine sul vecchio albero vs 92 nell'indice e 93 URL incl. OpenAPI; 57 risposte 200 con schema vuoto non sono conformità campo per campo. `mcp/registry.py:49–88` qualifica registry locale, non 19+5 upstream; B e C sono denominatori diversi. | B/C; MP-SIMMER-OPTIONAL |
| `EVIDENCE_PARITY.md:7–15,17` | **Contratto storico, limiti tuttora pertinenti**: `execution/sim_order.py:53–93,243–310` usa azione, amount/shares e lane SIM distinti; `execution/batches.py:110–180+` ha riconciliazione/anteprima, non POST provider batch. Nessuna deduzione di supporto GTD, atomicità Free, fee realizzata o webhook affidabile. | B; FU-98-B7; 102-C |
| `FUTURE_IMPLEMENTATION_PLAN.md:48–53` | **Piano proposto, scopo storico**: helper Hyperliquid/PMXT e UI preview non equivalgono a provider autonomi o scritture. `mcp/registry.py:49–88` separa schema/dispatch/effetti; i nomi di questo piano non sono criterio d'invocabilità. Tracciare le voci residue a B/C/E senza promuovere cataloghi a runtime. | MP-CORE; FU-98-A |
| `LOCAL_CLASSIFICATION_REVIEW.md:3–17` | **Censimento release congelate** (94 righe). `replay/backtest.py:8+` è replay del dataset ricevuto, non il run_backtest upstream con possibile fetch; `mcp/registry.py:49–88` non importa automaticamente tool e skill ufficiali. Il fallback diagnostico locale non dimostra POST riuscito. | C; MP-SIMMER-OPTIONAL |
| `MASTER_GAP_REGISTER_FOLLOWUP.md:7–17` | **Registro storico parzialmente superato**: F04 non è più codice solo fixture (lane `ProviderSimPost`, `execution/sim_order.py:345–349`); F02/F06 restano distinti da un ACK (`sim_reconciliation.py:141–175,209–242`); F05 resta preview/riconciliazione locale in `execution/batches.py:110–180+`. Nessun PASS autentico dedotto dal cambio di wiring. Per F01–F09 usare E_MAPPING/E_SEQUENCE_REVIEW, senza aprire doppioni. | E; FU-102-JD; 102-C |
| `MERGE_PROTECTION_PR02.md:3–20,24–28` | **Design non attivo nel testo**, non evidenza che gli otto contesti siano required. `.github/workflows/sim-live-hard-block.yml:25–46` e `provider-certification-offline.yml:25–32` dimostrano definizioni offline, non App review indipendente, merge queue o protezione attuale. Non trasferire verdict fra SHA. | HARD-FINAL; revisione finale #114 distinta |
| `SECURITY.md:6–18,20–39` | Da preservare il divieto di commit di segreti. **Percorsi ed esiti datati**: `credentials.py:46–82+` distingue oggetto credenziale e risoluzione del percorso; la tabella non è il contratto di tutti i launcher. Data dell'ultima assenza di vulnerabilità non prova lo stato corrente; nessun segreto letto. | U-98-INSTALL; HARD-FINAL |
| `STATUS_SUMMARY.md:3–12,14–27` | **Obsoleto come guida di stato**: privato/master/55 file è snapshot del bootstrap; `VERIFICATION_PR02.md:14` già distingue il successivo pubblico e la baseline autorizzata qui è main pin `8e0814a`. Nessun uso del percorso macchina storico come prerequisito. | A; U-98-INSTALL |
| `VERIFICATION_PR02.md:3–16` | **Evidenza autentica datata, non configurazione corrente**: 403 entitlement privato distinto da 403 di scope dell'integrazione; pubblico/lista vuota storico. I workflow offline attuali sono compatibili con questa distinzione, ma non dimostrano branch protection né attestatore amministrativo. | HARD-FINAL; verifica live GitHub prima del merge |

## Tranche 20 · installazione offline, hosting e registri storici

| Documento | Riscontro in main `8e0814a` e limite | Piano |
|---|---|---|
| `ops/portable/README.md:9–32,34–58,61–79` | `install.py:39–104` verifica manifest e insieme di wheel prima del venv, poi installa senza indice. `prove.py:15+` dimostra ciclo di replay sintetico; `.github/workflows/residual-r26-portability.yml:21,45,59–64` contiene target Linux/Windows e build senza rete dopo acquisizione pubblica degli input. Il digest runtime non è attestazione di filiera o installazione H24. `ops/windows/Run-OfflineReplay.ps1:1–18` è launcher locale, non servizio o installer Windows. | U-98-INSTALL |
| `ops/hosting/README.md:3–16,18–44` | `review_plan.py:33–67,70–101` valida profilo e digest, emette `deployable=false`, zero servizi/repliche/chiamate e prerequisiti mancanti. Workflow R28:36–48 esegue suite offline, non provisioning. Nessuna proprietà di hosting corrente o piano gratuito dedotta. R26 è prerequisito riproducibile, non prova dei target remoti. | U-98-INSTALL; HARD-FINAL |
| `audit/ARCHIVIO_PR_DOCUMENTALI.md:3–6` | Le due PR hanno tracciabilità storica in `GITHUB_PR_BODY_REVIEW.md`. Il documento indica l'antenato di develop a quella data, non il branch da cui partire oggi. L'artefatto Atlas non verificato resta fuori dai PASS. Conservazione, non nuova PR tecnica. | A; #88/#97 |
| `audit/ATLAS_RETTIFICA_PR02_PR08_STORICO.md:8–36,41–51` | 3 PASS/24 ERROR/4 NOT_AVAILABLE sono 31 tentativi/superfici del candidato storico; 107 sono test software, non chiamate MCP. `mcp/registry.py:49–88` e C tracciano il gateway corrente con profili/effetti diversi. Non trattare gli errori (scope, schema, auth, provider) come indisponibilità simultanea del provider oggi. | FU-98-A; HARD-FINAL |
| `audit/MASTER_NON_CONFORMITA.md:13–26,32–43` | A1: `pr12_tools.json` e `agents.py:12–17` descrivono e mappano il supplemento di contabilità locale, non Fleet remoto. A2: schema operativo distinto dal baseline; A3: B/C sono vista attuale, non i 137 contratti; A4/A6: HARD REAL e autenticazione restano separati; A5: verificare comandi effettivi nei workflow; A7: il pin non contiene cache Python tracciate; A8: fixture temporanee non equivalgono a recovery remoto. Esiti storici A1/A2/A5 non promossi a PASS candidato. | FU-98-A/B7; HARD-FINAL |
| `audit/MATRIX_REVIEW_V1.md:16–46,49–90,110+` | Conservare il rilievo Correct Score, non assumere che 5 esempi esauriscano il catalogo. `markets/score_provider.py:28–51` parte da market ID selezionati; `markets/correct_score.py:46–102` verifica e lega il gruppo: non cerca ogni evento. Fleet passa da C/B con vincoli locali e entitlement distinti, non dal badge storico di piano. La tassonomia V1 non sostituisce stati di integrazione e prova attuali. | FU-98-B7; MP-CORE |

## Tranche 23 · decisioni storiche, precedenza e registri di certificazione

Controllo sul main `8e0814a`. Le etichette ACTIVE nei documenti d'epoca non trasformano istruzioni superate in autorizzazioni attuali. Nessun aggiornamento della visibilità, dei permessi o della baseline storica.

| Fonte | Preservare | Distinguere nel perimetro corrente |
|---|---|---|
| `MASTER_DECISIONI_DEL_PROPRIETARIO.md:3–9,139–165`, SM-DEC-0001 | Separazione dei profili, quota/entitlement dimostrati, riserve e riconciliazione senza doppia allocazione. | Pro + wallet gestito era un profilo progettuale, non un acquisto. Ora Free/€0 e nessun wallet necessario al core (#113). `storage/portable_journal.py:75–138` esporta/ripristina ambito locale in ispezione; non attribuisce capitale provider. MP-CORE, MP-LEDGER. |
| `MASTER_DECISIONI_DEL_PROPRIETARIO.md:171–189`, SM-DEC-0002–0006 | Revoca del vincolo noreply ≠ permesso di pubblicare credenziali o identificativi. Una PR per volta e tracciabilità post-merge restano. | Niente integrazione su develop, nessuna deroga alla review indipendente della #114, nessuna promozione da fixture. Main è il riferimento; #88/#97 operativi, #2 preservata. Sviluppo successivo sospeso in attesa di approvazione esplicita, anche dopo l'eventuale merge della #114. |
| `MASTER_DECISIONI_DEL_PROPRIETARIO.md:191–230,231–348`, SM-DEC-0007/0008 | Fonte ufficiale per ogni capacità; separare prova client, scope e account; 24 gate con SHA e provenienza. | Crosswalk B/C e HARD REAL sono distinti; la presenza di `mcp/http.py` non dimostra ChatGPT Android, autenticazione remota o H24. Atlas è opzione, non prerequisito del core. HRM-05/HARD-FINAL. |
| `MASTER_DECISIONI_DEL_PROPRIETARIO.md:350–507`, SM-DEC-0009 | Test matematici ripetibili e avversariali, arrotondamenti e riconciliazione da trattare per ambiente. | `execution/sim_lifecycle.py:94–158,168–218` separa fill vincolato, round-trip e replay simulato. Correttezza offline non attribuisce P&L remoto e non sana una ricevuta incompleta. FU-98-B1/B4, MP-LEDGER, HARD-FINAL. |
| `MASTER_DECISIONI_DEL_PROPRIETARIO.md:508–625`, SM-DEC-0010/0011 | Copertura verificabile, inventari separati, portabilità, recovery e writer esclusivo. | 367/137 sono riferimenti baseline, non target per RC attuale; `storage/portable_journal.py:96–138` espone restore d'ispezione, non handoff operativo SQLite↔PostgreSQL. La precedente autonomia dopo la pubblicazione non supera il divieto corrente. U-98-HOST-RECOVERY, MP-LEDGER. |
| `MASTER_RECONCILIATION_REPORT.md:4–12,136–185` | Stato storico del merge #36, 505 chiavi e matrice d'asserzioni; 21 PR era piano datato. | 505 relazioni e 24 gate non si sommano ai 131 elementi C o alle 88 operazioni B; 0/24 dell'epoca non cancella le evidenze successive, né il corrente NOT_RUN conferma il candidato. Nessuna addizione di 21 a E. |
| `V31_CORRECTIVE_AUDIT.md:9–18,22–32,34–40` | Derivazioni di schema e casi negativi riproducibili sullo SHA storico, assenza di prova operativa dichiarata. | I 1.102 controlli negativi e i 102 archi sono della baseline, non del piano E corrente. Le protezioni effettive e la review si verificano sullo SHA finale. I metadati storici non sono riscritti o ripubblicati. |

### Audit storico Fase 5/5B: quali PASS sopravvivono come sole evidenze storiche

| Fonte su main | Requisito e confronto con codice | Disposizione corrente |
|---|---|---|
| `audit/phase-5/DUTCHING_INVESTIGATION.md`, Risultati / Implementazione / Classificazione | Campioni di gambe con rate limit, errore SELL e cashout parziale non dimostrano un paniere completato. La ripartizione fissa 60/40 è illustrativa, non un algoritmo di ritorno uniforme; la mera somma delle probabilità non garantisce copertura o esecuzione. `execution/dutching.py:23,70,121` distingue piano, maximin e riconciliazione fixture; `execution/dutching_optimal.py:38+` ottimizza sotto vincoli, non invia. | Storico/parziale. Nessuna certificazione di batch, uniformità del payout o cashout 100%; FU-98-B1/B4, R101 e 102-C secondo perimetro e autorizzazioni. |
| `audit/phase-5/SL_TP_INVESTIGATION.md`, Errore / Test / Conclusione | Risposta storica HTTP 400 `No wallet linked` al monitor, non a un ordine SIM. `risk/monitors.py:24–100` valuta osservazioni con scope/fixture; `risk/paper_exit.py:27+` decide uscite PAPER. | Distinguere comportamento osservato, dichiarazioni provider e ipotesi su altri piani: nessuna prova che collegare un wallet abiliti il monitor SIM. Nessun aggiornamento account. R101 e valutazione provider separata. |
| `audit/phase-5/STATE_CHECK.md`, §§1–6; `audit/phase-5/safety_check.md` | Stato di processi/strumenti e PASS operativi datati, con etichetta mista SIM/paper. La regola storica pausa→rifiuto universale non descrive più la SIM osservata (vedi `docs/SIM_GATEWAY_PREVIEW_VERIFICATION.md`, prove REST Piero e separazione della preview). | Evidenza storica limitata: non attesta H24 o casistica completa, né autorizza reset portafoglio o modifica pausa. R103 / 102-C/HARD-FINAL senza riusare i PASS storici. |
| `audit/phase-5b/REPORT_5A_5B.md`, inventario e Correct Score | I 580 mercati sono un campione storico; 137 etichette soccer dopo riclassificazione e 5 moneyline non sono prova di copertura esaustiva. `markets/correct_score.py:46–124` valida e lega un book strutturato; `sim_catalog_scope.py:63–131` normalizza righe e paginazione. Nessuna riclassificazione per solo titolo e nessuna equivalenza fra campo sorgente e capacità ufficiale d’importazione. | Evidenza di catalogo/dry-run, non ordini; rivalutare catalogo e copertura con scope, semantica del contratto e resume. Nessuna conclusione di assenza globale; R103 e piano B/C per integrazioni provider. |

## Tranche 25 · dossier storico SM-DEC-0010

I 12 README qui sotto sono letti sul main fissato; i test descritti appartengono alla baseline storica `5f618579`. I verificatori conservati su main non sono stati rieseguiti in questa tranche.

| Documenti sotto `evidence/reconciliation-0010/` | Controparte sul main e disposizione |
|---|---|
| `discovery/README.md`, `mcp-handlers/README.md` | `audit/reconciliation_discovery.py` e `audit/reconciliation_mcp_handlers.py` conservano la prova per profilo (storico: 8 profili, 86 nomi, di cui 47 dinieghi nel conteggio dei gestori). Il registro C traccia i trasporti attuali separatamente: una voce annunciata o un diniego corretto non è un tool provider invocato; non ereditare la classificazione storica di chiusura/ordine/dutching come verdetto corrente senza traccia in `mcp_stdio.py` e `policy.py`. FU-98-A, HRM-05. |
| `provider-source/README.md`, `sdk-semantics/README.md` | Verificatori `audit/reconciliation_rest.py`, `reconciliation_sdk_sources.py`, `reconciliation_sdk_families.py`. 88 rotte e 223 simboli storici misurano universi distinti; `rest_reads.py` e `adapters/sdk_read.py` non sono parità SDK e `ensure_can_trade` non è un invio. Expiring derivato da posizioni, leaderboard e briefing richiedono corrispondenza di rotta e policy nel registro B, non del nome. HEAD di riferimento del contratto B e 57 risposte 200 senza schema restano distinti dal pin SDK. MP-SIMMER-OPTIONAL, FU-98-A. |
| `sdk-test-mapping/README.md`, `assertion-disposition/README.md`, `semantic/README.md` | `audit/reconciliation_sdk_test_overlay.py`, `audit/reconciliation_last_assertions.py`, `audit/test_assertion_review.py` mantengono distinzione fra test esatto, candidato, helper e diniego. I 216 legami sono 160 simboli SDK non-client e 56 voci altre; non si sommano ai 258 test riesaminati. Il wrapper `pr17_worker_test.py` non è una nuova dichiarazione autonoma; x402 non autorizzato nel budget attuale. HARD-FINAL per copertura attuale, nessun PASS da candidate match. |
| `runtime/README.md` | Rapporto storico di job/commit con stesso tree: 283 esecuzioni e 258 dichiarazioni uniche (25 sovrapposizioni di discovery). Non è un'esecuzione corrente; il matching da log non prova copertura semantica, Atlas o provider. HRM-05/HARD-FINAL separati e rievidenza su SHA finale. |
| `closure-plan/README.md`, `acceptance-planning/README.md` | `audit/reconciliation_closure_plan.py` / `audit/reconciliation_acceptance.py`: test negativi MCP e 24 mock REST esatti storici non sono prova di scrittura né rapporto sul candidato. Le famiglie 12+8 e gli 8 rilievi Atlas non sono un conteggio di PR. Lo stato locale non sostituisce HRM-19/20; briefing/context non sono read-only per il solo verbo GET. Piano E e crosswalk HARD REAL prevalgono sugli stati storici, senza riaprire scope o spese. |
| `master-view/README.md`, `dossier/README.md` | `audit/reconciliation_master_view.py` e `audit/reconciliation_dossier.py`: 505 chiavi e 21 PR sono una fotografia di legami/roadmap, non si aggiungono ai denominatori B/C/E. Le 28 assegnazioni non prescrivono 28 PR. Non importare Pro/wallet come requisito del core o entitlement. Le lacune sul provider e quelle del core indipendente restano separate. |

## Tranche 27 · README di evidenza V3, per percorso

22 file sul main fissato; numerazione di specifica V3, non numerazione GitHub. Le note incrociano le capacità osservate con il crosswalk V3 già verificato e le rispettive superfici attuali. I README sono limiti di qualificazione, non nuove prove eseguite nel turno.

| Documento | Riscontro e limite | Collegamento E |
|---|---|---|
| `evidence/pr02/README.md` | Discovery quattro nomi e health pubblico da STDIO non sono attestazione Atlas. `mcp_stdio.py` e policy correnti vanno valutate per profilo, non ereditano il conteggio. | FU-98-A/HRM-05 |
| `evidence/pr05/README.md` | `storage/journal.py` e `storage/checkpoint.py`: digest e claim durevole locali; quattro crash storici non attestano idempotenza upstream o filesystem condivisi. | MP-LEDGER/U-98-HOST-RECOVERY |
| `evidence/pr06/README.md` | `execution/sim_order.py`: storico preview e mock, oggi corsia condizionata distinta. Precisione locale/cap di sviluppo non sono limiti del provider; ack non è conferma. | FU-102-JD/102-C |
| `evidence/pr07/README.md` | Le proiezioni `rest_reads.py` e la contabilità `sim_reconciliation.py` vanno qualificate separatamente. Le chiusure 2/2 sono fixture, non cashout o payout autenticati. | 102-C/FU-98-B4 |
| `evidence/pr08/README.md` | `markets/correct_score.py` e `execution/dutching.py`: esclusività ed esaustività delle gambe distinte; ripartizione, prezzo e fee sintetici non attestano SIM o copertura contrattuale. | FU-98-B1/R101 |
| `evidence/pr09/README.md` | `execution/sim_lifecycle.py`: scenari TIF, replace, batch e cancel offline, non equivalenza con SIM CLOB o atomicità Free. Ripristino fixture non è replay remoto. | FU-102-JD/102-C |
| `evidence/pr10/README.md` | `risk/monitors.py` e journal: osservazione P&L e riserva locale non azionano uscite; 0,20 e 0,50 confliggono nelle fonti, non sono default nuovi né entitlement. | R101/MP-LEDGER |
| `evidence/pr11/README.md` | Il replay a cursore non dimostra consegna exactly-once; HMAC fixture non è protocollo webhook qualificato. Il feed provider mancante non nega i WebSocket Polymarket diretti. Vedi crosswalk V3 PR11 e #103. | R103/FU-98-B7 |
| `evidence/pr12/README.md` | `storage/journal.py`: partizioni locali, riserve e P&L fixture non sono fondi separati o flotta nativa. Ripristino non libera budget ambiguo. | MP-LEDGER/R101 |
| `evidence/pr13/README.md` | `policy.py`: dinieghi e isolamento di test non dimostrano autenticazione remota o autorizzazione finanziaria. Le istruzioni storiche non estendono i permessi. | HARD-FINAL/MP-CORE |
| `evidence/pr14/README.md` | Replay locale (crosswalk V3 PR14) applica quote successive, fee modellate e all-or-none sul campione. Non riproduce code, fill parziali o tape ufficiale. | R101/MP-CORE |
| `evidence/pr15/README.md` | `mcp_stdio.py` e registry: consolidamento locale non aggiunge grant né ripete richieste dopo esito ambiguo. Latenza di errore STDIO non è round trip al provider. | FU-98-A/HRM-05 |
| `evidence/pr16/README.md` | `mcp/http.py`: loopback stateless con fixture non equivale a compatibilità remota, SSE o OAuth produttivo. I quattro tool storici non sono il registro C attuale. | HRM-05/U-98-INSTALL |
| `evidence/pr17/README.md` | Replay e restart su Linux/Windows/Docker in CI, sintassi systemd senza installazione: né boot reale né H24. Rimandare alle verifiche R103 e ai workflow del candidato. | R103/U-98-INSTALL |
| `evidence/pr18/README.md` | `audit/drift_report.py` e `audit/release_evidence.py`: confronto tra snapshot espliciti e pin del candidato non sono acquisizione live o release approvata. Benchmark sintetico non è SLA. | HARD-FINAL/C111-RESTORE |
| `evidence/pr19/README.md` | `wallet/registry.py`: roster logico non è API wallet, proprietà o disponibilità. 201 OpenAPI distinto dal 410 documentato per nuove registrazioni OWS legacy; nessuna alternativa automatica. | FU-98-B7/MP-SIMMER-OPTIONAL |
| `evidence/pr20/README.md` | `wallet/link_review.py` e `wallet/import_review.py`: challenge GET emette nonce, link/unlink e derivazione toccano stato/custodia. Reviewer locale non esegue né revoca credenziali. | FU-98-B7 |
| `evidence/pr21/README.md` | `wallet/approval_policy.py` e `wallet/typed_review.py`: envelope sintetico, non firma EIP-712, relay né approvazione on-chain. Controllo tick e SDK ufficiale non sono equivalenti. | HARD-FINAL/FU-98-B7 |
| `evidence/pr22/README.md` | `wallet/read_views.py` e `wallet/rewards.py`: P&L wallet reale non è SIM; campo assente non è zero. CLOB reward pubblico opt-in e test mock non dimostrano pagamento o permessi. | FU-98-B7/MP-LEDGER |
| `evidence/pr23/README.md` | `settlement/receipts.py` e `settlement/redemption_review.py`: receipt/redemption review non è riscossione. Dedup report per hash non si estende al submit; auto-redeem non è lettura. | C111-RESTORE/FU-98-B7 |
| `evidence/pr24/README.md` | `execution/combo_attribution.py` e `execution/combo_review.py`: catalogo e piano/attribuzione fixture non sono placement, cancellazione e regolamento. Nessuno stake/rendimento garantito. | FU-98-B7/HARD-FINAL |
| `evidence/pr25/README.md` | `venues/contract_matrix.py`, `venues/hyperliquid.py` e `venues/kalshi.py`: chiamata pubblica informativa e quote che costruiscono transazioni sono classi diverse. Kalshi fixture via Simmer non prova diretto o tokenizzato. | R104/MP-CORE |

## Tranche 28 · evidenze provider del 9 dicembre, confini e supersessioni

29 documenti sul main fissato; percorsi di codice relativi a `src/simmer_master/` salvo `audit/`. I PASS riportati restano campioni storici, non nuove esecuzioni o 24 gate correnti.

| Documento | Riscontro e limite | Collegamento E |
|---|---|---|
| `evidence/provider-coverage-20261209/CATALOGUE_PRICE_VOLUME_REVIEW.md` | `sim_catalog_scope.py`: 4 ricerche native, 20 righe e 3 campi a confronto; prova storica su `3e7e4191`, non profondità/eseguibilità. | FU-98-B7-PROJECTION |
| `evidence/provider-coverage-20261209/MASTER_CARD_ASSIGNMENTS.md` | Schede #88 riportano responsabilità e famiglie, non unità di lavoro indipendenti. Riutilizzare crosswalk V3 e righe E, senza aggiungere una PR per scheda. | DOC-FUNCTIONAL |
| `evidence/provider-coverage-20261209/MASTER_SEMANTIC_LEADERBOARDS_AND_PREVIEW.md` | `mcp_stdio.py` e `execution/sim_preview.py`: leaderboard individuale separata dai dati aggregati, preview tecnica non trade provider; non ricontare righe semantiche. | FU-98-B7/102-C |
| `evidence/provider-coverage-20261209/MASTER_TRACEABILITY.md` | Gli script `audit/reconcile_master_sources.py` e delle fusioni tracciano fonti e proposte, non runtime; alias e posizioni contraddittorie restano nel confronto B/C. | DOC-FUNCTIONAL |
| `evidence/provider-coverage-20261209/NAMED_GAPS_AND_LOCAL_SDK_STATUS.md` | `mcp/sdk_adapter_status.py`: nuovo nome storico locale senza chiamata, non abilita SDK o tool finanziari; compatibilità e configurazione distinte. | FU-98-A/MP-SIMMER-OPTIONAL |
| `evidence/provider-coverage-20261209/NON_REST.md` | Rischio upstream WS non espone un WS Simmer per cliente; polling alert, SDK combo, webhook e feed diretti hanno criteri distinti. | R103/FU-98-B7 |
| `evidence/provider-coverage-20261209/POST_SDK_STATUS_DISPOSITION.md` | `mcp/sdk_adapter_status.py` e policy: 52→51 era fotografia di nomi. Status rischio e adapter locale non implicano HTTP/SIM remoto. | FU-98-A/FU-98-B7 |
| `evidence/provider-coverage-20261209/PR87_BLOCKERS.md` | Gli esiti pubblici post-errore cloud non dimostrano continuità H24 né accesso autentico privato. Mantenere crosswalk HRM per build e ambiente. | HARD-FINAL/R103 |
| `evidence/provider-coverage-20261209/QUALIFICATION_EXPLICIT_SIM_READS.md` | `rest_reads.py`: esplicito SIM attivo, con prove negative di scope; leggere non implica un ordine, né portare il PASS precedente su ogni proiezione. | FU-98-B7-PROJECTION |
| `evidence/provider-coverage-20261209/QUALIFICATION_OPENCLAW_AND_RECONNECT.md` | Sessione OpenClaw e ripresa STDIO locali sul pin storico; non prova client Android/Claude né ripresa di servizio remoto dopo fault. | HRM-05/R103-RECOVERY |
| `evidence/provider-coverage-20261209/QUALIFICATION_SCOPE_AND_TIERS.md` | Account Free, venue esplicita e dinieghi delimitati non attestano gli altri tier. Primo ciclo osservato non è soak H24. | C111-AVAIL/HARD-FINAL |
| `evidence/provider-coverage-20261209/README.md` | Indice e rigenerazione dello snapshot non sono certificazione corrente, piano o acquisto. B/C restano distinti dal crosswalk HARD REAL. | DOC-FUNCTIONAL |
| `evidence/provider-coverage-20261209/SCOPED_SIM_CATALOGUE.md` | `sim_catalog_scope.py`: una pagina e finestra ufficiale condizionata, non enumerazione completa o fallback illimitato. | FU-98-B7-PROJECTION |
| `evidence/provider-coverage-20261209/SCOPED_SIM_CATALOGUE_ACCEPTANCE.md` | `sim_catalog_scope.py`: PASS storico per catalogo scoped e campioni, non prova dei campi opzionali assenti o di tutti i piani. | FU-98-B7-PROJECTION |
| `evidence/provider-coverage-20261209/SCOPED_SIM_CATALOGUE_REGRESSION.md` | Distinguere errore startup locale prima del dispatch dalla risposta `outcome_name` del campione corretto; niente falsa attribuzione provider. | FU-98-A/FU-98-B7-PROJECTION |
| `evidence/provider-coverage-20261209/SIM_BOOK_ARCHIVE_STDIO_SCOPE.md` | `sim_catalog_book_archive.py`: archivio owner privato aperto in locale in sola lettura, nessuna richiesta upstream o provisioning. | U-98-HOST-RECOVERY |
| `evidence/provider-coverage-20261209/SIM_BOOK_MONEY_MCP_OPT_IN.md` | `sim_catalog_venue_money.py`: proiezione monetaria ipotetica e schema opt-in; non unità del saldo, incasso o fee provider. | C111-OWNSIM/MP-LEDGER |
| `evidence/provider-coverage-20261209/SIM_BOOK_TRANSFER_AND_OPERATION_PREVIEW.md` | `sim_catalog_book_transfer.py` e `execution/sim_preview.py`: trasferimento locale con digest e preview offline, non ripristino upstream o invio. | U-98-HOST-RECOVERY/102-C |
| `evidence/provider-coverage-20261209/SIM_CATALOGUE_EXACT_IDS_ACCEPTANCE.md` | `sim_catalog_scope.py`: `not_returned_ids` non significa inesistenza. Separare limite IDs e paginazione/offset non attestati dalla singola osservazione. | FU-98-B7-PROJECTION |
| `evidence/provider-coverage-20261209/SIM_CATALOGUE_PRICE_VOLUME_SCOPE.md` | `sim_catalog_scope.py`: `external_price_yes`, volume e risoluzione sono descrittivi; eseguibilità e unità/aggiornamento richiedono altra evidenza. | R103/FU-98-B7-PROJECTION |
| `evidence/provider-coverage-20261209/SIM_CATALOGUE_RECOVERY_ACCEPTANCE.md` | `sim_catalog_recovery.py`: checkpoint firmato rilegge l'ancora; 0/0/5 e 10 mercati ricostruiti sono un episodio, non prova di totalità o failover. | R103-RECOVERY/U-98-HOST-RECOVERY |
| `evidence/provider-coverage-20261209/SIM_CATALOGUE_SCAN_ACCEPTANCE.md` | `sim_catalog_scan.py`: due pagine osservate e richieste invalide senza dispatch. Non dedurre inventario a tutti i tag o finestre. | FU-98-B7-PROJECTION |
| `evidence/provider-coverage-20261209/SIM_HYPOTHETICAL_STAKE_AND_TRANSFER.md` | `sim_catalog_book_math.py` e `sim_catalog_history_transfer.py`: modello e restore Linux con hash e campione non sono fattibilità del fill né mobilità multiprovider certificata. | C111-OWNSIM/U-98-HOST-RECOVERY |
| `evidence/provider-coverage-20261209/SIM_MARKET_LOCAL_ARCHIVE_ACCEPTANCE.md` | `sim_catalog_history_archive.py`: catture sovrapposte e dedup locale nel campione; non riproduce uno storico completo del provider. | R103-RECOVERY/MP-LEDGER |
| `evidence/provider-coverage-20261209/SIM_MARKET_NATIVE_VENUE_BOOK_ACCEPTANCE.md` | `sim_catalog_polymarket_book.py`: profondità per due token nel campione; istanti non simultanei e book esterno non è quotazione eseguibile SIM. | C111-INDEP/R103 |
| `evidence/provider-coverage-20261209/SIM_MARKET_OBSERVATIONS_ACCEPTANCE.md` | `sim_catalog_observations.py`: dettaglio e 7 punti nell'intervallo osservato; `provider_offset_not_attested` non è precisione temporale né profondità. | FU-98-B7-PROJECTION/R103 |
| `evidence/provider-coverage-20261209/SIM_MARKET_PROVENANCE_AND_BOOK_PILOT.md` | `sim_catalog_observations.py` e `sim_catalog_polymarket_book.py`: campione pilota pubblico e metadati di acquisizione non equivalgono a tool qualificato o timestamp nativo. | C111-INDEP/R103 |
| `evidence/provider-coverage-20261209/SIM_MONETARY_UNITS_OFFLINE.md` | `sim_catalog_venue_money.py`: lordo, slippage, fee e netto sono distinti; fee ignota mantiene netto ignoto, non si tratta come zero. | C111-OWNSIM/MP-LEDGER |
| `evidence/provider-coverage-20261209/SIM_NOTIONAL_AND_ONE_SHOT_COLLECTOR.md` | `sim_catalog_history_archive.py`: raccolta bounded con `not_due` alla seconda invocazione prova budget del campione, non scheduler H24; notional teorico non è un eseguito. | R103/C111-OWNSIM |

## Tranche 29 · contratti interni e residui storici

32 file già presenti su main. Sorgenti relative a `src/simmer_master/` salvo `audit/`. La corrispondenza dei README è statica e non riesegue i proof pack o i test citati.

| Documento | Riscontro e limite | Collegamento E |
|---|---|---|
| `contracts/catalog/README.md` | Matrice PR04 di query/risposte prevista, non politica vigente: `rest_reads.py` e `sim_catalog_scope.py` portano solo proiezioni; context/holders distinti da pagine e leaderboard aggregata. | FU-98-B7-PROJECTION |
| `contracts/mcp/CONTRACT_POLICY.md` | `mcp/registry.py` e `policy.py`: schema di input/output, hints e controllo effettivo distinti; governance V3.1 non converte un contratto bloccato in tool abilitato. | FU-98-A/FU-98-B7 |
| `contracts/mcp/README.md` | Registry e C mantengono separati contratti candidati, control plane e tool. Output fittizio di progetto non è risposta upstream osservata. | FU-98-B7 |
| `contracts/mcp/UPSTREAM_RESPONSE_REVIEW.md` | 57 risposte 200 senza schema sono lacune di specifica, non oggetti vuoti. B e `OPENAPI_FIELD_GAPS.md` separano prosa, proiezione, status e prova runtime. | FU-98-B7-PROJECTION |
| `evidence/residual-r01/README.md` | `rest_reads.py` e policy: identità/flag non bastano; briefing e context possono avere effetti secondo fonte archiviata, quindi non abilitati perché GET. | MP-SIMMER-OPTIONAL/FU-98-A |
| `evidence/residual-r02/README.md` | `adapters/sdk_read.py`: richieste scope/date/paginazione e pin dell'archivio non equivalgono a interoperabilità dell'intero SDK 0.27.3. | FU-98-B7-PROJECTION |
| `evidence/residual-r03/README.md` | `markets/correct_score.py`, `sim_catalog_scope.py`: provenienza e matching esplicito, non quota pre-match eseguibile o correttezza dedotta dal tag del catalogo. | R103/FU-98-B7-PROJECTION |
| `evidence/residual-r04/README.md` | `markets/import_review.py`: `ALREADY_PRESENT`/assenza osservata e bozza non autorizzano POST. Nessun dispatcher di import implicito. | FU-98-B7 |
| `evidence/residual-r05/README.md` | `storage/journal.py`, `sim_reconciliation.py`: claim locale e lettura dopo restore, senza reinvio; non idempotenza server o trasferimento dell'account. | FU-102-JD/MP-LEDGER |
| `evidence/residual-r06/README.md` | Journal e policy: isolamento degli intenti e budget locale non dimostrano fondi segregati o piano effettivo. Non convertire stato UNVERIFIED in entitlement. | MP-CORE/MP-LEDGER |
| `evidence/residual-r07/README.md` | `execution/sim_order.py`: qualifica storica mock/fixture e lane oggi condizionata. No fallback LIVE e nessuna conferma economica da solo ack. | 102-C |
| `evidence/residual-r08/README.md` | `execution/sim_lifecycle.py`: batch/replace/cancel fixture non attestano disponibilità upstream, atomicità o replay server. | FU-98-B1/FU-98-B3/FU-98-B4 |
| `evidence/residual-r09/README.md` | `sim_reconciliation.py` e `settlement/receipts.py`: prova software e resoconto di cashout distinti da posizione chiusa, payout o settlement autenticato. | 102-C/C111-RESTORE |
| `evidence/residual-r10/README.md` | `execution/dutching_optimal.py` e `execution/dutching_reprice.py`: ottimizzazione e riprezzatura locale non garantiscono esiti, fill o invio multi-leg. | FU-98-B2/R101 |
| `evidence/residual-r11/README.md` | `risk/monitors.py`: valutazione locale e monitor server-side distinti. Una fixture di rischio non è una configurazione o un'uscita SIM autentica. | R101/FU-98-B5+B6 |
| `evidence/residual-r12/README.md` | Replay/cursore non sono websocket provider né exactly-once. Il riscontro sul feed diretto è lane distinta in #103. | R103/R103-RECOVERY |
| `evidence/residual-r13/README.md` | `replay/experiments.py`: pin del tape e piano fisso ripetibile, storico dichiarato non certifica provenienza o workflow upstream autoresearch. | R101/FU-98-B7 |
| `evidence/residual-r14/README.md` | Moduli `wallet/` e `execution/combo_review.py`: evidenze aggregate/normalizzate, non quote eseguibili né proprietà o autorizzazione. | FU-98-B7 |
| `evidence/residual-r15/README.md` | `settlement/receipts.py`: chiusura/void locale senza riuso automatico del capitale; nessun saldo provider confermato. | MP-LEDGER/C111-RESTORE |
| `evidence/residual-r16/README.md` | `execution/combo_attribution.py` e `venues/contract_matrix.py`: attribuzione ed equivalenza tipizzata non attestano commissioni o atomicità del provider. | FU-98-B7/R104 |
| `evidence/residual-r17/README.md` | `mcp/http.py` e registry: scope per grant nel profilo di test, non esposizione remota o rete del provider; niente concessioni tramite fixture. | HRM-05/U-98-INSTALL |
| `evidence/residual-r18/README.md` | `ops/qualification.py`: restore/replay e regressione Windows documentati, non soak presso provider; riavvio di processo diverso da boot e H24. | R103-RECOVERY/U-98-HOST-RECOVERY |
| `evidence/residual-r19/README.md` | `audit/r19_hard_suites.py`: 10 suite software distinte da 24 gate operativi; concorrenza mock e copertura statica non sostituiscono run provider. | HARD-FINAL |
| `evidence/residual-r20/README.md` | Gate di identità candidato e profilo privato locale validano artefatto e confini; non sono sessione ChatGPT remota o qualifica cross-client. | HRM-05/HARD-FINAL |
| `evidence/residual-r21/README.md` | `audit/r21_campaign.py`: prepara/storicizza i prerequisiti; non promuovere output locale da `sm_get_health` o wheel verificata a revisione indipendente. | HARD-FINAL |
| `evidence/residual-r22/README.md` | Revisione riproducibile con pin SDK e stati storico/unsupported, non stato operativo corrente. Verifiche nuove legate al candidato via crosswalk HARD REAL. | HARD-FINAL/FU-98-B7 |
| `evidence/residual-r23/README.md` | `storage/portable_journal.py`: portabilità locale in quarantena non consegna risorse attive tra host; preservare ambiguità e nessun reinvio. | MP-LEDGER/U-98-HOST-RECOVERY |
| `evidence/residual-r24/README.md` | `mcp/http.py`: evidenza confine locale non prova connettori/tunnel, privacy runtime di terzi o mancato dispatch con provider vero. | HRM-05/U-98-INSTALL |
| `evidence/residual-r30/README.md` | REST/SDK/MCP osservati restano corsie separate; 403 da solo non identifica ruolo/piano/scope. Non segnare equivalente un tragitto diverso. | FU-98-A/FU-98-B7-PROJECTION |
| `evidence/residual-r32/PRIVATE_SIM_CONTRACT_REVIEW.md` | `rest_reads.py` e test contratto private SIM: `agents/me` distinto da gruppo JWT e la posizione scoped via API key non sostituisce ogni funzione wallet. | FU-98-B7-PROJECTION |
| `evidence/residual-r32/SDK_PUBLIC_ROUTE_INVENTORY.md` | Le sette route lette non ereditano copertura dall'SDK 0.27.3; lo stub health nel server replay è locale e il version-check è una verifica separata. | FU-98-B7 |
| `evidence/residual-r32/SDK_VERSION_FIXTURE.md` | Fixture version-check: forma e versione riprodotte offline senza attestazione di compatibilità lato server o inizializzazione client corrente. | FU-98-B7 |

## Tranche 30 · audit storici, QA e handoff client

28 percorsi su main; sorgenti relative a `src/simmer_master/` salvo indicazione. Le descrizioni storiche non costituiscono comandi da eseguire o autorizzazioni.

| Documento | Riscontro e limite | Collegamento E |
|---|---|---|
| `audit/phase-4-bis/REPORT.md` | Riepilogo Atlas F4B: affermazioni su trading SIM e monitor restano testimonianza storica del profilo; verificare ricevute e scope secondo `sim_reconciliation.py`, senza riciclare il PASS. | 102-C |
| `audit/phase-4-bis/SUMMARY.txt` | Sintesi F4B separa operazioni dichiarate e non completate; il campione catalogo 50 non è esaustivo. Vedi `sim_catalog_scan.py`. | FU-98-B7-PROJECTION |
| `audit/phase-4-bis/report.md` | File segnaposto senza risultato autonomo; rinviare la lettura al REPORT della stessa cartella, senza contarlo come prova. | DOC-FUNCTIONAL |
| `audit/phase-4-bis/safety_check.md` | Checklist safety F4B, non una suite rieseguita. La condizione storica sulla pausa non sostituisce la policy attuale per SIM esplicito. | 102-C |
| `audit/phase-4/REPORT_FINALE_FASE4.md` | Relazione F4 descrive operazioni e cashout su una configurazione storica: `live=True` citato non prova né venue reale né autorizzazione corrente; nessun PASS senza ricevute e contabilità correlate. | 102-C/C111-RESTORE |
| `audit/phase-4/SUMMARY.txt` | Riepilogo F4 rinvia ad artefatti d'epoca; portafoglio e cap di piano osservati non dimostrano scope/limiti di oggi. | C111-AVAIL |
| `audit/phase-4/report.md` | Note incrementali F4 contengono stato sia in corso sia completo: usarle come cronologia, non come nuovo run o contratto del rate limit. | DOC-FUNCTIONAL |
| `audit/phase-5/CHECKPOINT.md` | Checkpoint F5 conserva contesto e prossimi passi, non costituisce permesso; non eredita reset, wallet o operatività. | DOC-FUNCTIONAL |
| `audit/phase-5/REPORT.md` | Rapporto F5 separa PASS di base e blocchi; rileggere dutching e SL/TP accanto alle schede storiche già tracciate. Benchmark SDK locale non misura H24. | R101/R103 |
| `audit/phase-5/REPORT_FASE5.md` | Sintesi F5 alternativa: stato parziale e voci bloccate si deduplicano con REPORT, non aggiungono casi certificati. | DOC-FUNCTIONAL |
| `audit/phase-5/SUMMARY.md` | Riepilogo F5: campione mercati e benchmark non sostituiscono lettura autenticata corrente, completezza del catalogo o precisione cashout. | FU-98-B7-PROJECTION/102-C |
| `audit/phase-5/report.md` | File segnaposto F5 senza risultati utilizzabili; conservare senza duplicare il rapporto. | DOC-FUNCTIONAL |
| `audit/phase-5a/summary.txt` | Nota breve F5A, non report finale. Per la riclassificazione e i limiti vedere `audit/phase-5b/REPORT_5A_5B.md` già tracciato. | DOC-FUNCTIONAL |
| `evidence/authorized_receipts/README.md` | `mcp/review_gateway.py`: ricevuta locale per review non implica un ordine, anche se il profilo si chiama authorized; test isolati non sono OpenClaw/provider. | FU-98-A/102-C |
| `evidence/consolidation/README.md` | Consolidamento Atlas V32 e seed della matrice sono storici; A6 restava senza collaudo provider. I verificatori conservati non sono esecuzioni correnti. | HARD-FINAL |
| `evidence/correct-score/README.md` | `markets/correct_score.py`: binding degli ID e ammissibilità SIM non garantiscono esaustività, pricing o disponibilità attuale. | FU-98-B7-PROJECTION |
| `evidence/dutching-optimal/README.md` | `execution/dutching_optimal.py`: maximin esatto con controllo indipendente offline, non previsione, slippage, profitto o ordine. | R101/FU-98-B2 |
| `evidence/math-qa/README.md` | Corpus HARD_MATHEMATICAL fissato: fixture con regole/precisione, non pricing e commissioni fornitore; riuso per simulatore e test HARD. | C111-OWNSIM/HARD-FINAL |
| `evidence/maximin-mcp/README.md` | `execution/dutching.py`: verificato il piano fixture maximin con journal PREPARED e rifiuto non-dry-run, non trasporto provider. | FU-98-A/FU-98-B2 |
| `evidence/parity-priority/README.md` | Tranche SM-DEC-0007 con `REVIEWED_STATIC` e `TO_REVIEW`, non denominatore corrente B/C o dimostrazione di parità operativa. | FU-98-B7 |
| `evidence/venue-fees/README.md` | Fee separate per venue, dichiarazioni documentali non prova di costo osservato o cashout. Non colmare i campi ignoti con zero. | MP-LEDGER |
| `qa/atlas/README.md` | QA Atlas descrive intake locale firmato, non un server MCP o GitHub App. La unit `ops/atlas.service` non è prova di deploy, iscrizione o dipendenza obbligatoria. | U-98-INSTALL/MP-CORE |
| `qa/pr05_fixture/README.md` | Fixture PR05 interrompe processo dopo commit: esercita il journal, non perdita di nodo, riavvio VPS o ripetizione sicura di una mutazione. | U-98-HOST-RECOVERY |
| `qa/pr07_fixture/README.md` | Fixture PR07 per portafoglio/settlement locale, non dimostra saldo, accredito o cashout osservato dal provider. | 102-C |
| `tests/openclaw/GITHUB_HANDOFF_SPEC.md` | Spec GitHub handoff Atlas è disegno non implementato/certificato: SHA, suite e autenticazione devono essere dimostrati; non riapre automazioni. | HRM-05/HARD-FINAL |
| `tests/openclaw/INDEPENDENT_AUDIT_HANDOFF.md` | Handoff di revisione indipendente: transcript, ruoli e scope non coincidono con una review già pubblicata sullo SHA finale. Float di coda H24 storico non attivo. | HARD-FINAL/HRM-05 |
| `tests/openclaw/QUALIFICATION_PLAN.md` | Piano di qualifica OpenClaw: locale, staging e scrittura autorizzata sono gate distinti. I not-run storici non sono PASS, e Atlas resta opzionale secondo #113. | HRM-05/102-C |
| `tests/openclaw/pr16/README.md` | PR16 di qualifica esterna differita: health loopback e test fixture non attestano HTTPS esterno, client remoto o concessione di grant. | HRM-05/U-98-INSTALL |

## Tranche 31 · governance, snapshot, template e laboratori restanti

Pin main `8e0814a`; 23 documenti più 5 template senza traccia specifica precedente. I template sono dati non vincolanti; i notebook sono stati ispezionati come testo/JSON, senza eseguirne le celle.

| Documento | Riscontro e limite | Collegamento E |
|---|---|---|
| `AGENTS.md` | Governance corrente: §§0/4/7–9/20/27 vincolano main, revisore distinto, prove e progressi; nessun ulteriore documento può concedere permessi. | DOC-FUNCTIONAL |
| `MASTER_ROADMAP.md` | V3/V3.1 e addenda per scope, provider e client restano requisiti storici. Pro/wallet iniziale non è entitlement o prerequisito del core #113; applicare decisioni più recenti e crosswalk E. | MP-CORE/MP-SIMMER-OPTIONAL |
| `MATRIX_MASTER.md` | R33 distingue grant locale, REST e SDK; scrittura condizionata e revoca in `mcp_stdio.py`/journal non equivalgono a prova del provider o dei client remoti. | FU-98-A/102-C |
| `ROADMAP.md` | Cronologia delle fasi e priorità storiche, non sostituisce #88/#97 o la sequenza E. Nessun criterio storico autorizza cambio account o sviluppo immediato. | DOC-FUNCTIONAL |
| `acquisition_manifest.md` | Manifest originario di acquisizione: conserva provenance e perimetro di ricerca; non prova analisi semantica o parità. Verifica mirror distinta dal censimento fonti. | DOC-FUNCTIONAL |
| `benchmarks/README.md` | Indice di benchmark V3 senza risultati propri; le misure effettive vanno collegate a pin e metodo dei report, non a questo indice. | HARD-FINAL |
| `docs/IDENTITY.md` | Profilo Atlas come template storico, non identità, credenziale o istruzioni correnti (§0 di AGENTS.md). | NOT_APPLICABLE |
| `docs/MEMORY.md` | Memoria Atlas storica: le affermazioni di progetto completo non sono verdetti per main, non prevalgono su #88 e sul crosswalk HARD REAL. Non riutilizzare dati personali o percorsi del template. | NOT_APPLICABLE |
| `docs/SOUL.md` | Profilo di stile generico, non contratto o autorizzazione operativa; AGENTS.md §0 ne limita l'uso. | NOT_APPLICABLE |
| `docs/TOOLS.md` | Note strumenti Atlas, configurazione e comandi di un ambiente storico: nessuna prova di tool abilitati sul candidato. | NOT_APPLICABLE |
| `docs/USER.md` | Profilo non vincolante; nessuna decisione del proprietario o prerequisito tecnico estratto. | NOT_APPLICABLE |
| `evidence/PR02_DEVELOPMENT.md` | Gate integrazione PR02 d'epoca: le fixture sono prove software e il branch di sviluppo citato non sostituisce main. Handoff remoto non acquisito qui. | FU-98-A/HRM-05 |
| `evidence/README.md` | Indice generale dei fascicoli, non un'autonoma attestazione di codice, CI o provider. | NOT_APPLICABLE |
| `evidence/reconciliation-0010/runtime/HRM-05-client-gate.md` | Checklist prerequisiti ChatGPT: accesso client e configurazione non sono un `tools/call` osservato. Conservare separazione HRM-05/release provider. | HRM-05 |
| `evidence/reconciliation-0010/sdk-semantics/client-review.txt` | Tabella storica dei 63 metodi client: statico, helper e rami negati distinti dalle proiezioni correnti in `adapters/sdk_read.py`; non nuovi tool MCP. | FU-98-B7/FU-98-B7-PROJECTION |
| `evidence/total-reconciliation-20261218/A_MASTER_EXECUTION_STATE.md` | Snapshot A sulla base della #112: 67/88 nominali e 24 callabili sono classi statiche. Nessuna autorizzazione 102-C; rileggere piano e #88 come proposta corrente. | DOC-FUNCTIONAL |
| `evidence/total-reconciliation-20261218/E_MAPPING.md` | Crosswalk F01–F09, R22–R30+, #111 e M01–M18: più collegamenti a una stessa lacuna non sono più PR. Relazione con E e revisione della sequenza, nessun bypass di dipendenze. | DOC-FUNCTIONAL |
| `evidence/total-reconciliation-20261218/PROGRESS_REGISTER.md` | Registro al pin main di partenza: D-O6 documentale, B/C non verificate da questa sessione del report; preservare cronologia e leggere gli aggiornamenti della #114 a parte. | DOC-FUNCTIONAL |
| `evidence/total-reconciliation-20261218/README.md` | Report #112: 27,3% classifica chiamabilità statica, non autenticità; correggere denominatore MCP via C e mantenere snapshot e campioni storici distinti. | DOC-FUNCTIONAL |
| `labs/colab/R31_LAB_PHASES.md` | Piano Colab R31/R32: prova HTTP pubblica locale e progresso di laboratorio non equivalgono a deployment, riavvio VPS o accesso privato Android. | HRM-05/U-98-INSTALL |
| `labs/colab/README.md` | Guida Colab separa Python, REST, MCP e offline. Segreti opzionali del proprietario non autorizzano questa sessione a leggerli; il catalogo dei test non è un run. | FU-98-A/HARD-FINAL |
| `labs/colab/SIMMER_LAB_UNICO.ipynb` | Notebook integrato (JSON letto senza esecuzione): fasi REST, MCP/SDK, download report e HTTP pubblico con consensi separati. Pin e controlli locali non sono attestazione provider o CI del candidato. | FU-98-A/HARD-FINAL |
| `labs/colab/SIMMER_MASTER_MCP_TEST_CENTER.ipynb` | Notebook Test Center (JSON statico): selezione offline vs lettura protetta e riuso report. Conferma nel notebook diversa dal presente audit; nessuna chiamata eseguita. | FU-98-A/HRM-05 |
| `labs/colab/SIMMER_SWEEP_REST.ipynb` | Notebook sweep REST (JSON statico): conferma predefinita falsa, scope di lettura. Non promuovere HTTP osservato da un eventuale sweep a prova MCP/SDK o di provider write. | FU-98-B7-PROJECTION |
| `labs/colab/SIMMER_TROVA_AGENT_ID.ipynb` | Notebook diagnostico (JSON statico): GET identità e flag informativo, non prova isolamento o permesso di account. Nessuna acquisizione di dati o chiavi. | MP-SIMMER-OPTIONAL |
| `manifest_acquisition_v2.md` | Manifest v2 distingue fonti acquisite, attese e piani. Non chiude copertura funzionale; gli indici e mirror non si addizionano alle 92 fonti storiche. | DOC-FUNCTIONAL |
| `roadmap/DELIVERY_SEQUENCE.md` | Sequenza storica V3, prima fetta end-to-end e stage-gate. Incrociare il piano E senza trasformare ogni vecchio numero di specifica in una PR futura. | DOC-FUNCTIONAL |
| `roadmap/HARD_MATH_QA.md` | Gate matematici distinguono precisione, simulazione e prova autentica; fixture non attestano commissioni/costi provider o esecuzione. Riuso nei test HARD e nella contabilità. | HARD-FINAL/MP-LEDGER |
