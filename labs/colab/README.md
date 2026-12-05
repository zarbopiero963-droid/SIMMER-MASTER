# SIMMER MASTER MCP TEST CENTER

Laboratorio Colab indipendente da FUTODDS. Aggiunta al pacchetto di revisione
della V3.1, non sostituisce le 26 schede e non cambia alcuna protezione.

## Uso e confini

- Aprire il notebook da un commit GitHub pubblicato, scegliere runtime CPU,
  inserire il relativo SHA esatto e spuntare la conferma. Nessuna risorsa
  a pagamento. `offline` non legge Secrets e nega il trasporto provider.
  Il runtime ospita un vero client MCP Python e il vero STDIO locale, non
  un client ChatGPT o OpenClaw e non un endpoint su VPS.
- Le modalità `provider-read` e `provider-read-sdk` richiedono un
  ID agente atteso e le due voci indicate nel notebook.
  Il codice non conserva le chiavi. Il REPORT non include saldo, posizioni,
  account ID, payload, output raw o segreti. Non salvare gli output del
  notebook pubblico. Non configurare un secret LIVE, wallet o privilegi di
  trading. Il laboratorio non ha percorso per mutazioni o HTTPS in ascolto.
- Il preflight `provider-read` verifica l'identità attesa senza dedurre il modo
  dal flag. Restano consentiti soltanto salute e identità. Il profilo
  `provider-read-sdk` richiede il flag `false` esplicito e aggiunge il
  confronto del solo bucket SIM tra REST,
  SDK 0.27.3 fissato con SHA-256 e MCP. Dati non confrontabili o diversi
  tra le tre istantanee sono inconcludenti, non PASS. Il portafoglio va
  letto solo col filtro SIM. Briefing/context sono esclusi per possibili
  effetti lato provider. WebSocket diretto rimane blocco documentale:
  i tick lato provider nella guida rischio non attestano un endpoint
  WebSocket client. Non si aggiungono URL dedotti o fallback.
- Il report elenca tutti i 24 ID con prerequisiti; nessuno viene
  promosso automaticamente. Una lettura osservata è un'evidenza da
  riesaminare sul candidato, non una certificazione del relativo gate.
  La preparazione fuori Colab è distinta dalla prova su Colab.

## Mappa di prova

| Parte dei 24 casi | Quanto può preparare il notebook |
| --- | --- |
| HRM-01–03 | Installazione locale e configurazione documentata. Atlas, routing e TLS remoti richiedono ambiente autorizzato differente. |
| HRM-04–08 | Discovery, validazione schema e invocazioni locali consentite. Autenticazione privata esterna, ChatGPT HRM-05 e OpenClaw HRM-06 restano prove separate. |
| HRM-09–10 | Lettura provider circoscritta e possibile confronto sul solo portafoglio SIM. Nessun equivalente autenticato in esecuzione offline. |
| HRM-11/13 | Preparati nella matrice, non eseguibili da questo notebook; autorizzazione del proprietario distinta per eventuali mutazioni SIM. |
| HRM-12/14–18 | Test software separati per concorrenza, isolamento, interruzione, revoca e riconnessione; non certificati da una sessione STDIO Colab. |
| HRM-19–23 | H24, rollback e prestazioni richiedono staging autorizzato. Il runtime Colab è effimero. |
| HRM-24 | Negative locali per input LIVE e catalogo READ; non provocano azioni reali per dimostrare il blocco. |

Fonti: [piano dei 24 casi](../../evidence/reconciliation-0010/closure-plan/HARD_REAL_CASE_PLAN.tsv),
[roadmap HARD_REAL_MCP](../../roadmap/HARD_REAL_MCP.md),
[documentazione ordine e rischio archiviata](../../docs_acquired/Risk_Management.md).
Sono validati gli schemi di tutti i 137 contratti canonici; il catalogo reale
del profilo scelto contiene soltanto gli strumenti concessi. Non tutti i
contratti sono eseguibili, né vanno invocati indiscriminatamente.

Prova CLI equivalente, su checkout pulito e Python con pacchetto installato:
`python -I labs/colab/check_lab.py --sha SHA --report /percorso/nuovo.json`.
Il report non prevede caricamento automatico e non include outputs o credenziali.

### Compatibilità Python 3.13

Il bootstrap non usa `ensurepip` né richiede un `pip` nel Python del
runtime. Crea un ambiente isolato con `venv --without-pip`, verifica il wheel
[pip 25.3](https://pypi.org/project/pip/25.3/#files) tramite SHA-256 e lo
installa solo nell'ambiente nuovo. Nessun pacchetto di sistema viene
modificato. Se il bootstrap fallisce, il notebook mostra la fase, il codice
di uscita e la coda di stdout/stderr prima di qualunque accesso ai segreti.
Lo SHA del runner, la modalità predefinita offline e i gate finanziari sono
invariati. "Offline" riguarda le richieste a Simmer; il bootstrap scarica
codice e dipendenze pubbliche.

Il notebook mostra i risultati delle prove locali e l'esito di tutti i
24 casi autentici separatamente. Il report redatto viene pubblicato in
`/content/simmer-colab-redacted.json` al termine dell'esecuzione corrente
e scaricato con `google.colab.files.download`. La seconda cella ritenta
solo il download. Su GitHub Actions, che non ha /content né l'interfaccia
Colab, resta il percorso temporaneo privato. Un'esecuzione interrotta
non offre il download di un report precedente.

### Diagnose the Agent ID lookup

The [Get Agent Me specification](https://docs.simmer.markets/api-reference/get-agent-me)
documents a top-level string `agent_id` and boolean `real_trading_enabled`.
The lookup uses the ID independently for identity only. It displays the
provider flag separately (including missing, null and wrong types), never infers
SIM or LIVE, and never opens a second route. The Test Center's `provider-read` is restricted to public health and pinned
identity. `provider-read-sdk` retains strict SIM portfolio checks.
See the [mode separation plan](../../docs/OPERATING_MODE_BOUNDARIES.md).

### Collaudo REST automatico, separato da MCP

`SIMMER_SWEEP_REST.ipynb` è autonomo (solo libreria standard). Incorpora
l'inventario di 88 operazioni dall'OpenAPI ufficiale archiviato. Il confronto
del 5 dicembre 2026 con l'[OpenAPI pubblicato](https://docs.simmer.markets/openapi.json)
ha trovato gli stessi 88 abbinamenti metodo/percorso; questo non prova
che siano tutti consentiti dall'account, né che gli schemi siano invariati.

Dopo il confronto dell'identità fissata, il notebook tenta al massimo 11
GET su una lista fissa: identità, salute, versione, catalogo SIM, dettaglio
e storico di un ID UUID campionato dal catalogo, Fast Markets, opportunità,
catalogo skill e due leaderboard pubbliche. Il dettaglio e lo storico non
partono se il catalogo non fornisce un ID valido. Nessun inventario dinamico
può autorizzare una richiesta. Le rotte pubbliche non ricevono la chiave.
Per i mercati le letture non implicano alcuna facoltà di trading.

Il report distingue proiezioni minime verificate da HTTP 200 senza schema,
risposte vuote, limiti, rifiuti e chiamate bloccate/non eseguite. Nessuna
scrittura né lettura finanziaria dell'account (portafogli, ordini, wallet):
briefing e context restano esclusi per possibili effetti lato provider.
Si interrompe su mancata corrispondenza dell'identità, 401, 402 o 429;
nessun retry, redirect o cambio provider. Il report non contiene payload,
chiavi, Agent ID o ID di mercato. Una prova REST non certifica MCP, SDK,
WebSocket o i casi HRM. Per riprodurre il notebook eseguire
`python labs/colab/build_rest_sweep_notebook.py` a partire dallo stesso commit.

### Laboratorio unico: primo lotto storico (v1)

Aprire `SIMMER_LAB_UNICO.ipynb`. Il primo blocco conserva le
[11 osservazioni storiche redatte](../../evidence/colab/REST_FIRST_11_REDACTED.json)
separatamente dagli esiti del nuovo lotto. Dopo un controllo dell'identità,
tenta il catalogo skill filtrato (analytics e utility), skill in evidenza,
catalogo importabile e una leaderboard pubblica. La lettura di due pagine
SIM da 10 record è facoltativa, prevede una seconda pagina soltanto se la
prima è piena e non segue link o cursori del server. I test su una singola
categoria, venue o pagina non certificano la disponibilità per ogni input.

Il limite è otto GET per lotto, incluso il controllo identità, con una
richiesta alla volta. Un 429 conserva Retry-After e sospende il lotto
fino all'orario indicato sul successivo avvio; al massimo un secondo
tentativo per lo step limitato. Un 402 blocca la ripresa senza alcun
flusso di pagamento. Nessun fallback, redirect, mutazione o accesso a
wallet/posizioni/ordini. I test di account e tutti i POST/PATCH/DELETE
restano separati. I GET briefing/context restano esclusi.

Il JSON cumulativo contiene PASS, FAIL, BLOCKED o NOT_RUN per 88 operazioni.
PASS richiede il controllo rispetto al corrispondente schema 200 OpenAPI
archiviato quando presente; un 200 senza schema, un esito storico
proiettato o un campione vuoto non diventano PASS. I limiti documentali per
Free/Pro/Elite sono riportati quando la [tabella ufficiale](https://docs.simmer.markets/api/overview#rate-limits)
specifica la rotta, nell'ordine Free, Pro, Elite. Non inferiamo dal limite
l'abilitazione del piano dell'account.

Il checkpoint è locale, atomico e autenticato con i segreti correnti e
l'impronta del programma. Nessuna chiave, ID o risposta grezza viene
salvata. Il runtime Colab è effimero: per una nuova sessione si scarica e
reimporta esplicitamente il checkpoint privato, senza collegare Drive.
Non condividere il checkpoint. Le richieste completate non vengono
rinviate; un'interruzione fra risposta e salvataggio può richiedere
la ripetizione del singolo GET.

La sezione MCP/SDK usa le celle del Test Center già pinato. Verifica
strutturale dei 137 contratti e discovery locale non equivalgono a prove
autentiche di tutti gli strumenti. SDK portafoglio SIM mantiene i suoi
gate. WebSocket è bloccato finché manca un contratto verificato.
Nessuno dei 24 HRM viene promosso dal report REST.

### Laboratorio unico v2: giro automatico e motivazioni per rotta

La [matrice 88 operazioni](../../evidence/colab/REST_OPERATION_REVIEW.csv)
riporta metodo, percorso, puntatore OpenAPI, parametri obbligatori, motivo
del blocco e stato precedente per ogni riga. Delle 60 righe già bloccate:
36 metodi non GET sono esclusi, 19 GET sono sensibili, 3 GET hanno
possibili effetti lato provider (compresa l'emissione del nonce wallet),
2 avevano solo campioni skill vuoti/assenti. Nessuna di queste osservazioni
dimostra un diniego Free/Pro/Elite. Un eventuale 403 è un diniego osservato
con causa non verificata, non una deduzione sul piano.

Il report conserva i [due lotti precedenti](../../evidence/colab/REST_LAB_ROUND_2_REDACTED.json)
senza riprovare la leaderboard di venue già validata. Tra le sette
osservazioni precedenti con proiezione, identità, dettaglio e storico
prevedono schema ufficiale verificabile. Catalogo, Fast Markets, opportunità
e versione hanno schema 200 vuoto nell'archivio: niente PASS inventati.
Le due leaderboard generali prima solo HTTP/JSON hanno invece uno
schema nell'OpenAPI e vengono ricontrollate. La salute resta non tipizzata.

Una conferma avvia un giro seriale unico: query skill documentate per
weather/trading, ricerca per testo e skill in evidenza; dettaglio skill
solo se l'API fornisce uno slug pubblico valido. Per dettaglio/storico
mercati, l'UUID viene dal catalogo SIM. I campioni pubblici di dipendenza
sono conservati solo nel checkpoint privato autenticato, mai nel report.
Le due pagine da 10 del catalogo sono attive di default, disattivabili
nella stessa cella. Nessuna paginazione oltre la seconda pagina,
autorizzazione implicita o ripetizione indiscriminata dei primi lotti.

Diagnostica separata timeout, DNS, rete, TLS/certificato e HTTP. Al massimo
un nuovo tentativo per GET idempotente su rete, timeout, DNS, HTTP 500/502/503/504
o 429 con attesa compatibile. Attese lunghe o budget esaurito si fermano
e lasciano il checkpoint. Budget: fino a 28 richieste e 100 secondi per
avviare nuove richieste, con timeout per richiesta di 8 secondi. Nessun
retry su TLS, pagamento, autenticazione, schema non conforme o 404.
Il checkpoint v2 ha un'impronta distinta: i lotti precedenti sono incorporati
come osservazioni, non richiedono l'import del checkpoint v1.

REST, MCP, SDK e WebSocket restano separati. LIVE OFF.
