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
  appartiene a un'epoca in memoria per corsia; non trattare un millisecondo
  del provider come sequenza. Non inventare una sequenza se il contratto
  non dimostra l'ordine necessario per ricostruire un delta.
- Nessun delta prima di snapshot iniziale, dopo gap, conflitto o
  disconnessione. Solo snapshot autorevole non precedente alla soglia
  osservata può ripristinare la vista; non riproduce eventi persi.
  Replay identico dell'ultima sequenza non aggiorna i timestamp.
- La freschezza è della vista ricostruita, non una conferma di esecuzione
  o di aggiornamento di ciascun campo. Si misura dalla data di fonte, non
  dall'ultimo arrivo o heartbeat. Il limite è inclusivo. Stato non fresco
  non espone valori e non è utilizzabile per decisioni. Fonte e ricezione
  sono separate, utili per misurare ritardo; non si promette perdita zero.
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
