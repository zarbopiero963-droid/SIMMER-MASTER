# R103 — collector neutro e distribuzione locale

Unità 10, #103 e #113 M09. Il collector in memoria non apre socket, non ha
credenziali, non usa un client AI e non può inviare ordini. Gli adattatori
futuri sottoscrivono e alimentano `Collector`; strategie, dashboard e
facciate di lettura possono consumare le stesse viste immutabili. Non è un
nuovo server pubblico né un'estensione implicita dei profili già installati.

- Identità: provider, ambiente, ID nativo mercato, feed e trasporto.
  WebSocket, webhook e polling sono corsie distinte; mai fallback implicito.
- Un adattatore consegna solamente campi di mercato normalizzati e timestamp
  di fonte/ricezione zonati. Le stringhe conservano la precisione originale;
  le chiavi hanno significato concordato con l'adattatore (per il book
  identificare esito, lato e livello). Snapshot sostituisce; delta contiguo
  sostituisce singole chiavi, `null` rimuove. La sequenza intera esplicita
  appartiene a una generazione in memoria per corsia. `subscribe` restituisce
  un token opaco: l'adattatore lo associa alla callback al momento
  dell'iscrizione, mai alla consegna. Una callback pendente della vecchia
  iscrizione non può alimentare, disconnettere o eliminare la nuova.
  Anche `disconnect` e `unsubscribe` richiedono il token: una richiesta
  ritardata di una generazione chiusa è un no-op. Un nuovo binding di
  trasporto richiede un nuovo token; `disconnect` non ruota da solo il
  token, e uno snapshot non duplicato può ripristinare la stessa corsia
  logica (distinto dalla riconnessione). Non trattare un millisecondo
  del provider come sequenza. Non inventare una sequenza se il contratto
  non dimostra l'ordine necessario per ricostruire un delta.
- Nessun delta prima di snapshot iniziale, dopo gap, conflitto o
  disconnessione. Il gap è rilevato prima del controllo cronologico:
  un timestamp regressivo non nasconde la soglia già osservata. Solo un
  nuovo snapshot autorevole, non precedente alla soglia e temporalmente
  coerente, ripristina la vista; non riproduce eventi persi. Il replay
  identico dell'ultima sequenza non aggiorna timestamp né riapre la vista.
- La freschezza della vista composita usa il timestamp di fonte più vecchio
  fra i campi ancora presenti. `field_source_at` li distingue dal timestamp
  di ricostruzione dell'ultimo frame; un delta vuoto o non correlato non
  rinnova campi vecchi. Una vista senza campi usa la data dell'ultima
  ricostruzione significativa. Il limite è inclusivo. Stato non fresco
  non espone valori né chiavi di mercato, anche nella mappa timestamp;
  conserva solo la diagnosi aggregata `oldest_source_at`. Ricezione e lettura
  condividono un massimo temporale locale per generazione. Un arretramento
  raggiunto anche da un frame scartato chiude la vista; serve un nuovo snapshot con
  fonte non precedente alla soglia cronologica preservata. La ricezione
  è separata dalla fonte; non si promette perdita zero.
- `market_data_server(collector, streams)` e
  `serve_market_data_stdio(collector, streams)` sono il compositore MCP
  locale opt-in. Tool `sm_collector_snapshot`, schema
  `collector.snapshot.v1`, consente solo letture con scope intero nella
  lista configurata e non espone alcuna operazione di scrittura,
  sottoscrizione lato client o notifica push alla chat.
- Concorrenza protetta da lock nello stesso processo; vista atomica.
  Limiti: 256 sottoscrizioni predefinite, 4096 campi per vista e per frame.
  Niente persistenza o replica. Il vecchio journal digest e il collector
  Node Polymarket non vengono riscritti, né riclassificati come questo feed.

Le prove unità 10 sono OFFLINE / FIXTURE. Nessuna prova provider, HARD
REAL o H24 implicita. Checkpoint, commit durevole, replay verificabile,
ripristino e discontinuità tra epoche sono unità 11 R103-RECOVERY.
Adattatori, quote/risoluzioni autentiche, estensioni REST o SDK remoti,
recapito alert, misurazione di perdita e soak H24 dipendono dai gate
successivi delle corsie e dalle autorizzazioni specifiche. Nessuna
variazione a LIVE, account, portafogli o credenziali.

Unità 11: [checkpoint e ripristino persistente](R103_RECOVERY.md) sono disponibili tramite un compositore distinto; i limiti in memoria di questa unità non cambiano.
