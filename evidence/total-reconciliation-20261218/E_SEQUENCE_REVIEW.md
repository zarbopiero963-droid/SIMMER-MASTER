# Piano E · verifica di conteggio e dipendenze

> Sequenza storica: le posizioni sottostanti non sono più canoniche. Usare [DAG e traguardi correnti](E_EXECUTION_DAG_CANDIDATE.md) e il [delta E](E_ASSIGNMENT_DELTA.md).


Tranche 9, fotografia della proposta dopo #114; non approvazione, non conteggio definitivo e non autorizzazione di attività applicative. Fonte [piano E](E_MASTER_PR_EXECUTION_PLAN.csv) e [mappa E](E_MAPPING.md). Il conteggio conclusivo deve includere le lacune ancora da riconciliare prima della revisione indipendente.

## Perimetro e unità

32 schede in E: 1 già completata (PR-DOC-RECON/#112), 1 in corso (DOC-FUNCTIONAL/#114), 25 unità nel minimo di lavoro proposto dopo #114, 2 unità tecniche condizionate fuori minimo (FU-98-B2, R104-TOKEN-LEGACY), 2 opzionali/decisione owner (OPT-AUDIT-BRANCH, FU-AGENTS-02), 1 commerciale sospesa e non quantificata (COMM-89). Il minimo proposto di 25 si scompone in **15 tecniche, 5 certificazioni, 5 dipendenti da fattori esterni** secondo le categorie del CSV. Sono unità di perimetro, non numeri di issue o promessa di numero fisso di commit.

Le 5 certificazioni **non sono tutte eseguibili subito**: 102-C e DEMO-SIM-RELEASE richiedono anche autorizzazione espressa SIM_WRITE e prova di continuità, HRM-05 richiede client/vetrina autorizzati; HARD-FINAL va valutata sulla compatibilità delle evidenze applicabili sul candidato esatto. Non ricontare queste sovrapposizioni come ulteriori unità. Politica attuale: tutte le PR applicative restano sospese; nessun tool o test è autorizzato soltanto perché elencato qui.

## Sequenza tecnica proposta da verificare a fine audit

| Sequenza (non autorizzata) | Unità e dipendenze | Prova di passaggio |
|---|---|---|
| 1–3 · fondazioni parallellizzabili | FU-102-JD; MP-CORE; FU-98-B7. Rami tecnici distinti; tutti solo dopo #114 e decisione owner. | FU-102-JD: esito non falsamente RIFIUTATO e regressione M7. MP-CORE: contratti/capability senza perdita di identità di venue. B7: inventario Registry e schema certificabile. |
| 4–9 · profili e primi adapter | FU-98-B7-PROJECTION, C111-AVAIL, MP-SIMMER-OPTIONAL, C111-INDEP, R104, MP-LEDGER. Projection/availability dopo B7; adapter e ledger dopo prerequisiti in E, Kalshi R104 distinto da C111-INDEP. | Scope coerenti, origine identificata, errori differenziati e startup senza egress Simmer quando disabilitato. Nessun fallback d'esecuzione; ledger isolato. |
| 10–15 · dati, recovery, simulazione e installazione | R103, R103-RECOVERY, C111-OWNSIM, R101, U-98-INSTALL, U-98-HOST-RECOVERY. R103 richiede feed appropriato per profilo, non tutte le venue insieme; recovery dopo ingestione; simulatore dopo ledger; strategie e installazione sulle dipendenze indicate nel CSV. | Snapshot/replay/stale, resume, esatta contabilità locale non equivalente a SIM provider; installazione e restore senza doppio writer o credenziali esportate. |
| 16–18 · certificazioni iniziali | FU-98-A, HRM-05 e 102-C. I profili READ_ONLY/fixture possono essere esaminati senza 102-C; HRM-05 su infrastruttura corrente; 102-C dopo FU-102-JD e solo con condizioni e autorizzazione separate. | Transcript su SHA, prove negative e riuscite, riconciliazione verificata solo dove ammessa; metodo e sorgente espliciti. |
| 19–23 · capacità condizionate | FU-98-B1; FU-98-B3 → FU-98-B4; FU-98-B5+B6; C111-RESTORE. I primi quattro seguono i gate indicati in E; C111-RESTORE può essere lettura quando verificata la disponibilità e lo storico richiesto. | Disponibilità per endpoint e account attestate, autorizzazioni esplicite; distinguere capacità non verificabile da collaudo superato; no replay di ordini incerti. |
| 24–25 · certificazioni finali | HARD-FINAL, DEMO-SIM-RELEASE. Dipendenze applicabili chiuse sullo stesso candidato; ultima SIM_WRITE separata. | Nessun PASS storico trasferito, revisione indipendente, CI esatta e requisiti gate; se bloccata segnalarla senza chiamarla completa. |

Le posizioni tra unità indipendenti sono una proposta di lavoro, non un vincolo tecnico artificiale. B2 e R104-TOKEN-LEGACY si inseriscono solo se le condizioni del CSV e la decisione owner lo richiedono; non rientrano oggi nel minimo. C111-RESTORE non implica riattivazione il 15 gennaio 2027. La nuova disposizione sugli aggiornamenti non modifica il conteggio.

## Verifica trasversale: completamento Simmer e autonomia non sono alternative

Controllo di tracciabilità sul main `8e0814a` e sulle righe E correnti, non revisione indipendente né modifica della sequenza autorizzata. Ogni prova futura va attribuita alla propria sorgente e al proprio ambiente.

| Area | Preservare e completare Simmer | Dimostrare indipendenza |
|---|---|---|
| Catalogo e dati | B7/PROJECTION, FU-98-A: contratti e filtri ufficiali, proiezioni e stati assente/null/scaduto, autenticazione solo per route ammesse. | C111-INDEP e R104: venue, schema, identità, provenienza; canali Polymarket/Kalshi diretti, non passando da Simmer. R103/RECOVERY lega i feed ammessi a freshness e recupero; nessun fallback d'esecuzione. |
| Ordini e chiusure | FU-102-JD + 102-C e FU-98-B: ricevute e storico autentico in `venue=sim` con mandato nuovo e continuità verificata; non trasformare una funzione documentata o sospesa in eseguibile. | MP-LEDGER e C111-OWNSIM: PAPER con intenti/posizioni propri e fixture/replay espliciti. Un SELL PAPER non copre il cashout Simmer; il ledger non riusa saldi, chiavi o storico tra ambienti. |
| Strategie e limiti | FU-98-B5+B6: verificare separatamente condizioni di monitor provider e stop/take; nessuna prova promossa durante la sospensione. | R101: regole configurabili, segnali, replay e test PAPER; modalità strategia non dipendente da SIM_WRITE. Qualifica del connettore Simmer aggiuntiva solo se usato. |
| MCP e installazione | B7/FU-98-A conservano canali ufficiali compatibili per scope, versioni e piano, distinti dai tool proprietari, preview e CLI. | MP-CORE/MP-SIMMER-OPTIONAL e U-98-INSTALL/HOST-RECOVERY: avvio senza account, chiavi o DNS Simmer; verifica release con profilo autonomo e cache fredda, distinta da HRM-05 su client reale. |
| Continuità | C111-RESTORE: se torna una rotta ammessa, riconciliare su storico completo; nessuna promessa di riapertura. | Test di degradazione: interruzione Simmer non ferma dati diretti, PAPER, ledger, scheduler o discovery locale; nessun failover implicito di intenti o ordini. |

Due correzioni di lettura del piano:

1. **F06 cashout:** i casi `SW-LIFE-02/03` sono presenti in [catalog.py](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/tests/provider_certification/catalog.py#L133-L142) e nel [runner](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/tests/provider_certification/cert_sim_write.py#L312-L321), con rifiuto motivato se la posizione è troppo piccola e SELL residuo per full close. “Coperto da #100” indica casi e percorso software, non cashout autentico PASS. Tenere il risultato in 102-C/HARD-FINAL senza contare una PR aggiuntiva solo per la presenza del test. Una lacuna di codice nuova richiede invece una scheda motivata.
2. **FU-98-A e 102-C:** la relazione non si chiude con una certificazione circolare. READ_ONLY e fixture di FU-98-A possono precedere 102-C; l'eventuale parte SIM_WRITE di FU-98-A rimane NOT_RUN fino a 102-C e a nuova autorizzazione. Analogamente HARD-FINAL va valutata per i profili applicabili: una certificazione di rilascio Simmer condizionata non deve ritardare la dimostrazione di indipendenza né essere sostituita da PAPER.

Questi chiarimenti ricadono nelle unità E esistenti: minimo provvisorio invariato a 25. Le prove di completezza sui documenti e sulle 88 operazioni restano da chiudere. Nessuna autorizzazione commerciale o SaaS è implicita; #89 resta fuori perimetro.

## Checkpoint 22 · controllo esplicito dell'ordine e dei prerequisiti

Rilettura delle 32 righe del CSV su `9a02d7b`: nessun ID duplicato; 25 unità nel minimo (15+5+5). Validato l'ordine **della proposta**, non approvato lo sviluppo. La colonna `ordine` del CSV enumera il registro e **non coincide** con l'ordine di esecuzione della tabella precedente: MP-LEDGER è la riga 13 del CSV e la posizione 9 della proposta. La differenza è lecita perché dipende da MP-CORE, non da R103 o dal suo recovery. Per evitare ambiguità, questa è la sequenza espansa 1:1 del testo:

1. FU-102-JD
2. MP-CORE
3. FU-98-B7
4. FU-98-B7-PROJECTION
5. C111-AVAIL
6. MP-SIMMER-OPTIONAL
7. C111-INDEP
8. R104
9. MP-LEDGER
10. R103
11. R103-RECOVERY
12. C111-OWNSIM
13. R101
14. U-98-INSTALL
15. U-98-HOST-RECOVERY
16. FU-98-A
17. HRM-05
18. 102-C
19. FU-98-B1
20. FU-98-B3
21. FU-98-B4
22. FU-98-B5+B6
23. C111-RESTORE
24. HARD-FINAL
25. DEMO-SIM-RELEASE

Verifica incrociata: leggendo letteralmente i nomi delle unità nella colonna dipendenze emergono sette riferimenti a unità successive; non sono sette dipendenze tecniche in conflitto. R104 → R103 è consegna del feed; R103-RECOVERY **esclude** 102-C; R101 e FU-98-A richiedono 102-C soltanto nelle corsie di scrittura Simmer; FU-98-A e HRM-05 sono certificazioni successive a U-98-INSTALL; HARD-FINAL esclude esplicitamente DEMO-SIM-RELEASE dai prerequisiti. C111-RESTORE dipende da disponibilità/storico e non da una data presunta di riapertura. Per R103, i requisiti dei due feed si applicano per profilo, non in blocco. Nessun requisito di 102-C vale per PAPER.

Punto da esplicitare nel piano definitivo: C111-INDEP dipende nel CSV da C111-AVAIL; se il deliverable include il contratto comune di MP-CORE, tale contratto diventa prerequisito tecnico solo per quella porzione. La sequenza proposta lo anticipa già. La lettura pubblica Polymarket non richiede certificazione Simmer. Analogamente FU-98-B7-PROJECTION può qualificare proiezioni localmente; il PASS READ_ONLY autentico resta condizionato all'entitlement per rotta.

Nessuna variazione al minimo provvisorio o alle autorizzazioni. Questa tranche rimuove ambiguità d'ordine nel registro esistente, non chiude l'inventario funzionale.
