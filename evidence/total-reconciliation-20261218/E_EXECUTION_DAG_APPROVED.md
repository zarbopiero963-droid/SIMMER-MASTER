# DAG esecutivo approvato · Toronto prima, prodotto chiavi in mano

[Mandato del proprietario, 21 dicembre 2026 17:13 CET](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7918600426) · [Matrice prodotto](MASTER_PRODUCT_READINESS_MATRIX.md) · [DAG CSV](E_EXECUTION_DAG_APPROVED.csv) · [MASTER CONTROL](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) · [MASTER EXECUTION STATE](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97).

**76 PR principali (52 BASE + 24 ESTERNA), fino a 19 condizionali separate.** 95 è il massimo modellato, non un impegno né una percentuale di operatività. Decisione diretta del proprietario, 22/12/2026 12:05 CET: 36 integrate software e 40 residue al momento dell'approvazione; la #157 è integrata e verificata (37 integrate software, 39 residue). La #158 è integrata e verificata (38 integrate software, 38 residue). La #159 M1 è integrata e verificata (39 integrate software, 37 residue). #160 ha integrato la sola tranche GET di L1 senza promuovere L1 complessivo. Questa tabella è la fotografia **proposta dopo merge della #161 A1**, 40 integrate software e 36 residue soltanto se merge/revisione/CI effettivamente verificati sullo SHA finale; nessuna promozione di certificazione autentica. M1 indica gestione configurazione/replay/report/journal locale non operativa, non un runtime attivo o un client remoto. T1 indica la fondazione offline e T1-PAPER-ATTR indica contabilità retrospettiva fixture/report MCP locale in sola lettura, non T1 operativa né certificazione PAPER/provider. Una riga commerciale storica esclusa dal totale; #89/#149 non autorizzano sviluppo. ID 01–95 invariati, nuova unità 96 T1-PAPER-ATTR; `ordine_residuo` identifica la priorità e non cambia gli ID. D1, R1 e B1 integrate; prove remote e per client restano distinte.

## Ordine preferenziale tra unità senza impedimenti

Le posizioni 1–5 (D1, R1, B1, T1, T1-PAPER-ATTR) sono integrate e verificate. M1 (posizione 6) è integrata. L1 (posizione 7) rimane PARZIALE; A1 (posizione 8) candidata #161 per i soli GET privati. La priorità Toronto è invariata.

1. `D1`
2. `R1`
3. `B1`
4. `T1`
5. `T1-PAPER-ATTR`
6. `M1`
7. `L1`
8. `A1`
9. `HRM-05`
10. `SX-TORONTO-CERT`
11. `Q1`
12. `Q5`
13. `102-C`
14. `FU-98-B1`
15. `FU-98-B3`
16. `FU-98-B4`
17. `FU-98-B5+B6`
18. `C111-RESTORE`
19. `DEMO-SIM-RELEASE`
20. `Q2`
21. `R104-DEMO`
22. `R104-EXACT-DUTCH`
23. `Q3`
24. `Q4`
25. `P1`
26. `P2`
27. `PRODUCT-SETUP`
28. `PRODUCT-OPS`
29. `LIVE-GUARD`
30. `EX-SX`
31. `RC-SX`
32. `WIRE-SX`
33. `EX-SM`
34. `RC-SM`
35. `WIRE-SM`
36. `EX-KA`
37. `RC-KA`
38. `WIRE-KA`
39. `EX-PO`
40. `RC-PO`
41. `WIRE-PO`
42. `HARD-FINAL`
43. `MC88-MANUAL`

### Milestone, dipendenze e blocchi

- **Toronto prima:** D1/R1/B1/T1/T1-PAPER-ATTR/M1 → L1/A1 → HRM-05 e SX-TORONTO-CERT → Q1/Q5. HRM-05 richiede configurazione privata protetta e approvazione separata prima di una pubblicazione, non PRODUCT-SETUP. Q1 resta un collaudo con mandato specifico, prove autentiche virtuali e soglie H24 con i client scollegati; Q5 verifica separatamente ChatGPT e Claude. L2 resta condizionale e non blocca le singole.
- **Account privato e client:** #160 e #161 distinguono osservazione ordini già esistenti, 8 GET account + 4 GET ordini sotto OAuth dedicato e prova software su loopback. A1 richiede il pin proxy indipendente del titolare (assente su Agent37); chiave presente non equivale a prova autentica né pubblicazione. [Acceptance A1](A1_TORONTO_PRIVATE_ACCOUNT_READ_ACCEPTANCE.md). La composizione remota D1/M1 è ancora da integrare/verificare; non ereditare la qualifica dal profilo account. L1 resta residua; Q1 non certificata.
- **Attribuzione:** T1-PAPER-ATTR conserva la contabilità retrospettiva simulata multi-strategia separata da T1, con report MCP fixture locali in sola lettura. Integrazione nel lifecycle e gestione report in M1 non conferiscono autorizzazione operativa; Q1–Q5 e HARD-FINAL conservano tutte le qualifiche autentiche applicabili. Un saldo o una posizione aggregati dal provider non provano l'appartenenza a una strategia: riconciliare prove autorevoli, marcare l'incertezza e non inventare attribuzioni.
- **Raccordi M1 ancora aperti:** [M1_STRATEGY_MANAGEMENT_ACCEPTANCE.md](M1_STRATEGY_MANAGEMENT_ACCEPTANCE.md) traccia implementazione mancante per composizione D1/M1 e client remoti HRM-05/A1/Q5, raccordi runtime/provider/ledger L1 e Q1–Q4, consegna notifiche e H24 PRODUCT-OPS/HARD-FINAL. Prima delle rispettive certificazioni verificare il software mancante: una fixture/report o un test locale non attestano un raccordo operativo. Nessuna operazione finanziaria automatica da M1.
- **Virtuali successive:** Simmer $SIM, Kalshi Demo, Polymarket PAPER, rispettando esatti DAG e prerequisiti; un provider bloccato non blocca il successivo se indipendente. Simmer→Polymarket segnalato sospeso storicamente: #111/C111-RESTORE si applica alla venue interessata, non direttamente a Polymarket o a Kalshi. Non presumere indisponibilità attuale da un esito storico; verifica ufficiale separata. #152 resta sospesa e preserva le evidenze. H24 non si improvvisa né si duplica.
- **P1/P2:** P1 produce nuova bozza inattiva con confronto e conferma della versione esatta, mai trasferimento di grants, ordini, fondi o posizioni. P2 espone quattro profili produzione con i limiti ufficiali, soli GET/letture autorizzate e nessun fallback. Non sono gate di Toronto.
- **Protezione comune e WIRE:** LIVE-GUARD è prerequisito comune; EX, RC e WIRE separano contratti, riconciliazione e collegamenti. Implementazione dei WIRE autorizzata **solo disabilitata**. Setup, route, strumenti MCP esecutivi e trasporti restano non raggiungibili per invii reali; la presenza di una credenziale non costituisce consenso. Prove offline con sentinella di rete, fixture sintetiche, riavvio e revoca: nessun ordine, firma reale, deposito o movimento. I WIRE non sono QUAL. Prerequisiti/limitazioni ufficiali per provider documentati nella matrice; nessuna integrazione non ufficiale per aggirarli.
- **Condizionali:** rimangono le 8 storiche; aggiunte 4 QUAL + 4 WAL + 3 RFQ. QUAL = suite e qualifica entro le autorizzazioni (futuri test reali non autorizzati); WAL = percorsi separati owner-only, nessuna capacità finanziaria attiva o richiamabile dallo scheduler; RFQ = solo API/ruoli ammessi, distinto da L2 Toronto e senza duplicare componenti riutilizzabili. Un prerequisito non verificato resta tale, non PASS.
- **Risorse Agent37:** mantenere Basic, senza upgrade. Campionamento passivo [concluso](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/77#issuecomment-7948118439): non certifica H24. PRODUCT-OPS pianifica test isolato congiunto Keycloak/PostgreSQL/HTTPS/MCP/collector/motore locale per almeno 24 ore senza interruzione, controllo risorse, arresto sicuro e prova di riavvio distintamente; nessuna installazione permanente o esposizione senza autorizzazione.
- **Chiavi in mano:** PRODUCT-SETUP/OPS precedono la qualifica del prodotto completo; non sono blocchi di Toronto. U40/HARD-FINAL verifica la configurazione produzione disabilitata e i gate autentici consentiti. Può proseguire con le prove indipendenti se un WIRE è bloccato, senza attestare completezza. U41 documenta evidenze, limiti, traguardi virtuali, setup, ripristino e decisioni owner in italiano. Nessuna prova produttiva monetaria è requisito autorizzato per completare il perimetro virtuale.

Revisioni indipendenti sullo SHA esatto e CI verde prima/dopo ogni merge. Una PR operativa; niente push a main o merge per sola CI. LIVE OFF; mainnet trading OFF; €0; niente ordini, firme reali, depositi/prelievi/trasferimenti, pubblicazioni senza consenso, esposizione di credenziali, API statistiche esterne, indicatori personalizzati, modifiche FUTODDS o iniziative commerciali. I mandati specifici virtuali restano obbligatori.
