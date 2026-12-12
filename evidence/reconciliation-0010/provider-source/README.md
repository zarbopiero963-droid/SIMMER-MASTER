# SM-DEC-0010 · Tracce REST e riferimenti SDK

Perimetro: `5f618579e6e2670e592dca27076f9e8cb75700db`. Tranche di audit, nessuna modifica applicativa. I CSV generati e le impronte SHA-256 sono riproducibili; i file JSON versionati conservano i denominatori.

## REST: 88/88 operazioni OpenAPI per metodo e percorso

Il [verificatore](../../../audit/reconciliation_rest.py) confronta archivio OpenAPI e identificativi della matrice originale; registra puntatore JSON, proiezione o diniego osservato nel codice, file e riga del relativo handler, nome MCP previsto e legame esplicito con le prove software già riesaminate. La tabella non è il denominatore delle capacità uniche. Delle risposte HTTP 200, 57 hanno schema JSON vuoto nel documento fissato: non lo si tratta come una garanzia di struttura.

| Riscontro nel codice | Operazioni |
| --- | ---: |
| Lettura provider circoscritta, collegata a un profilo CLI | 21 |
| Lettore Python, la CLI usa una rotta differente | 2 |
| Adattatore SIM ristretto esistente, CLI limitata all'anteprima | 1 |
| Diniego: autorizzazione, contratto oppure mutazione non esposta | 41 |
| Fixture locale al posto del percorso REST esatto | 3 |
| Risultato derivato da una rotta diversa oppure diagnostica offline | 2 |
| Nessuna corrispondenza esatta nei gateway riesaminati | 18 |

Esempi: la proiezione delle posizioni in scadenza deriva da `GET /api/sdk/positions`, non dal percorso nativo `/positions/expiring`. Il tool di leaderboard interroga `/api/leaderboard/all`; non prova che gli endpoint individuali siano esposti dal gateway. `POST /api/sdk/trade` ha corsia Python circoscritta e non attivabile via CLI predefinita. Il diagnostico locale non invia il POST upstream. La categoria senza corrispondenza indica il perimetro dei gateway attuali, non assenza di codice correlato, prova d'impossibilità presso Simmer o permesso per un nuovo accesso.

## SDK: 223/223 simboli risolti nell'archivio ufficiale fissato

[Verificatore AST](../../../audit/reconciliation_sdk_sources.py): 135 metodi e 88 funzioni in 35 moduli, corrispondenza per file, classe/funzione, righe e hash del membro; non installa né importa l'SDK. Questo non significa 223 operazioni provider o 223 integrazioni di SIMMER MASTER. Esempi di tracciabilità da mantenere nel riesame successivo:

- `SimmerClient.ensure_can_trade` verifica prerequisiti; non è il metodo che invia un ordine SIM. Il nome pianificato in matrice non dimostra tale effetto.
- `backtest/replay/server.py:create_app` definisce rotte del simulatore, non del provider. Invece `backtest/tape.py:fetch_tape` e `fetch_tape_coverage` effettuano chiamate; il replay locale di progetto non le sostituisce.
- Gli helper SDK sulle commissioni Polymarket non risultano qualificati dalla proiezione REST di `sm_portfolio`. Il lettore pubblico HIP-4 progettato non attesta operazioni private, stato del conto o invio ordini.
- L'adattatore `GuardedSdkBriefing` usa il percorso `get_briefing` ristretto. Non estendere tale prova ad altre chiamate della stessa classe.

Riproduzione senza credenziali, con l'archivio SDK già fissato e verificato:

```bash
python audit/reconciliation_rest.py --out /tmp/0010-provider
python audit/reconciliation_sdk_sources.py --sdist /path/to/simmer_sdk-0.27.3.tar.gz --out /tmp/0010-provider
cp evidence/reconciliation-0010/provider-source/generated.sha256 /tmp/0010-provider/
(cd /tmp/0010-provider && sha256sum --check generated.sha256)
```

Per tutte le operazioni, certificazione autentica NOT_RUN: nessuna chiamata Simmer, nessun accesso al conto o nuova implementazione. La prossima fase deve ancora chiarire per chiave la semantica, i singoli requisiti di piano/wallet, i test mancanti e i criteri di chiusura.
