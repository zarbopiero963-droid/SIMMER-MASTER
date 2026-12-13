# SIMMER MASTER — riconciliazione indipendente (work-in-progress)

Data audit: 2026-12-13. Repository: `zarbopiero963-droid/SIMMER-MASTER`.

## Baseline e provenienza

- Main SHA: `5dcfd508e595b00db20ba1e5d8a0783732cf2298`.
- PR #96: open, base `5dcfd508e595b00db20ba1e5d8a0783732cf2298`, head `8bbe2df8a0a25425b5b749011d6b58517859c090`; non merged.
- `MASTER_CAPABILITY_MATRIX.csv` blob SHA: `901bcd7c871a275005acdfbd958d67e2d2f4a3ec` (137 gruppi; tutti `LEGACY_GROUP_REQUIRES_REVIEW`).
- `MCP_EXTENSION_MATRIX.csv` blob SHA: `6411bed817498b3d9a349c616f20cc35361fe3a8` (367 righe inventory; mappate ai 137 gruppi provvisori).
- `MASTER_PROPOSAL_RESOLUTION.csv` blob SHA: `6a632827d99719122024ed73bd993374c54014a5` (33 candidati: {"EXCLUDED":11,"FOLD":3,"RETAIN_AS_DISTINCT":18,"PENDING":1}).
- `HARD_REAL_24_QUALIFICATION.csv` blob SHA: `1906146c0b494cddb981244f0160c14be54bca24` ({"NOT_RUN":13,"PASS":9,"BLOCKED":2}).
- Registro HARD REAL JSON blob SHA: `2266f024b4ee7b5865f472b4f9f90d6643bd84de`; 9/24 PASS, 13 NOT_RUN, 2 BLOCKED. I nove PASS sono limitati agli scope documentati e ai rispettivi SHA candidati storici.

## Revisione semantica dei 137 gruppi

È stato generato `CAPABILITY_RECONCILIATION.csv` con una riga per ciascun gruppo. Per ogni ID contiene: etichetta, baseline kind, card owner, stato legacy, numero di righe inventario, conteggio e valori distinti REST/SDK/MCP, test richiesti e riferimenti di delivery/evidenza, SHA delle fonti. I 33 gruppi identificati nelle tranche puntuali hanno uno stato di revisione riportato e il commento sorgente; gli altri 104 sono esplicitamente `NOT_REVIEWED`.

Stati nelle 33 righe CAP esaminate: `{"IMPLEMENTED":5,"PARTIAL":14,"MISSING":10,"NOT_APPLICABLE":4}`. In aggiunta, 2 candidati CAT supplementari sono stati valutati IMPLEMENTED nel solo ambito dichiarato (event discovery pubblico e book venue scoped); non appartengono ai 137 gruppi seed. Questi risultati appartengono a tre tranche selettive (catalogo/dati, rischio/eventi/settlement, account/ordini/settings), non sono un campione casuale e non si possono proiettare sul totale. Due candidati CAT aggiuntivi (event discovery pubblico e book venue scoped) sono distinti dai 137 seed e non vanno conteggiati automaticamente.

La matrice di partenza ha 116 FUNCTIONAL_CANDIDATE, 16 SUPPORT_ONLY, 5 CONTROL_PLANE; tutti i 137 sono ancora marcati `LEGACY_GROUP_REQUIRES_REVIEW`. Le 33 decisioni candidate sono {"EXCLUDED":11,"FOLD":3,"RETAIN_AS_DISTINCT":18,"PENDING":1}; le 18 voci RETAIN_AS_DISTINCT hanno tutte `included_in_final_total=NO` perché auxiliary/static/not authenticated in quella review. Quindi non aggiungo 18 funzionalità al denominatore. Resta da verificare ogni equivalenza semantica e includere eventuali capacità atomiche assenti.

## Registro RE-001…RE-021

È stato generato `RE_GAP_TO_DELIVERABLE.csv` con le 21 schede, ciascuna con gap, file/contratti, una sola card primaria, stato, criteri di accettazione, commento sorgente, SHA main e SHA candidato. Le card PR-xx sono unità di lavoro, NON numeri di PR GitHub. #96 è l'unica PR aperta e copre una parte dei percorsi preview/preflight; non chiude i gap operativi. Nessuna nuova PR viene aperta in parallelo.

## Sette indicatori richiesti — stato verificabile

| Indicatore | Esito audit | Motivo |
|---|---|---|
| 1. Funzionalità uniche totali | **NON DETERMINABILE** | 137 gruppi seed non validati semanticamente; 104/137 non riesaminati in tranche puntuali; candidati supplementari e sotto-azioni da riconciliare. |
| 2. Completamente implementate | **NON DETERMINABILE** | Le 33 tranche sono solo una parte e mescolano stato locale, integrazione e prova; 104 gruppi senza stato aggiornato. |
| 3. Parzialmente implementate | **NON DETERMINABILE** | Stessa ragione; le tranche riportano 14 PARTIAL solo nel perimetro esaminato. |
| 4. Non implementate | **NON DETERMINABILE** | Le tranche riportano 10 MISSING nel perimetro esaminato; non coprono i restanti gruppi. |
| 5. Limitate dal provider | **NON DETERMINABILE** | Il registro non separa in modo completo entitlement piano, limite tecnico, assenza contratto e non applicabilità. |
| 6. Percentuale software completato | **NON DETERMINABILE** | Denominatore e classificazione globale non sono stabili. Non calcolare 5/33 come percentuale del progetto. |
| 7. PR residue definitive | **NON DETERMINABILE** | 92 PR storiche/correnti: 89 merged, 2 chiuse senza merge, 1 aperta (#96). Questo conteggio non dice quante PR nuove servono; 21 RE sono gap, non PR. |

## Conteggio parziale delle tranche (non globale)

Tra le 33 capacità CAP selezionate: 5 IMPLEMENTED (una esplicitamente locale), 14 PARTIAL, 10 MISSING, 4 NOT_APPLICABLE nel perimetro Piero SIM. Denominatore tranche = 33; applicabili = 29; nessuna percentuale globale derivata. I 2 CAT supplementari sono valutati a parte.

## Discrepanze CI

- PR #96 run `49107806271`: log CI ufficiale `200 tests, 2 skipped`; non va sommato alla suite mirata 36 PASS/1 skip riportata nelle tranche. La suite RE-010 citata in altra tranche (50/3 e 52/3) è anch'essa distinta. Senza stesso comando, file, SHA e run ID non sono confrontabili.
- 9/24 HARD REAL è un conteggio del registro storico, non un contatore di capacità implementate e non va trasferito al main corrente senza riqualificazione esatta.

## Decisione di audit

Non è ancora possibile dichiarare chiuso il progetto né quantificare le PR residue. Il primo deliverable è una baseline di lavoro riproducibile, con 137 gruppi, 33 revisioni selettive, 104 non revisionati e 21 gap tracciati. La fase successiva è esaminare i 104 gruppi restanti e le equivalenze uno-a-molti, poi assegnare i deliverable alle card e solo allora consolidare il numero di PR nuove. Nessun merge, nessuna scrittura SIM/account, LIVE OFF, Free, €0, #89 commerciale separata, FUTODDS intatto.
