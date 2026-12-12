# RETTIFICA COLLAUDO CUMULATIVO PR02–PR08

> **Resoconto storico di terza parte, non certificazione.** Gli esiti e la causa attribuita al provider sono dichiarazioni di Atlas sul commit indicato, non verifiche indipendenti né istruzioni attive. Il bundle è citato da Atlas ma non acquisito o verificato qui. Nessuna modifica dell’account o del flag è autorizzata da questo testo. LIVE resta OFF. L’unico identificativo di account è omesso in questa copia; il documento originale rimane nel riferimento GitHub preservato. I risultati storici non sostituiscono il collaudo finale dopo PR26.
> Provenienza: [PR #10](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/10), commit `b02c94f48e1c7fcca410ff894dd5acd9b33f8d08`, blob `b3daaea352b13320b4a6e41650c92205b0f6a86f`, SHA-256 del documento originale `d778041f4c278ab1b4e07750d9812ec0f4d4014a45790b85f9adedf3e4ca12fd`.

## Stato: COMPLETATO (2026-12-03 23:28 UTC)

## Albero testato
- Commit: f2409df43247651882333a31856d48571b29b5d4
- Branch: origin/develop/simmer-v31
- Working tree: pulito (zero modifiche locali)

## 31 strumenti MCP documentati

### Risultati riepilogativi
- **PASS:** 3 (sm_get_health, sm_get_version_check, sm_leaderboards)
- **ERROR:** 24 (cause: SCOPE_DENIED, BLOCKED_AUTHORIZATION, BLOCKED_PROVIDER_CONTRACT, VALIDATION_ERROR)
- **NOT_AVAILABLE:** 4 (sm_operation_status, sm_sim_order, sm_correct_score_catalog, sm_sim_dutch_order — disponibili con --sim-order-fixture/--correct-score-fixture)

### Causa radice SCOPE_DENIED
- Flag `real_trading_enabled=true` (provider-side, admin-only)
- Controllo a: `src/simmer_master/rest_reads.py:334`
- `SIMMER_MCP_ALLOW_LIVE=false` NON sovrascrive il flag account
- Risoluzione richiesta: owner/Simmer deve impostare `real_trading_enabled=false` sul dashboard

## 107 test software vs 31 MCP tools
- 107 test: suite V1.0–V1.5 + PR02–PR07 test interni
- 31 esiti MCP: inventario completo (PR02: 4, PR04: 11, PR05: 1, PR06: 1, PR07: 12, PR08: 2)

## Statistiche latenza (ms)
| Canale | Min | Media | Mediana | p95 | Max |
|--------|-----|-------|---------|-----|-----|
| MCP STDIO (PASS) | 167 | 905 | 1359 | 1865 | 1865 |
| MCP STDIO (SCOPE_DENIED) | 1162 | 1241 | 1224 | 1282 | 1359 |

## Archivio rettifica
- File: ATLAS_WORKER_V15_PR02PR08_RETTIFICA.tar.gz
- Percorso: ~/.openclaw/workspace/delivery/
- SHA-256: a3b57521ad5b87e36e52f2bd2d04462bda98ed0fb2621904da5ff1ba9b2a80a7

## Vincoli rispettati
- Nessuna modifica SIMMER MASTER
- Nessun blocco sviluppo Dot
- Nessun trading reale
- Nessuna nuova spesa
- Nessuna modifica GitHub App / permessi / branch protection
- SIMMER_MCP_ALLOW_LIVE=false (LIVE OFF)

## Prossimi passi
- Owner/Simmer: impostare real_trading_enabled=false su agent [identificativo non ripubblicato]
- Certificazione integrale dopo PR26 (SM-DEC-0005)
