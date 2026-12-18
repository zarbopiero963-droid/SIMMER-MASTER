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
