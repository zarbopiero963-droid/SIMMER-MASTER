# R22 · Revisione operativa riproducibile

La campagna R22 genera un CSV e un riepilogo associati allo SHA esatto. Non
sostituisce la [baseline storica](../reconciliation-0010/dossier/README.md).
L'inventario iniziale contiene 367 voci, 137 contratti e un supplemento.
R22 verifica chiavi, schema OpenAPI e sorgente SDK pinned, percorsi autorizzabili
dalla policy software, nomi/schemi MCP osservati localmente e assenze motivate.

```sh
# Installare le dipendenze Python del progetto; usare l'archivio SDK 0.27.3 pinato nella CI.
PYTHONPATH="$PWD/src" python -m audit.r22_operational --sdk /percorso/simmer_sdk-0.27.3.tar.gz --out /tmp/r22
PYTHONPATH="$PWD/src" SIMMER_R22_OUTPUT=/tmp/r22 python -m unittest discover -s tests/audit -p test_r22_operational.py -v
```

Per ciascuna chiave registriamo riferimento ufficiale o contratto locale,
contesto documentale Free/Pro/Elite, limiti, tracciatura implementativa,
superficie osservata, evidenza software, gate autentico e prossimo riscontro.
Evidenze segnate `HISTORICAL_ONLY` o `HISTORICAL_REVIEW` sono riferimenti della
revisione precedente, non esecuzioni o conferme di equivalenza sul nuovo SHA.
Una classificazione incompleta rimane esplicita, non viene trasformata in
`NOT_SUPPORTED`. Piani e wallet sono vincolati alle fonti archiviate
([piani, wallet, eventi](../reconciliation-0010/acceptance-planning/PLAN_WALLET_HOST_REVIEW.tsv));
nessuna attestazione sul conto. I simboli ausiliari SDK non diventano tool MCP.

| Verifica offline | Risultato osservato sulla base R21 |
| --- | ---: |
| Operazioni OpenAPI controllate contro matrice e policy | 88 |
| Letture con handler documentato e passaggio nel controllo GET locale | 22 |
| Simboli SDK tracciati, tra cui 63 metodi client confrontati col sorgente pinato | 223 |
| Forme di query instradabili all'adattatore SDK opzionale | 9 |
| Profili MCP osservati localmente | 9 |
| Contratti annunciati / non annunciati nei profili osservati | 85 / 52 |
| Supplemento presente | 1 |
| Collaudi autentici | 0/24 |

Annuncio, configurazione e successo sono tre esiti diversi. Il profilo OAuth
privato è emulato su loopback e annuncia solo `sm_get_health`; non prova HTTPS
esterno, ChatGPT o OpenClaw. I GET briefing/context restano bloccati per effetti
lato provider; gli ordini SIM rimangono senza trasporto reale. Il WebSocket
nativo resta `BLOCKED_PROVIDER_CONTRACT`; webhook documentati, feed locale e
MCP Streamable HTTP non equivalgono a un WebSocket upstream. Non sono state
invocate funzioni MCP o eseguite richieste verso Simmer.

F01/F09 restano aperte. Le integrazioni e relative prove rimangono nelle
tranche di [portabilità](../../roadmap/UNIVERSAL_PORTABILITY.md); F02/F03 sono
il prossimo lavoro offline (R23). HRM-05 aperto/NOT_RUN; R21 autentica rimane
0/24. Nessuna modifica applicativa, permesso, esposizione, spesa o deploy.
