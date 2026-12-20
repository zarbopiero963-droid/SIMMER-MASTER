# OA-5 — Disposizione delle operazioni classificate CALLABLE

Base codice: `8e0814ad2b0eba6c7163de25e9c28dea3fe97648`. [Matrice delle 24 rotte](OPENAPI_CALLABLE_GAPS.csv), complementare alle [64 non CALLABLE](OPENAPI_NONCALLABLE_GAPS.md). Sono 88 ID distinti del registro B, non 88 capacità certificate. La matrice incrocia contratto fissato, note già riviste e percorsi diretti della policy e degli handler; non sostituisce la successiva revisione indipendente.

| Perimetro statico effettivo | Rotte |
|---|---:|
| READ_PROJECTED | 4 |
| HTTP_SCOPE_PROJECTED | 2 |
| AUTH_PROJECTED | 13 |
| AUTH_SIM_PROJECTED | 3 |
| HTTP_SCOPE_OBSERVATION | 1 |
| LOCAL_SIM_WRITE_GATED | 1 |

- **I tre tool HTTP con scope non sono equivalenti.** Su `main`, [il binding](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/mcp_stdio.py#L573-L599) è separato per entrambi i leaderboard più l'osservazione weather. Due sono proiezioni numeriche; il terzo conferma soltanto un JSON non vuoto su un filtro fissato, mentre lo strumento omonimo è negato. Non sommare queste tre superfici a un denominatore STDIO; nessuna prova autentica in questa tranche.
- **Il solo POST rimane vincolato.** [Lo scope locale](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/mcp_stdio.py#L605-L625) lega profilo STDIO, identità, journal ed evidence. L'etichetta non concede scrittura. Ricezione/ACK, fill e storico riconciliato sono tre livelli distinti.
- **Le 23 GET non sono 23 equivalenze complete.** Identità e portafogli sono proiettati; scarti intenzionali (privacy, SIM-only, limiti temporalmente circoscritti) non sono regressioni e non implicano che la futura PR debba rimuovere i vincoli. Le risposte OAS non tipizzate restano tali, anche se il software ha uno schema locale.
- **A–E e conteggi.** Verificato che tutti i candidati esistano già nel piano E. `FU-98-B7-PROJECTION` per parità documentabile/consentita, `C111-AVAIL` per osservazioni di disponibilità e `102-C` per evidenza autentica SIM quando autorizzata. Zero nuove unità attribuite; nessuna variazione al numero provvisorio o ai gate. Lo storico HARD REAL resta distinto dalle verifiche eseguite sul candidato finale.

Prossimo: verificare copertura bidirezionale dei documenti interni e consolidare il piano E con unità, dipendenze e milestone. Nessuna chiamata a Simmer, nessuna scrittura o modifica applicativa, nessun merge.
