# SM-DEC-0007 · Identità SIM e dinieghi nel collaudo Atlas

**4 dicembre 2026. Esito: comportamento riprodotto offline; causa Atlas `UNVERIFIED`.** Riferimento: [rettifica Atlas storico PR02–PR08](ATLAS_RETTIFICA_PR02_PR08_STORICO.md), commit testato da Atlas `f2409df43247651882333a31856d48571b29b5d4`. Il documento originario e la discussione sono ancora disponibili nella [PR #10](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/10) chiusa senza merge. I suoi conteggi (3 PASS, 24 ERROR, 4 NOT_AVAILABLE) sono quelli dichiarati da Atlas, non certificazione; la classificazione aggregata non dice quante delle 24 siano SCOPE_DENIED. Nessuna risposta originale autenticata o copia verificabile del bundle è stata ottenuta.

## 1. Comportamento verificato

[SimmerRestReads._get e _verify_sim_identity al commit Atlas](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/f2409df43247651882333a31856d48571b29b5d4/src/simmer_master/rest_reads.py#L245-L349) e ramo di sviluppo `d980603739163e341325c97a01fa61973c438640`. Tredici fixture uguali su entrambi, 26 esecuzioni. Comando su checkout pulito: `PYTHONPATH=src python audit/sim_identity_fixture_matrix.py`; per il commit Atlas usare il percorso assoluto al verificatore e `PYTHONPATH` verso il suo `src`. Il verificatore inietta un endpoint di prova in memoria, non legge credenziali e non contatta il provider.

| Caso osservato nella fixture | Codice restituito | Richieste fixture prima del risultato |
| --- | --- | --- |
| Chiave o pin SIM locale assenti | BLOCKED_AUTHORIZATION | 0 |
| Identificativo assente/non stringa oppure non corrispondente al pin | SCOPE_DENIED | 1, sola identità |
| Identificativo corrispondente, flag `true` | SCOPE_DENIED | 1, sola identità |
| Identificativo corrispondente, flag assente, `null`, numero o stringa | SCOPE_DENIED | 1, sola identità |
| JSON non valido o diverso da un oggetto | SCHEMA_MISMATCH | 1, sola identità |
| Identificativo corrispondente e flag booleano `false` | Il briefing può proseguire, soggetto alla validazione propria | 2 GET |

Quindi l'assenza del pin locale non spiega, normalmente, un SCOPE_DENIED emesso da questa funzione: `_get` la intercetta prima della rete. Un SCOPE_DENIED isolato non distingue però identificativo/flag errato, e altre funzioni possono usare lo stesso codice per diverso scope. Il flag a `true` è una spiegazione sufficiente se il dato è autentico e il diniego è di questa funzione, ma non prova che controlli d'identità, envelope e autorizzazioni fossero tutti corretti. Un valore locale come `SIMMER_MCP_ALLOW_LIVE=false` non cambia una risposta di Simmer, e non dimostra l'impostazione sul server.

## 2. Contratto provider vs policy locale

- [REST Get Agent Me](https://docs.simmer.markets/api-reference/get-agent-me) e [schema archiviato](../docs_acquired/Get_Agent_Me.md): `agent_id` stringa e `real_trading_enabled` booleano richiesti nell'oggetto di risposta; una risposta mancante/non conforme non dimostra un valore `false`. L'identità restituisce anche proprietà di portafoglio non da pubblicare. [Get Settings](../docs_acquired/Get_Settings.md) documenta separatamente `sdk_real_trading_enabled`; non deduco equivalenza né disponibilità di una modifica autorizzata dalla dashboard.
- [SDK ufficiale 0.27.3](https://files.pythonhosted.org/packages/3e/b3/12e2726989d1197adf00376a46155d283fc7097f744376b19649d59e3018/simmer_sdk-0.27.3.tar.gz), `simmer_sdk/client.py`, preflight: consulta il flag nel controllo di wallet per venue reali, non come prerequisito generale delle letture. L'SDK ufficiale tratta la configurazione reale di wallet ed esposizione come controlli ulteriori; non importiamo le sue conversioni permissive nei controlli locali.
- [MCP ufficiale 3.5.13](https://registry.npmjs.org/simmer-mcp/-/simmer-mcp-3.5.13.tgz), `preflight-gate` e `trade-primitives`: distingue venue SIM e venue reali; il flag attiene alla valutazione reale, non è un vincolo generale per leggere. Le descrizioni archive [MCP](../docs_acquired/MCP_Tools_Reference.md), [Trading guide](../docs_acquired/Trading_Guide.md), [Trade REST](../docs_acquired/Trade.md), [piani](../docs_acquired/API_Overview.md) e [wallet gestito](../docs_acquired/Wallet_Setup.md) sono riferimenti separati, non prova dell'entitlement sul conto.
- Conclusione **di compatibilità, non attestazione runtime**: l'obbligo di flag `false` per ogni lettura autenticata è una scelta applicativa più restrittiva dei controlli osservati in SDK/MCP. È incoerente assumerla come condizione necessaria anche a una futura lettura redatta su un account Pro autorizzato; non è però sicuro rimuoverla in blocco. Alcuni endpoint aggregano più venue; il metodo è condiviso anche con il percorso di scrittura SIM (`execution/sim_order.py`).

## 3. Lavoro registrato prima della certificazione

1. **Evidenza mancante**: nel collaudo autenticato esplicitamente autorizzato, raccogliere un'attestazione redatta sullo SHA corrente: sorgente e versione, HTTP/status/envelope, tipi/presenza dei due campi, pin configurato sì/no, confronto identità sì/no, stato del flag in `true|false|assente|non_booleano`, fase esatta del diniego. Mai chiavi, ID grezzi, risposte integrali, bilanci, indirizzi o dati LIVE nel report. Se arriva un bundle autentico, verificare digest e provenienza indipendentemente prima di usare i risultati.
2. **Letture**: progettare controllo di identità separato, con configurazione fidata; solo GET documentate/allowlistate, proiezione dati minima e namespace/filtri SIM verificati dove pertinenti. Classificare per rotta: keyless, autenticata neutrale e redatta, esplicitamente SIM oppure mista/non verificata. Per le ultime, mantenere il gate esistente finché schema, filtri e provenienza non sono provati; nessun fallback a venue reale. Esporre all'operatore cause fisse e senza dati riservati (configurazione locale, identità assente/non valida, mismatch, flag mancante/non valido/attivo). Non usare il codice generico per attribuire una causa provider.
3. **SIM e LIVE**: lasciar invariati lato runtime i vincoli. Per la scrittura SIM mantenere la preflight stretta con pin verificato e booleano `false`, allowlist esplicita `venue=sim`, no fallback, idempotenza e conferma della risposta; qualsiasi eventuale futura variante richiede revisione dedicata. Per LIVE, OFF indipendentemente dal flag, dal piano o dal wallet. Nessun aggiornamento account, profilo, wallet o trading in questo riesame.
4. **Gate certificazione**: test positivi e negativi su separazione read/SIM/LIVE, zero accessi trasversali o mutazioni, prove autentiche redatte e revisione indipendente dopo PR26. Non presentare fixture come prova provider; non chiudere la lacuna finché non è giustificata o risolta per ogni rotta pertinente.

## Consolidamento: separazione limitata alla risposta di identità

[`AgentMeResponse`](https://docs.simmer.markets/openapi.json#/components/schemas/AgentMeResponse)
dichiara `agent_id` e un flag booleano; il flag attesta abilitazione al trading
reale, non la validità della risposta di identità. Il sorgente SDK 0.27.3 usa
questo flag nel controllo della disponibilità del wallet reale. Solo
`sm_agent_status` (proiezione locale di GET `/api/sdk/agents/me`) usa la
verifica di corrispondenza senza richiedere flag falso. Non emette il flag,
indizi finanziari, quote, ID grezzi, saldo o informazioni sul livello del piano.
Sono obbligatori chiave esplicita, pin, corrispondenza e flag del tipo provato.
Non segue nessuna seconda chiamata e gli output MCP restano invariati.

Briefing e gli altri accessi protetti conservano il requisito di account
SIM-only. La scrittura SIM conserva il gate e tutti gli altri controlli.
Nessuna nuova rotta, autorizzazione, spesa o accesso reale. Diagnostica fissa
e senza valori: key, pin, identità malformata, identità diversa, flag mancante,
flag non booleano, flag vero non autorizzato per SIM-only. Il test copre anche
stringhe anomale e prova il mancato passaggio ad altre rotte.

La causa autentica del precedente diniego Atlas rimane **UNVERIFIED**. Il
miglioramento è validato offline; non prova la risposta dell'account reale,
compatibilità completa del piano Pro, né abilita accessi a dati finanziari.
