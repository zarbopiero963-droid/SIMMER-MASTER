# DAG esecutivo approvato · Toronto prima, prodotto chiavi in mano

> **Aggiornamento del proprietario, 28/12/2026:** il provider Simmer è ritirato definitivamente anche come opzione. Questo documento conserva il contenuto e gli stati storici; per il nuovo perimetro e il raccordo delle sole voci ritirate consultare il [registro di ritiro N6](SIMMER_RETIREMENT_20261228.md). Nessuna capacità comune è rimossa, nessuna nuova certificazione o autorizzazione operativa; HARD-FINAL sospesa.

[Mandato del proprietario, 21 dicembre 2026 17:13 CET](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7918600426) · [Matrice prodotto](MASTER_PRODUCT_READINESS_MATRIX.md) · [DAG CSV](E_EXECUTION_DAG_APPROVED.csv) · [MASTER CONTROL](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) · [MASTER EXECUTION STATE](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97).

**Fotografia storica: 78 PR principali (54 BASE + 24 ESTERNA), fino a 19 condizionali separate.** Il massimo storico modellato è 97, non un impegno né una percentuale di operatività; il perimetro attivo corrente è 89 come da disposizione successiva. Decisione diretta del proprietario, 22/12/2026 12:05 CET: 36 integrate software e 40 residue al momento dell'approvazione; la #157 è integrata e verificata (37 integrate software, 39 residue). La #158 è integrata e verificata (38 integrate software, 38 residue). La #159 M1 è integrata e verificata (39 integrate software, 37 residue). #160 ha integrato la sola tranche GET di L1 senza promuovere L1 complessivo. La #161 A1 porta a 40 integrate software; #166 è preparatoria HRM-05 e non incrementa il conteggio. Decisione diretta [22/12/2026 18:26:45 CET](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7960774214): approvati MCP26-PORT e MCP26-WIRE, 40 integrate e 38 residue prima della prima unità. MCP26-PORT #167 è integrata su main `ac7e0a6862d7f9b48e30f133c7c378892ee550d3` con CI post-merge 2/2 verde: 41 integrate e 37 residue. La fotografia proposta dopo MCP26-WIRE è stata verificata al merge e alla CI post-merge: 42 integrate software e 36 residue; nessuna promozione di certificazione autentica. M1 indica gestione configurazione/replay/report/journal locale non operativa, non un runtime attivo o un client remoto. T1 indica la fondazione offline e T1-PAPER-ATTR indica contabilità retrospettiva fixture/report MCP locale in sola lettura, non T1 operativa né certificazione PAPER/provider. Una riga commerciale storica esclusa dal totale; #89/#149 non autorizzano sviluppo. ID 01–96 invariati, 96 T1-PAPER-ATTR, nuovi ID 97 MCP26-PORT e 98 MCP26-WIRE; `ordine_residuo` identifica la priorità e non cambia gli ID. D1, R1 e B1 integrate; prove remote e per client restano distinte.


## Stato proprietario 23/12/2026 — perimetro attivo

Disposizioni dirette: [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7995287372) e [#97](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97#issuecomment-7995287831). La fotografia storica sopra rimane conservata. MCP26-WIRE è stato effettivamente integrato e la CI post-merge verificata: **42/78 principali integrate software, 36 residue**. Le 19 condizionali originali restano nel CSV con ID, dipendenze e criteri intatti. Non corrispondono a unità tutte attive.

| Conteggio | Unità |
|---|---:|
| Principali (54 BASE + 24 ESTERNA) | 78 |
| Condizionali perseguibili solo a prerequisiti soddisfatti | 11 |
| Condizionali sospese per decisione diretta del proprietario | 8 |
| Massimo perimetro attivo | **89** |
| Storico complessivo, commerciale escluso | **97** |

**CONDIZIONALE_PERSEGUIBILE**: `FU-98-B2`, `L2`, `RFQ-SX-R`, `RFQ-KA-R`, `RFQ-PO-R`, `QUAL-SX-R`, `QUAL-SM-R`, `QUAL-KA-R`, `QUAL-PO-R`, `SIMMER-SETTINGS-WRITE`, `SIMMER-IMPORT-WRITE`. Verificare progressivamente i prerequisiti, non contare come completate né eseguire scritture/qualifiche produttive fuori mandato. Le principali non dipendono dal completamento di condizionali indisponibili.

**SOSPESA_DECISIONE_PROPRIETARIO**: `WAL-SX`, `WAL-SM`, `WAL-KA`, `WAL-PO`, `R104-TOKEN-LEGACY`, `SX-ACCOUNT-EXTRAS`, `OPT-AUDIT-BRANCH`, `FU-AGENTS-02`. Conservare requisiti ed evidenze; nessuno sviluppo dedicato fino a nuova disposizione. Non rimuovere lettura saldi, verifica fondi, autenticazione, contabilità o riconciliazione già previste nelle principali. Nessuna altra unità ha una dipendenza diretta da queste otto nel DAG approvato. Nessun `CLAUDE.md`.

Il mandato [permanente read-only](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7994906753) consente la pubblicazione protetta su Agent37 Basic solo dopo prova di sostenibilità congiunta H24, sicurezza e revisione indipendente positiva, con OAuth/MFA/pin/grant isolati e riavvio controllato. Non è una pubblicazione già effettuata. Nessuna nuova spesa, upgrade o attività finanziaria.

## Ordine preferenziale tra unità senza impedimenti

Le posizioni 1–5 (D1, R1, B1, T1, T1-PAPER-ATTR) sono integrate e verificate. M1 (posizione 6) è integrata. L1 (posizione 7) rimane PARZIALE; A1 (posizione 8) integrata per i soli GET privati. La priorità Toronto è invariata; il proprietario approva la compatibilità MCP prima di nuovo pilot e P1.

1. `D1`
2. `R1`
3. `B1`
4. `T1`
5. `T1-PAPER-ATTR`
6. `M1`
7. `L1`
8. `A1`
9. `MCP26-PORT`
10. `MCP26-WIRE`
11. `HRM-05`
12. `SX-TORONTO-CERT`
13. `Q1`
14. `Q5`
15. `102-C`
16. `FU-98-B1`
17. `FU-98-B3`
18. `FU-98-B4`
19. `FU-98-B5+B6`
20. `C111-RESTORE`
21. `DEMO-SIM-RELEASE`
22. `Q2`
23. `R104-DEMO`
24. `R104-EXACT-DUTCH`
25. `Q3`
26. `Q4`
27. `P1`
28. `P2`
29. `PRODUCT-SETUP`
30. `PRODUCT-OPS`
31. `LIVE-GUARD`
32. `EX-SX`
33. `RC-SX`
34. `WIRE-SX`
35. `EX-SM`
36. `RC-SM`
37. `WIRE-SM`
38. `EX-KA`
39. `RC-KA`
40. `WIRE-KA`
41. `EX-PO`
42. `RC-PO`
43. `WIRE-PO`
44. `HARD-FINAL`
45. `MC88-MANUAL`

### Milestone, dipendenze e blocchi

- **Toronto prima:** D1/R1/B1/T1/T1-PAPER-ATTR/M1 → L1/A1 → MCP26-PORT → MCP26-WIRE → HRM-05 e SX-TORONTO-CERT → Q1/Q5. HRM-05 richiede configurazione privata protetta, verifica di sicurezza e sostenibilità prima della pubblicazione; il mandato read-only condizionato del 23/12 è descritto sopra. Non dipende da PRODUCT-SETUP. Q1 resta un collaudo con mandato specifico, prove autentiche virtuali e soglie H24 con i client scollegati; Q5 verifica separatamente ChatGPT e Claude. L2 resta condizionale e non blocca le singole.
- **Compatibilità protocollo:** PORT mantiene SDK 1.29.0 e contratti legacy; WIRE migra separatamente e verifica discovery moderna, legacy/auto e tutti i profili, senza indebolire le protezioni. HRM-05 e Q5 restano prove autentiche per singolo client; nessuna pubblicazione automatica.
- **Account privato e client:** #160 e #161 distinguono osservazione ordini già esistenti, 8 GET account + 4 GET ordini sotto OAuth dedicato e prova software su loopback. A1 richiede il pin proxy indipendente del titolare: il blocco storico per pin assente è stato risolto il 22/12; il conto Toronto è stato osservato in lettura locale, 8/12 operazioni autentiche (4 senza identificativi esistenti, NOT_RUN). Il [checkpoint MCP unico del 23/12](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/115#issuecomment-7992677367) distingue le letture locali dall’accesso remoto e da H24. Chiave presente non equivale a prova autentica né pubblicazione. [Acceptance A1](A1_TORONTO_PRIVATE_ACCOUNT_READ_ACCEPTANCE.md). La composizione remota D1/M1 è ancora da integrare/verificare; non ereditare la qualifica dal profilo account. L1 resta residua; Q1 non certificata.
- **Attribuzione:** T1-PAPER-ATTR conserva la contabilità retrospettiva simulata multi-strategia separata da T1, con report MCP fixture locali in sola lettura. Integrazione nel lifecycle e gestione report in M1 non conferiscono autorizzazione operativa; Q1–Q5 e HARD-FINAL conservano tutte le qualifiche autentiche applicabili. Un saldo o una posizione aggregati dal provider non provano l'appartenenza a una strategia: riconciliare prove autorevoli, marcare l'incertezza e non inventare attribuzioni.
- **Raccordi M1 ancora aperti:** [M1_STRATEGY_MANAGEMENT_ACCEPTANCE.md](M1_STRATEGY_MANAGEMENT_ACCEPTANCE.md) traccia implementazione mancante per composizione D1/M1 e client remoti HRM-05/A1/Q5, raccordi runtime/provider/ledger L1 e Q1–Q4, consegna notifiche e H24 PRODUCT-OPS/HARD-FINAL. Prima delle rispettive certificazioni verificare il software mancante: una fixture/report o un test locale non attestano un raccordo operativo. Nessuna operazione finanziaria automatica da M1.
- **Virtuali successive:** Simmer $SIM, Kalshi Demo, Polymarket PAPER, rispettando esatti DAG e prerequisiti; un provider bloccato non blocca il successivo se indipendente. Simmer→Polymarket segnalato sospeso storicamente: #111/C111-RESTORE si applica alla venue interessata, non direttamente a Polymarket o a Kalshi. Non presumere indisponibilità attuale da un esito storico; verifica ufficiale separata. #152 resta sospesa e preserva le evidenze. H24 non si improvvisa né si duplica.
- **P1/P2:** P1 produce nuova bozza inattiva con confronto e conferma della versione esatta, mai trasferimento di grants, ordini, fondi o posizioni. P2 espone quattro profili produzione con i limiti ufficiali, soli GET/letture autorizzate e nessun fallback. Non sono gate di Toronto.
- **Protezione comune e WIRE:** LIVE-GUARD è prerequisito comune; EX, RC e WIRE separano contratti, riconciliazione e collegamenti. Implementazione dei WIRE autorizzata **solo disabilitata**. Setup, route, strumenti MCP esecutivi e trasporti restano non raggiungibili per invii reali; la presenza di una credenziale non costituisce consenso. Prove offline con sentinella di rete, fixture sintetiche, riavvio e revoca: nessun ordine, firma reale, deposito o movimento. I WIRE non sono QUAL. Prerequisiti/limitazioni ufficiali per provider documentati nella matrice; nessuna integrazione non ufficiale per aggirarli.
- **Condizionali:** l’inventario storico resta 8 originali + 4 QUAL + 4 WAL + 3 RFQ, ma solo 11 sono perseguibili e 8 sono sospese per la disposizione del 23/12. QUAL = suite e qualifica entro le autorizzazioni (futuri test reali non autorizzati); tutti i WAL sono sospesi e documentati senza sviluppo dedicato; RFQ = solo API/ruoli ammessi, distinto da L2 Toronto e senza duplicare componenti riutilizzabili. Un prerequisito non verificato resta tale, non PASS.
- **Risorse Agent37:** mantenere Basic, senza upgrade. Il campionamento passivo storico [concluso](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/77#issuecomment-7948118439) non certifica H24. PRODUCT-OPS pianifica test isolato congiunto dello stack di autenticazione selezionato/HTTPS/MCP/collector/motore locale per almeno 24 ore senza interruzione, controllo risorse (RAM disponibile almeno 1,5 GiB), arresto sicuro e prova di riavvio distintamente. Keycloak/PostgreSQL sono stati valutati; Authelia/SQLite è il candidato più leggero già provato in pilot, non una certificazione permanente. La pubblicazione protetta read-only rimane condizionata al mandato del 23/12 e ai gate sopra; nessuna esposizione fuori perimetro.
- **Chiavi in mano:** PRODUCT-SETUP/OPS precedono la qualifica del prodotto completo; non sono blocchi di Toronto. U40/HARD-FINAL verifica la configurazione produzione disabilitata e i gate autentici consentiti. Può proseguire con le prove indipendenti se un WIRE è bloccato, senza attestare completezza. U41 documenta evidenze, limiti, traguardi virtuali, setup, ripristino e decisioni owner in italiano. Nessuna prova produttiva monetaria è requisito autorizzato per completare il perimetro virtuale.

Revisioni indipendenti sullo SHA esatto e CI verde prima/dopo ogni merge. Numero di PR attive e modalità collaborativa conformi all’AGENTS.md vigente su main (governance [#183](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/183) integrata e CI post-merge verde: massimo due PR indipendenti, merge seriale, coda e ordine in #181); niente push a main o merge per sola CI. LIVE OFF; mainnet trading OFF; €0; niente ordini, firme reali, depositi/prelievi/trasferimenti, pubblicazioni senza consenso, esposizione di credenziali, API statistiche esterne, indicatori personalizzati, modifiche FUTODDS o iniziative commerciali. I mandati specifici virtuali restano obbligatori.
