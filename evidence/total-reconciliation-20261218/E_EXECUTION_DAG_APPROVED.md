# DAG esecutivo approvato · Toronto prima, prodotto chiavi in mano

[Mandato del proprietario, 21 dicembre 2026 17:13 CET](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7918600426) · [Matrice prodotto](MASTER_PRODUCT_READINESS_MATRIX.md) · [DAG CSV](E_EXECUTION_DAG_APPROVED.csv) · [MASTER CONTROL](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) · [MASTER EXECUTION STATE](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97).

**75 PR principali (51 BASE + 24 ESTERNA), 35 integrate software, 40 residue, fino a 19 condizionali separate.** 94 è il massimo modellato, non un impegno né una percentuale di operatività. Una riga commerciale storica esclusa dal totale; #89/#149 non autorizzano sviluppo. Mantieni gli ID originali 01–67 e assegna 68–95 alle nuove unità. Il campo `ordine_residuo` è la priorità, non cambia l'ID. D1 #154 integrata su main `52666ec244de75eb0bdb4080c05a99fff6b165f8` con [CI su main verificata](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97#issuecomment-7922468910); le prove remote e per client restano distinte.

## Ordine preferenziale tra unità senza impedimenti

Le posizioni 1 (D1) e 2 (R1) sono integrate; [CI post-merge R1](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97#issuecomment-7924827843). Le posizioni restano stabili per non rinumerare le unità residue.

1. `D1`
2. `R1`
3. `B1`
4. `T1`
5. `M1`
6. `L1`
7. `A1`
8. `HRM-05`
9. `SX-TORONTO-CERT`
10. `Q1`
11. `Q5`
12. `102-C`
13. `FU-98-B1`
14. `FU-98-B3`
15. `FU-98-B4`
16. `FU-98-B5+B6`
17. `C111-RESTORE`
18. `DEMO-SIM-RELEASE`
19. `Q2`
20. `R104-DEMO`
21. `R104-EXACT-DUTCH`
22. `Q3`
23. `Q4`
24. `P1`
25. `P2`
26. `PRODUCT-SETUP`
27. `PRODUCT-OPS`
28. `LIVE-GUARD`
29. `EX-SX`
30. `RC-SX`
31. `WIRE-SX`
32. `EX-SM`
33. `RC-SM`
34. `WIRE-SM`
35. `EX-KA`
36. `RC-KA`
37. `WIRE-KA`
38. `EX-PO`
39. `RC-PO`
40. `WIRE-PO`
41. `HARD-FINAL`
42. `MC88-MANUAL`

### Milestone, dipendenze e blocchi

- **Toronto prima:** D1/R1/B1/T1/M1 → L1/A1 → HRM-05 e SX-TORONTO-CERT → Q1/Q5. HRM-05 richiede configurazione privata protetta e approvazione separata prima di una pubblicazione, non PRODUCT-SETUP. Q1 resta un collaudo con mandato specifico, prove autentiche virtuali e soglie H24 con i client scollegati; Q5 verifica separatamente ChatGPT e Claude. L2 resta condizionale e non blocca le singole.
- **Virtuali successive:** Simmer $SIM, Kalshi Demo, Polymarket PAPER, rispettando esatti DAG e prerequisiti; un provider bloccato non blocca il successivo se indipendente. Simmer→Polymarket segnalato sospeso storicamente: #111/C111-RESTORE si applica alla venue interessata, non direttamente a Polymarket o a Kalshi. Non presumere indisponibilità attuale da un esito storico; verifica ufficiale separata. #152 resta sospesa e preserva le evidenze. H24 non si improvvisa né si duplica.
- **P1/P2:** P1 produce nuova bozza inattiva con confronto e conferma della versione esatta, mai trasferimento di grants, ordini, fondi o posizioni. P2 espone quattro profili produzione con i limiti ufficiali, soli GET/letture autorizzate e nessun fallback. Non sono gate di Toronto.
- **Protezione comune e WIRE:** LIVE-GUARD è prerequisito comune; EX, RC e WIRE separano contratti, riconciliazione e collegamenti. Implementazione dei WIRE autorizzata **solo disabilitata**. Setup, route, strumenti MCP esecutivi e trasporti restano non raggiungibili per invii reali; la presenza di una credenziale non costituisce consenso. Prove offline con sentinella di rete, fixture sintetiche, riavvio e revoca: nessun ordine, firma reale, deposito o movimento. I WIRE non sono QUAL. Prerequisiti/limitazioni ufficiali per provider documentati nella matrice; nessuna integrazione non ufficiale per aggirarli.
- **Condizionali:** rimangono le 8 storiche; aggiunte 4 QUAL + 4 WAL + 3 RFQ. QUAL = suite e qualifica entro le autorizzazioni (futuri test reali non autorizzati); WAL = percorsi separati owner-only, nessuna capacità finanziaria attiva o richiamabile dallo scheduler; RFQ = solo API/ruoli ammessi, distinto da L2 Toronto e senza duplicare componenti riutilizzabili. Un prerequisito non verificato resta tale, non PASS.
- **Chiavi in mano:** PRODUCT-SETUP/OPS precedono la qualifica del prodotto completo; non sono blocchi di Toronto. U40/HARD-FINAL verifica la configurazione produzione disabilitata e i gate autentici consentiti. Può proseguire con le prove indipendenti se un WIRE è bloccato, senza attestare completezza. U41 documenta evidenze, limiti, traguardi virtuali, setup, ripristino e decisioni owner in italiano. Nessuna prova produttiva monetaria è requisito autorizzato per completare il perimetro virtuale.

Revisioni indipendenti sullo SHA esatto e CI verde prima/dopo ogni merge. Una PR operativa; niente push a main o merge per sola CI. LIVE OFF; mainnet trading OFF; €0; niente ordini, firme reali, depositi/prelievi/trasferimenti, pubblicazioni senza consenso, esposizione di credenziali, API statistiche esterne, indicatori personalizzati, modifiche FUTODDS o iniziative commerciali. I mandati specifici virtuali restano obbligatori.
