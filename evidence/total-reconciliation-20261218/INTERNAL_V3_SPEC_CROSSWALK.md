# Schede esecutive V3 → implementazione corrente e piano E

Riconciliazione **statica** delle 26 schede numerate e del loro indice in `roadmap/pr_specs/`, sul main `8e0814a`. Questi numeri storici non sono i numeri GitHub né le righe residue E. Conservare le condizioni di accettazione originarie, ma nessuna schedulazione o certificazione viene ereditata dall'etichetta della scheda. Sorgenti relative a `src/simmer_master/` salvo indicazione.

| Scheda | Riscontro in main (dal requisito al codice, e limite del codice rispetto alla scheda) | Residuo nel piano E |
|---|---|---|
| PR01 policy/contratti | `policy.py`, `financial_policy.py`, `mcp/registry.py`: schemi, scope ed effetti distinti; inventario canonico storico non dimostra dispatch attivo. | FU-98-B7, MP-CORE |
| PR02 REST/MCP/Atlas | `rest_reads.py`, `mcp_stdio.py`, `ops/atlas.service`: gateway e unit file non attestano H24 su Atlas; Atlas non è dipendenza del futuro core. | FU-98-A, U-98-INSTALL |
| PR03 parità SDK | `adapters/sdk_read.py`, `mcp/sdk_adapter_status.py`: adapter esplicito, non parità di tutta la firma SDK né autorizzazione di scrittura. | FU-98-B7, MP-SIMMER-OPTIONAL |
| PR04 catalogo/sport/prezzi/import | `catalog.py`, `markets/import_review.py`: quote e controllo import distinti; descrittore SIM non prova che l'import sia avvenuto. | FU-98-B7, C111-INDEP, R104 |
| PR05 storage/idempotenza | `storage/journal.py`, `storage/checkpoint.py`: persistenza locale e ripristino non equivalgono a idempotenza server o riconciliazione upstream. | FU-102-JD, MP-LEDGER, U-98-HOST-RECOVERY |
| PR06 preview, BUY/SELL, stake | `execution/sim_preview.py`, `execution/sim_order.py`: preview, fixture e ProviderSimPost non intercambiabili; deduplica e ricevute da qualificare sul candidato. | 102-C, FU-102-JD |
| PR07 portafoglio/cashout/settlement | `portfolio.py`, `execution/sim_lifecycle.py`, `settlement_sim.py`: saldo proiettato, ciclo ordine e contabilità distinti; non prova chiusura totale o accredito remoto. | 102-C, FU-98-B1, MP-LEDGER |
| PR08 Correct Score/dutching | `markets/score_provider.py`, `execution/dutching{,_optimal,_reprice}.py`: selezione gruppo e calcolo non garantiscono esiti esaustivi nel mercato scelto o fill multi-gamba. | FU-98-B4, C111-OWNSIM |
| PR09 ordini/TIF/batch | `execution/orders.py`, `execution/batches.py`: contratto/reconcile locale non trasmette batch nativo o TIF reali; limiti di piano separati. | FU-98-B3, FU-98-B7 |
| PR10 rischio/SL-TP | `risk/{reads,monitors,paper_exit}.py`: lettura, monitor e uscita PAPER non provano uscita SIM nativa. | R101, FU-98-B5+B6 |
| PR11 alert/webhook/eventi/WS | `events/{alerts,webhooks,feed}.py` e `integrations/agent37-sim-chat/public-stream.mjs`: eventi e verifica locale non provano webhook installato; WS diretto non è WS Simmer. | R103, R103-RECOVERY, FU-98-B7 |
| PR12 agenti/strategie | `agents.py`, `strategy_jobs.py`: contabilità locale non equivalente a Fleet autentico o autorizzazione multi-agent. | R101, MP-LEDGER, FU-98-B7 |
| PR13 confine finanziario | `financial_policy.py`, `mcp/review_gateway.py`: review non è transazione; nessun gate autentico superato dalla sola registrazione. | HARD-FINAL, MP-CORE |
| PR14 toolkit/backtest/replay | `replay/{experiments,backtest,tapes,tools}.py`: dataset locale e determinismo da tenere distinti da dati provider e SIM server. | C111-OWNSIM, R101, FU-98-A |
| PR15 gateway STDIO | `mcp/registry.py`, `mcp/stdio.py`, `mcp_stdio.py`: schema, discovery, dispatch ed esecuzione non sono una singola misura. | FU-98-B7, FU-98-A |
| PR16 HTTP/client | `mcp/{http,oauth}.py`: gateway controllato, non prova client Android, OAuth remoto e accessi H24 correnti. | HRM-05, U-98-INSTALL |
| PR17 operatività | `ops/{cli,replay_worker,watchdog,rollback}.py`, `ops/portable/`: disponibilità codice e replay offline non sono esercizio H24 multiprovider. | U-98-INSTALL, U-98-HOST-RECOVERY, R103-RECOVERY |
| PR18 benchmark/release | `ops/qualification.py`, `.github/workflows/pr18-release-evidence.yml`: aggregazione e validazione documentale non sostituiscono misure su candidato e giudizio indipendente. | HARD-FINAL |
| PR19 identità/wallet | `wallet/{profiles,registry}.py`: tipizzazione e identità non provano disponibilità di wallet gestito, accesso o custodia verificata. | FU-98-B7, MP-SIMMER-OPTIONAL |
| PR20 link/import/rotazione | `wallet/{link_review,import_review,scope_review}.py`: revisioni non rotazione effettuata, né collegamento o trasferimento. | FU-98-B7, solo per capacità autorizzate |
| PR21 approvals/firma | `wallet/{approval_policy,typed_review}.py`: policy e intenti di revisione non firma, relay o broadcasting. | HARD-FINAL; condizioni separate da M18 |
| PR22 wallet/P&L/reward | `wallet/{read_views,rewards}.py`: viste non attribuiscono fondi o entitlement; saldo virtuale e portafogli esterni distinti. | FU-98-B7, MP-LEDGER |
| PR23 settlement/redemption | `settlement/{receipts,redemption_review}.py`: ricevute e review non redemption/auto-redemption remota, recupero economico separato. | FU-98-B7, C111-RESTORE |
| PR24 combo | `execution/{combo_attribution,combo_review}.py`: attribuzione/preview non qualifica inserimento, cancellazione o risoluzione di combo. | FU-98-B7; HARD-FINAL se applicabile |
| PR25 venue specifiche | `venues/{contract_matrix,hyperliquid,kalshi}.py`: capacità tipizzate/fixture, non certificazione pubblica o transazionale; Kalshi diretto e tokenizzato non equivalenti. | R104, MP-CORE, R104-TOKEN-LEGACY condizionata |
| PR26 gateway vincolato | `mcp/review_gateway.py`, `execution/sim_receipt.py`: review e ricevuta server SIM protetta oggi sono livelli diversi; nessuna promozione LIVE. | FU-98-A, 102-C, HARD-FINAL |

`roadmap/pr_specs/README.md` è indice storico: non sostituisce #88/#97 e i criteri di E, né assegna nuovi numeri PR. Le guide software in `tests/{fast,hard,integration,regression}/README.md` distinguono discovery dedicate (FAST/HARD) e suite cumulative (integration/regression non sono directory indipendenti di discovery), coerenti con `.github/workflows/pr26-review-gateway.yml`. I numeri 40/49/174 descrivono quel pin storico, e le esecuzioni possono sovrapporsi. Per #114 valgono i comandi e i log del candidato attuale, con NOT_RUN distinto da PASS.

Il confronto è statico: nessun workflow, provider o campagna finanziaria qui eseguiti. La mappa dei residui riusa E, senza aggiungere automaticamente 26 PR e senza chiudere questioni di entitlements o run live.
