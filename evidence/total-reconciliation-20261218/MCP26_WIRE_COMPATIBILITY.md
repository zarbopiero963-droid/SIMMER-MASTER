# MCP26-WIRE — compatibilità nativa e confini

Mandato [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7960774214).
Base immutabile `ac7e0a6862d7f9b48e30f133c7c378892ee550d3`, tree
`4b1df7ad39def7ef2ea6e4f8290c236e9557862a` (#167, CI post-merge 2/2).
DAG 78 unità principali + 19 condizionali; 41/78 effettive prima di WIRE.
Nessuna nuova esposizione, nessuna modifica alle credenziali o contratti
dei provider, nessun invio di ordini. LIVE OFF, MAINNET OFF, €0.

## Riferimenti ufficiali

- [Migrazione SDK Python](https://py.sdk.modelcontextprotocol.io/migration/)
- [SDK Python v2.4.0](https://github.com/modelcontextprotocol/python-sdk/tree/v2.4.0)
- [Trasporto 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)
- [Cache e isolamento client](https://py.sdk.modelcontextprotocol.io/client/caching/)

## Superfici e protezioni

I registri originali di PORT restano immutati. I 35 profili/323 occorrenze
dei descrittori completi (inclusi schemi e annotazioni) sono confrontati
con i golden originali di 6f1437ebb, sia in modalità legacy che moderna.
Gli stessi strumenti esistenti sono disponibili senza aggiunte di
capacità; il nuovo SDK usa tipi snake_case interni ma alias wire invariati.
Titoli informativi generati dai precedenti schemi admin sono ripristinati
mediante override del metodo pubblico `list_tools`, senza intervenire
nella convalida o nel dispatch nativo. Il client modello SDK2 aggiunge
il valore predefinito resultType; il protocollo moderno lo richiede,
mentre la proiezione per le versioni legacy resta di competenza SDK.
La proiezione admin nativa SDK2 rende più compatto il JSON testuale e
redige i dettagli di eccezioni/valori invalidi che SDK1 mostrava.
Confronto diretto con SDK1 su sei chiamate fixture: successo JSON,
rifiuto di scope, rifiuto tipo errato, proposta locale fittizia,
audit fittizio e nome sconosciuto. Stessi esiti e dati semantici;
non si ripristinano dettagli di input sensibili nei messaggi di errore.
Nessuna nuova concessione amministrativa o risorsa è creata.

- STDIO: quattro revisioni legacy già supportate; modern 2026-07-28 e auto.
- HTTP locale/protetto: 2025-03-26, 2025-06-18, 2025-11-25; modern esplicito
  2026-07-28 con envelope per richiesta, method/name coerenti;
  niente sessioni server-side, fallback o SSE permanente.
- OAuth: verifica per richiesta, audience, issuer, subject, scope, expiry,
  revoca e queue serialize-before-verify invariati; no-store e hint
  nativi zero/private per metodi cacheable; tools/call non cacheable. Il nuovo
  protocollo non sostituisce queste garanzie.
- Rifiuto header duplicati, mismatch, metadata moderni con header legacy
  o assente, param header non dichiarati da nessun contratto corrente,
  ID ambiguo, JSON duplicato e valori non finiti sul percorso moderno.
- Nessun provider dispatch durante discovery, nessun accesso account
  attraverso la risorsa catalogo, nessun inoltro di credenziali.
- Quota locale: `server/discover` autentico solo sul percorso moderno;
  le chiamate effettive continuano a consumare quota.

## Evidenze e separazione

I test in `test_mcp_sdk_port.py`, `test_mcp_sdk_wire.py`,
`test_a1_toronto_account_http.py`, `test_hrm12_local_grant_quotas.py`
e la suite esistente usano SDK reale, trasporti loopback/STDIO e fixture.
Il test PR15 valida ogni tool annunciato nei tre profili della gateway
attraverso il client reale legacy e modern, inclusi input invalidi,
manifest, risorse e negazioni. Il test quota prova entrambi i protocolli.
Quattro mutation mirate (param header non dichiarato, numero non finito,
campo JSON duplicato, metadata routing moderno senza versione) sono
rilevate per asserzione, non per errore di import.
Non sono prove di accesso autentico ai provider o di compatibilità
ChatGPT/Claude. I benchmark locali migrano i client; gli audit storici
R22/reconciliation e gli script di certificazione storica vincolati
a SHA/SDK specifici rimangono riproducibili sul relativo checkout,
non rinominati come certificazioni SDK2. I gate HRM-05, Q5 e H24 restano
separati, NOT_RUN per la nuova versione sui client reali. L'errore del
pilot precedente non è attribuito definitivamente al protocollo.
Il finding journal preesistente #102 resta separato, non risolto da WIRE.

### Checkpoint autore (22 dicembre 2026, 18:13 UTC)

- Suite completa locale sul candidato prima dell'ultimo hardening
  dell'envelope e del test admin semantico: 1.273 test,
  1.236 PASS, 37 SKIP, 0 FAIL/ERROR; gli skip storici rimangono.
- Delta finale: 38 test mirati PASS (suite WIRE/PORT, account Toronto,
  catalogo, quote di accesso locale e diagnostica bootstrap); suite
  STDIO PR15 sui due protocolli PASS con gli stessi criteri e rifiuti.
- Installazione wheel su virtualenv pulito con `--no-index`,
  dipendenze in wheelhouse, `pip check` PASS; 9 test WIRE/PORT
  sull'artefatto finale installato PASS (anche con Pydantic risolto 2.14.4).
- Provider certification OFFLINE 89/89 (fixture), Node 69/69.
  Verificatore statico 367/367, censimento strutturale 264 righe.
- Benchmark STDIO (fixture): 3 × 1.000 misure, limiti storici rispettati;
  nessuna certificazione di prestazioni VPS/H24.
- Revisione indipendente e CI sullo SHA remoto finale obbligatorie
  prima del merge. Non sommare prove di commit/ambiente differenti.

### R2 — correzione dei finding indipendenti

Revisione R1 [#168](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/168#issuecomment-7962502047):
NON APPROVABILE, nonostante i golden e le prove mirate.

- **B1 Colab**: il test HARD separato ha riprodotto nove regressioni
  (146/155 PASS) non presenti nella base SDK1 (155/155 PASS).
  I runner laboratorio e HTTP ora selezionano esplicitamente GUI/API del
  client per i due pin documentati (1.29.0 storico, 2.4.0 attuale).
  Nessun tentativo automatico su una versione differente. Il notebook
  unificato rigenerato incorpora il runner compatibile senza cambiare
  gli SHA storici, conferme, credenziali o condizioni dei test.
  R2: 37/37 test Colab sull'SDK2; stessa famiglia lettura e STDIO sul
  package base/SDK1 16/16 con lo script nuovo.
- **B2 serverInfo.version**: 29/35 varianti senza versione esplicita
  perdevano il default SDK1. Il costruttore dichiara la distribuzione
  MCP realmente installata, preserva tutte le versioni esplicite
  (gateway 0.2.0 e fixture 0.1.0); test legacy in tutte le varianti e
  serverInfo sul wire effettivo HTTP/STDIO moderno.
- **B3 HRM24/CI**: il runner riutilizzabile accetta i due pin espliciti,
  modalità legacy di default e 2026-07-28 solo con SDK2. Harness
  kernel negativo senza accesso di rete: su checkout sintetico locale
  con tree verificato `1acff96bb20f0f9d2ee3f3ef6c05edf0cdcbe070`
  43/43 denials legacy + 43/43 modern, zero dispatch provider e
  socket IPv4/IPv6 EPERM, nessuna chiave o operazione. Questo non
  promuove alcun HRM autentico. Il vecchio hash/report resta evidenza
  storica, non viene sovrascritto.
  Il precedente discovery unittest saltava le directory senza
  `__init__.py`. Il gate CI usa `run_full_offline` che raccoglie anche
  HARD, FAST, audit e PostgreSQL (solo fixture esplicita; altrimenti skip),
  deduplicando esattamente lo stesso file/classe/metodo importato da
  wrapper. Discovery locale: 1.469 casi unici, 31 import duplicati
  soppressi; 1.154 top-level, 66 fast, 155 hard, 89 provider,
  3 audit, 2 PostgreSQL. Non viene omesso o indebolito alcun test.
  Suite completa R2 e CI/revisione sul candidato remoto da concludere.
- Benchmark R1 HTTP fixture concluso: p95 massimo 53,826 ms,
  p99 79,942 ms, handshake p95 6,381 ms, picco 77.400 KiB.
  Soglie rispettate, nessuna certificazione H24.

Conteggio effettivo invariato 41/78 fino alla chiusura verificata di WIRE.
