# SIMMER MASTER · Audit correttivo V3.1

**Verdetto:** correzioni documentali e regressioni testate, nessuno dei rilievi riprodotti rimane nel nuovo contratto. Nessun PASS operativo: indipendenza del publisher, regole GitHub attive, Atlas, gateway, provider, atomicità e rispetto effettivo della modalità SIM restano da qualificare dopo l'approvazione iniziale. Questa revisione non implementa il gateway e non abilita nessuna esecuzione o merge.

Baseline congelata: `7b47b3479d42eaac4f074af256e06cf61b26e353`. Standard: [schema MCP 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/schema), [tool MCP](https://modelcontextprotocol.io/specification/2025-11-25/server/tools), [Simmer OpenAPI](https://docs.simmer.markets/openapi.json), [limiti e guardrail](https://docs.simmer.markets/api/overview), [risk management](https://docs.simmer.markets/risk-management).

## Evidenze prima e dopo

| Rilievo | Correzione | Prova |
|---|---|---|
| 137 outputSchema senza oggetto in radice; esempi per soli payload; contratto lettore senza errore tipizzato. | Radice oggetto, richiesta JSON-RPC e CallToolResult con content, structuredContent e isError. Lettore con errore tipizzato. | Schema e 411 payload, 274 envelope effetti fittizi, 960 casi wire negativi; errore protocollo separato da errore tool. |
| Venue reali e modalità implicite in batch, risk monitor, impostazioni, copytrading e letture non circoscritte. | Policy progetto default DENY e classificazione di tutti i tool. I soli cinque percorsi mutanti previsti sono quelli SIM vincolati all’identità e alla risorsa. Gli altri percorsi mutanti restano non invocabili fino a progettazione e autorizzazione separate. | Venue sbagliata, campi finanziari reali, 14 fatti obbligatori assenti o falsi, scope, lettura all, endpoint e liste di esclusione. |
| Cancellazione globale e per intero mercato; dutching/cashout senza fence esplicito; batch vuoto, quantità non positive o chiavi arbitrarie. | Vietare il relay di cancellazioni ampie; solo cancellazione individuale con prova di un fence server-side. Ogni mutazione SIM ha intent persistito, chiave idempotente, dry-run e risorsa espliciti. Decimali stringa, nessuna conversione silenziosa e semantica per gamba. | Fixture di input/output, caso positivo fill sintetico, casi negativi su unità/prezzo/ricevute, replay/chiave in conflitto/risultato ambiguo. |
| POST arbitrario di troubleshooting in PR02 read-only, webhook con URL grezzi o invio a tutte le sottoscrizioni. | Diagnostica PR14 esclusivamente locale e tassonomia chiusa; scope PR02 soltanto GET/HEAD e quattro facciate. Webhook e invii con effetti esterni in revisione non invocabile: servono destinatari autorizzati e prove dedicate. | POST e body arbitrari respinti; scoperta PR02 confrontata per uguaglianza con l'allowlist, no outbound da workflow documentale. |
| Esempi che potevano far passare fixture per autentiche, ack per fill o output parziale/annidato non verificato per completo. | Provenienza vincolata al tipo di fonte e SHA di evidenza per provider o derivati; stato, completezza, ricevute e riconciliazione verificati, schema reader per pagine tipizzate, campo/unità/colonna. | False provenienze, fill senza ricevuta, stato incoerente, briefing e portfolio incompleti, cursori e colonne incoerenti respinti. |
| Due owner discordanti e riassegnazione della diagnostica. | Lo stesso owner in inventario, schema e schede. Setup bundled è documentazione PR14, PR15 contribuisce allo smoke; TIF PR09 è contributo di design sul contratto base PR06, non supporto nativo già attestato. Diagnostica locale spostata insieme ai riferimenti. | 367/367 corrispondenze, 26 schede, 102 archi e zero cicli. |

La prova precedente rileva **21 categorie di regressione e 570 occorrenze** (conteggi sovrapposti, non 570 difetti indipendenti). Sul candidato corretto: **zero riscontri di quelle regressioni** e corrispondenza delle matrici. Oltre agli esempi: **1.102 controlli negativi** (960 wire, 108 schema, 28 policy, 6 reader), quattro transizioni e un fill sintetico positivo. Vedere [prima](audit/V31_BEFORE.json), [dopo](audit/V31_AFTER.json) e [verificatore](audit/verify_v31.py).

## Riprodurre

Checkout in due directory separate: V3 a `7b47b34` e nuovo HEAD documentale V3.1. Da V3.1:

```text
python audit/verify_v31.py <checkout-v3> --expect-defects
python audit/verify_v31.py <checkout-v31>
python audit/verify_documentation.py
python audit/verify_full_coverage.py
python audit/verify_v3_proposals.py
```

Serve jsonschema per l'esecuzione offline. Modello di policy e schemi non sono codice applicativo. Validare l'effettiva integrazione OpenClaw e il provider con run separati e autorizzati dopo il gate iniziale, senza promuovere gli esempi.

## Cronologia pubblica e rischi residui

Nel controllo della cronologia Git pubblicamente raggiungibile (3 branch, head PR, ref di merge; no tag) sono stati rilevati metadati email personali e un identificativo SIM interno in commit storici. Non risultano chiavi dell'utente entro i pattern e i blob esaminati; nessun tentativo di validare segreti, nessuna pubblicazione dei valori. Il controllo non copre oggetti irraggiungibili, fork, cloni, cache o copie esterne. Usare un indirizzo GitHub no-reply o un'identità di servizio prima dei commit futuri, minimizzare gli identificativi nei nuovi documenti. Un nuovo commit non rimuove i metadati storici. Nessuna riscrittura pubblica senza consenso esplicito.

## Gate residui

L'audit documentale non è un via libera all'esecuzione. Rileggere le [regole PR02](MERGE_PROTECTION_PR02.md) e la [verifica effettiva](VERIFICATION_PR02.md). Se mancano ruleset attivi, publisher indipendente con Checks write verificato, o report del candidato testato, non attivare il merge autonomo. Le capacità provider specifiche ancora non provate rimangono bloccate, anziché dichiarate compatibili per inferenza.
