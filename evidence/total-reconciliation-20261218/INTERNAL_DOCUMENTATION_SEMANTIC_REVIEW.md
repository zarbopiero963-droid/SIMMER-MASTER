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
