# RETTIFICA COLLAUDO CUMULATIVO PR02–PR08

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
- Owner/Simmer: impostare real_trading_enabled=false su agent 855336ad-0bec-4e5f-b92f-3ca0336b75a7
- Certificazione integrale dopo PR26 (SM-DEC-0005)
