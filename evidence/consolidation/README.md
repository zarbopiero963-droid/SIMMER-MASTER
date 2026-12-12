# Consolidamento 1 · Atlas V32 e base della matrice

Base di sviluppo verificata: `039dac54b8cb95a2fd6830ab55389f95f8054df2`.
La baseline V3.1 non cambia e non viene estesa artificialmente per cambiare
denominatore. Il nuovo profilo operativo registra i contratti effettivi con il
digest dei due schemi dei pacchetti runtime. Nessun tool viene aggiunto alla
discovery. Il supplemento fleet è solo contabilità interna su fixture.

| Rilievo | Modifica di questo candidato | Evidenza |
|---|---|---|
| A1 | Supplemento locale esplicito, non contato fra i 137 | Verifica insiemi, digest e test di profilo PR12 |
| A2 | Contratto operativo allineato al vincolo runtime, senza allentamento | Verifica schema e casi limite, suite PR05 |
| A3 | Coda esatta generabile delle 367 voci e dei 137 contratti | Test esatto; riesame semantico rimane aperto |
| A4 | Nessun nuovo PASS autentico | HARD_REAL_MCP NOT_RUN |
| A5 | Comandi effettivi e prerequisiti nei quattro README | FAST, HARD e regressione in CI |
| A6 | Non coperto da questo candidato | Verifiche provider autenticate rimangono BLOCKED_AUTHORIZATION |
| A7 | Controllo permanente dei soli file tracciati | Zero cache tracciate, rilievo storico FALSE_POSITIVE |
| A8 | Non chiuso da questo candidato | TO_REPRODUCE, cleanup/recovery da verificare separatamente |

`python audit/verify_operational_contracts.py` verifica il confronto **statico**
dei pacchetti; non misura strumenti realmente esposti o parità con Simmer.
`python audit/operational_matrix_seed.py > /tmp/operational-seed.csv` genera una
coda con TO_REVIEW per tutte le righe non accertate. I campi di
implementazione/tier/scope/test non vengono riempiti per supposizione.
Nessuna spesa, mutazione Simmer o LIVE. La certificazione resta aperta.
