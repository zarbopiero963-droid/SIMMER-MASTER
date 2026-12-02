# SIMMER MASTER · Piano master di test (proposta)

Non contiene test implementati o risultati operativi. Un PASS dell'audit documentale non è un PASS di rete, simulazione, account, compatibilità, sicurezza o produzione.

| Stato | Uso |
|---|---|
| DOCUMENTED_ONLY | Contratto citato, non verificato in esecuzione |
| PASS_FIXTURE | Esecuzione deterministica con fixture sintetiche o replay chiuso |
| PASS_AUTHENTIC_READ | Lettura effettiva verificata con identità/scope leciti e tracciati; non implica capacità di scrittura |
| PASS_AUTHENTIC_SIM | Prova effettiva, con autorizzazione esplicita, account SIM isolato e riconciliazione post-test; non è live |
| NOT_RUN / FAIL | Non eseguito / eseguito con esito negativo |
| BLOCKED_AUTHORIZATION | Manca chiave, scope, ambiente, titolarità o consenso necessario |
| BLOCKED_PROVIDER_CONTRACT | Mancano contratto, endpoint verificato, capacità nativa o condizioni del provider; annotare la prova mancante |
| OUT_OF_SCOPE | Reale, wallet, pagamenti, claim, Telegram, pronostici; verificare che rimangano non raggiungibili |

## FAST (offline, ogni PR)

1. Controllare JSON schema e campi ignoti, compatibilità di versione, mapping ID/venue/unità/decimali/UTC, esclusione dei mercati ambigui e assenza di fallback semantico.
2. Policy fail-closed per qualsiasi venue diversa da SIM nelle operazioni virtuali; scambio YES/NO versus BUY/SELL, quantità anomale e input duplicato; un tentativo non consentito deve produrre zero chiamate upstream e zero scritture.
3. Nessun token o chiave wallet, nessuna route di pagamento/claim/deposito/real trade, nessuna credenziale ereditata dallo SDK; redazione errori e verifica di log e artefatti.
4. Mapping stato 401/403/429/5xx, rate budget per endpoint, nessun retry a pagamento, no redirect con bearer e timeout limitati.
5. Documento di piano per PR con prova e disponibilità Free/Pro/Elite, quote e costi anche se N/A; lint Markdown, link e checksum manifest.

## HARD (ambiente isolato prima di ogni proposta di rilascio)

| Area | Prove e criterio verificabile |
|---|---|
| REST + SDK | Schema inatteso, paginazione incoerente, 429 sotto concorrenza, timeout e scadenza chiave; parità schema e provenienza senza nascondere divergenze, nessuna azione implicita da inizializzazione SDK |
| MCP | Negoziazione protocollo e tool discovery/list, lettura autorizzata/fixture, schema negativo, auth con token errato/scaduto, varianti stdio e HTTP; prova per singolo client, versione esatta e tipo di tunnel, se presente |
| WS/replay/webhook | Caduta connessione, duplicati, disordine, gap, resume, backpressure, cursore espirato, firma/nonce/replay invalidi solo se il contratto provider li documenta; classificazione poll/interno/native sempre esplicita |
| Correct Score e portafoglio | Mapping ambiguo, esiti mancanti, prezzi stantii, spread, dutching non fattibile, zero-fill/partial/full cashout virtuale, SL/TP simultanei, verifica saldo ed esposizione; niente motore pronostici |
| Ordini e batch | FOK zero fill se insufficiente; FAK riempie solo la parte subito disponibile; GTC fino a cancellazione e GTD scade; race cancel/replace/fill, duplicati, rollback atomico e risultati per riga in best-effort; esclusivamente fixture in mancanza di CLOB SIM nativo |
| Replay H24 | Arresto a metà evento/checkpoint, riavvio deterministico, rotazione log, feed stantio; isolamento tra due agenti e strategie, quota concorrente, settlement duplicato, annulli e mismatch con sorgente |
| Rollback | Ripristino versione precedente più snapshot read-only e compatibilità di schema; simulare errore durante migrazione e recupero da backup verificato; riconciliare contatori, hash e fondi virtuali prima/dopo |

## Due gate autentici, separati

- **Autentico read-only:** autorizzazione, ambiente e scopo dichiarati; eseguire solo operazioni consentite, controllare stato e struttura, redigere payload sensibili, catturare SHA/query e rate limit documentato o osservato. Nessuna autorizzazione dedotta da una risposta pubblica.
- **Autentico SIM:** fase futura. Richiede esplicita autorizzazione per operazioni virtuali, account/chiave dedicati e verificati, budget massimo in $SIM, target/venue controllati in modo fail-closed, assenza di credenziali wallet/chiavi reali, nessun pagamento e snapshot/rilettura riconciliati. Negli altri casi `BLOCKED_AUTHORIZATION` o `BLOCKED_PROVIDER_CONTRACT`. Nessun test nativo dei tipi CLOB per analogia con una fixture.

## Evidenza da consegnare

Ogni PR futura cita identificativo di roadmap, SHA, host/OS/lib/client e trasporto senza segreti, contesto documentale versionato, test eseguiti e comando riproducibile, criteri numerici quando pertinenti, conteggio PASS/FAIL/SKIP/BLOCKED, output e checksum, classi FAST/HARD/SIM; indica anche cosa non è stato eseguito e perché. Non contare gli SKIP come successi. Il revisore indipendente rilegge gli output, ripete un campione e verifica recovery/rollback. Nessun merge, release, upgrade, schedulazione H24 o apertura di endpoint remoti senza approvazione.
