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
  account/ID agente SIM verificato e le due voci indicate nel notebook.
  Il codice non conserva le chiavi. Il REPORT non include saldo, posizioni,
  account ID, payload, output raw o segreti. Non salvare gli output del
  notebook pubblico. Non configurare un secret LIVE, wallet o privilegi di
  trading. Il laboratorio non ha percorso per mutazioni o HTTPS in ascolto.
- Un preflight REST limita le letture ad agente atteso con flag LIVE false.
  Il secondo profilo aggiunge confronto del solo bucket SIM tra REST,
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

The [Get Agent Me specification](https://docs.simmer.markets/api-reference/get-agent-me.md)
requires a top-level string `agent_id` and boolean `real_trading_enabled`.
The [venues guide](https://docs.simmer.markets/venues.md) documents `sim`
as a virtual venue selected per operation, not a setting proven by an
identity response. `sim_pnl` being present is a diagnostic hint only.
An HTTP 200, valid ID, SIM metric, or dashboard greeting by itself is not
evidence that real trading is disabled. The Colab lookup retains the
explicit `false` guard and never uses a nested flag or an inferred value.
Its redacted diagnostic separates HTTP/authentication, payload shape, ID
validity, SIM indicators, and absent/null/non-boolean/true/false flag.
No production endpoint besides the single read is available in this notebook.
