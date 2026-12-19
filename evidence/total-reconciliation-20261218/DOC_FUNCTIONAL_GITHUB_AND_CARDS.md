# DOC-FUNCTIONAL — decisioni GitHub e 26 schede

Acquisizione: 12 issue aperte e 310 commenti delle issue; 394 elementi delle timeline di 101 PR; totale 704 URL distinti inclusivi di review/inline. Lo snapshot storico (674 commenti) non è lo stesso denominatore. Lettura semantica integrale delle discussioni **non conclusa**; registro per voce con stato distinto.

| Issue | Riconciliazione verificata |
|---|---|
| #2 | [7559747766](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7559747766) sposta la coda corrente a #88; [7497589901](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7497589901) sette letture storiche Streamable HTTP loopback non equivalgono a SDK o ChatGPT remoto. |
| #77 | [7436157642](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/77#issuecomment-7436157642) e #2#7436158097 sono una decisione univoca: infrastruttura opzionale e primo client autentico; HRM-05 resta NOT_RUN. [#2#7433758141](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7433758141) rettifica BLOCKED_PLAN generalizzato. |
| #88 | Centro operativo. [7820537327](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7820537327) riporta 13 PASS/1 NOT_VERIFIABLE storici 102-A; campi assenti non sono zeri. [7736936697](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7736936697) è dichiarazione supporto, non prova runtime. L'ordine precedente 7812219822 non è piano #113 approvato. |
| #89 | [7568810625](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/89#issuecomment-7568810625): ricerca BYOD/x402 solo commerciale, nessuna autorizzazione di spesa; zero PR tecniche. |
| #97 | [7836598461](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97#issuecomment-7836598461) sostituisce handoff pre-merge: #112/CI verde, DOC-FUNCTIONAL ora autorizzata; implementazioni ancora separate. |
| #98 | [7811896635](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/98#issuecomment-7811896635): #100 provider certification non è progetto MCP; mantenere FU-98-A e B1–B7 separati per risultato. 7812367995/7812444619 collegano #103/#104 senza duplicarne gli adapter. |
| #101 | 7812367256/7812445397 condividono collector e adapter Kalshi; strategia/replay sono separati da esecuzione monetaria. |
| #102 | 7812199938→7821779428→7822851619→7834623209: #109 offline e #110 esatta; `sim_reconciliation.py:202–205,224` JournalDenied può rappresentare come RIFIUTATO un tentativo AMBIGUOUS. FU-102-JD distinta, 102-C NOT_RUN, nessuna attuazione. |
| #103 | 7812443805: dipende dalle fonti dirette e condivide R104, non un secondo collector Kalshi. |
| #104 | `venues/kalshi.py:8,25` è fixture/revisore, non adapter diretto; distinguere autenticazione, DEMO e mediato. |
| #111 | [7835003060](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/111#issuecomment-7835003060) chiude D-O6. Finestra A storica; B/C non sovrascritte. L'avviso Polymarket via Simmer non si estende per analogia a SIM o Kalshi. |
| #113 | [7836595583](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113#issuecomment-7836595583) tracciabilità E, nessuna autorizzazione a migrazione. Frammenti preesistenti non provano scenario VPS pulita. |

Review storiche #96 (7812756524), #108 (7820467988), #109 (7821701070), #110 (7834451796), #112 (7836565104) appartengono agli SHA esatti, non valgono sulla #114.

## Crosswalk storico delle 26 schede previsionali V3 (non MASTER CONTROL #88)

Per le due serie con ID separati, vedere [registro bidirezionale in corso](V3_MASTER_CONTROL_REQUIREMENTS_CROSSWALK.md).

Quadro documentale del residuo; non aggiungere 26 unità a E. Le schede originali sono `roadmap/pr_specs/PRnn.md`; gli ID qui non sono numeri di PR GitHub.

| Scheda | Requisito originale | Residuo tracciato in E |
|---|---|---|
| 01 | Policy e contratti | FU-98-B7; MP-CORE |
| 02 | REST e gateway STDIO minimale | FU-98-A; HRM-05 per client |
| 03 | SDK parity/pin | DOC-FUNCTIONAL; FU-98-B7 |
| 04 | Catalogo/storico/import | C111-INDEP; R104; FU-98-B7 |
| 05 | Storage/idempotenza/recovery | MP-LEDGER; FU-102-JD; 102-C |
| 06 | Preview e BUY/SELL SIM | 102-C; DEMO-SIM-RELEASE |
| 07 | Portafoglio/cashout/settlement | MP-LEDGER; HARD-FINAL |
| 08 | Correct Score e Dutching | C111-OWNSIM locale; FU-98-B2 condizionale |
| 09 | TIF, batch e cancellazioni | FU-98-B1/B3/B4; C111-OWNSIM locale |
| 10 | SL/TP rischio | FU-98-B5+B6; C111-OWNSIM locale |
| 11 | Alert/webhook/eventi/WS | R103; FU-98-B7 |
| 12 | Multiagente/multistrategia | R101; MP-LEDGER |
| 13 | Policy economica e scope | MP-CORE; HARD-FINAL; nessun gate finanziario attivato |
| 14 | Backtest e replay | R101; C111-OWNSIM |
| 15 | Registry MCP e STDIO | FU-98-B7; FU-98-A |
| 16 | HTTP e client | U-98-INSTALL; HRM-05 |
| 17 | H24/portabilità | R103; U-98-INSTALL; HARD-FINAL |
| 18 | Benchmark e release | HARD-FINAL; DEMO-SIM-RELEASE |
| 19 | Identità wallet multiagente | FU-98-B7 e MP-CORE solo classificazione, non attivazione |
| 20 | Custodia e credenziali | MP-SIMMER-OPTIONAL per isolamento; wallet fuori mandato |
| 21 | Approvals e firme | ACTIVE DENY: evidenza HARD-FINAL, nessuna implementazione autorizzata |
| 22 | Letture wallet/P&L/reward | FU-98-B7 verifica disponibilità documentale e guard |
| 23 | Redemption/auto-redemption | FU-98-B7 censimento; MP-LEDGER per settlement locale distinto |
| 24 | Combo catalogo e ordini | C111-INDEP per dati pubblici; FU-98-B7, nessuna operatività LIVE |
| 25 | Venue adapter | C111-INDEP; R104; MP-SIMMER-OPTIONAL |
| 26 | Gateway e ricevute | FU-98-A; 102-C; HARD-FINAL |
