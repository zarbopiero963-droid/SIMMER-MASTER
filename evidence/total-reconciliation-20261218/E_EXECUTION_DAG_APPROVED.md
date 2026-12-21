# DAG esecutivo approvato · TOR-first

Mandato [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7915776688), stato [#97](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97#issuecomment-7915777528), [audit #101](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/101#issuecomment-7915383667). Questo [DAG CSV](E_EXECUTION_DAG_APPROVED.csv) è il nuovo riferimento operativo. I file CANDIDATE e le vecchie matrici sono snapshot storici, non eliminati. La numerazione originaria e i nomi restano stabili; il nuovo campo ordine_residuo indica la precedenza, non ridenomina gli ID. Baseline `af0dbe5024e2ef1ade6724307e6d76281e16469b`: **58 PR pianificate (38 BASE, 20 ESTERNA), 33 integrate software, 25 residue, 8 condizionali**, una riga commerciale esclusa. Software integrato non equivale a operativo o certificato.

## Ordine e dipendenze operative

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
24. `HARD-FINAL`
25. `MC88-MANUAL`

L'ordine è preferenziale tra unità senza dipendenze reciproche. Riprendere un nodo bloccato quando il prerequisito diventa disponibile, senza promuovere o sostituire le prove mancanti. Le primissime versioni del catalogo sono comuni e usano Toronto per il primo collaudo; non dipendono da Simmer/Kalshi/Polymarket operativi. Gli adattatori successivi si registrano nello stesso contratto con evidenze per profilo, senza inventare equivalenze.

**Sequenza Toronto:** D1/R1/B1/T1/M1 → L1/A1 → U17 reale su configurazione esplicitamente autorizzata → U24 per capacità di base → Q1 Toronto strategie e Q5 verifica dei due client reali. Q1 include attivazione virtuale soltanto con mandato specifico, ricevuta/saldo/storico e almeno 24 ore nelle condizioni preregistrate con entrambe le sessioni disconnesse; Q5 verifica handoff e azioni dal client, non duplica il rispettivo run provider. L2 resta condizionale e non blocca le singole. A1 riutilizza [#145](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/145); non amplia #144. Il requisito U17 non è un via libera per pubblicare un servizio.

**Fase successiva:** Simmer (#102/#111, U27–33/Q2) → Kalshi (#104, U36/U37/Q3) → Polymarket PAPER (Q4). Mantieni separati ambiente sintetico, quote pubbliche autentiche, match PAPER e ricevute provider virtuale. Usa #103 per feed/gettito e disponibilità del provider, #113 per ambienti/funzioni indipendenti e ledger, #115 per confini Toronto, #98/#77 per discovery e trasporti, #2/#88 per roadmap e #97 per handoff. #89/#149 restano fuori sviluppo.

**U40/#152 e U41:** U40 sospesa in bozza su `b304bd0`; il riallineamento alla #153, le CI e le prove conservate rimangono valide per il rispettivo SHA/perimetro. U40 è gate trasversale dopo Q1–Q5 e comprende la portabilità su host indipendente, il fill locale con book autentico, la prova H24 e la matrice Hard Real; risultati indipendenti riutilizzabili non sostituiscono la qualifica del candidato finale. Non avviare un soak duplicato o prima dei controlli di isolamento, soglie, finestra e arresto sicuro. U41 documenta soltanto ciò che è verificato e le lacune dichiarate; non ereditare PASS storici.

## Governance e accettazione

Una PR attiva alla volta, main unico riferimento, revisione indipendente sullo SHA finale e CI pre/post. Nessuna percentuale operativa ricavata dal conteggio delle PR. Applicare la [matrice dei 20 casi](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/101#issuecomment-7915383667) per separare implementato, integrato, test offline, autentico, end-to-end, H24, parziale, bloccato e non supportato. Documentare dipendenze esterne con motivo, non segnare PASS da fixture. Nessun segreto o risposta personale grezza nelle evidenze.

LIVE OFF; mainnet trading OFF; €0; nessuna statistica/indicatore esterno, nessun servizio commerciale obbligatorio, FUTODDS intatto. Solo perimetri e ambienti autorizzati; pubblicazione, installazioni permanenti non autorizzate, nuovi permessi/credenziali, scritture specifiche, spese e modifiche AGENTS.md restano decisioni del proprietario.
