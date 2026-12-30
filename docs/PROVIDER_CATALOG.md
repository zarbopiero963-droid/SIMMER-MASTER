# Catalogo dei provider

Che cosa pubblicano i provider, tenuto aggiornato da solo in un file privato: sport, campionati, partite, mercati con esiti e prezzi.
**Non serve un conto PAPER**, né una strategia o una chiave; non crea, modifica o avvia nulla. Funziona anche a strategie ferme o con una
ripresa in sospeso, perché non apre i ledger.

Stato: codice e prove offline con dati finti. **Nessuna prova con i provider veri, su Windows o con un client MCP vero.**

## Uso

```
simmer-master-catalog run    --folder CARTELLA            # resta acceso e aggiorna, ogni 30 minuti
simmer-master-catalog once   --folder CARTELLA            # una lettura, poi termina; se non è ancora ora, NOT_DUE e codice 3
simmer-master-catalog status --folder CARTELLA
simmer-master-catalog readings --folder CARTELLA --filter provider=KALSHI   # le ultime letture
simmer-master-catalog search --folder CARTELLA --filter kind=LEAGUE --filter sport=Soccer
simmer-master-catalog mcp    --folder CARTELLA            # server STDIO, solo lettura del file
```

- La cartella deve esistere ed essere solo del catalogo; su Linux privata (`0700`). Su Windows il programma non controlla i permessi: usarne una nel profilo dell'utente.
- `--providers KALSHI SX_BET SX_BET_TORONTO` (senza: i primi due), `--every-minutes` 5–1440, `--keep-days` 30, `--max-mib` 1024,
  `--min-disk-mib` 1024 e `--min-memory-mib` (spento; 0 spegne entrambi). Un valore che non si riesce a leggere non basta mai: su Windows la memoria oggi non si
  legge, quindi `--min-memory-mib` ferma ogni lettura con `MEMORY_UNKNOWN`.
  Le soglie si controllano **prima di ogni richiesta** e di nuovo prima di scrivere: sotto soglia non si chiede nulla al provider, non si dimentica
  nulla, si annota solo perché la lettura si è fermata, e l'ultimo catalogo resta consultabile. Riprova dopo un quarto d'ora.
  Con `complete` vero **e** un `code`, l'elenco è intero ma il controllo dei mercati che non mostra più è rimandato: riprova allo stesso modo.
- Un solo programma per cartella (`ALREADY_RUNNING`, codice 4). `mcp`, `status`, `readings` e `search` leggono insieme a lui e non scrivono nulla.
- **Avvio con il sistema:** su Linux c'è un'unità di esempio, `ops/catalog/simmer-catalog.service`, da installare a mano. L'unità usa un utente proprio,
  da creare prima (`useradd --system --shell /usr/sbin/nologin simmer-catalog`). La cartella `/var/lib/simmer-catalog` è solo sua: anche `status`, `search` e il
  server MCP vanno eseguiti con quell'utente, per esempio `sudo -u simmer-catalog …/simmer-master-catalog mcp --folder /var/lib/simmer-catalog`. Chiunque
  altro, `root` compreso, riceve `FOLDER_NOT_PRIVATE`. Su Windows non c'è ancora
  nulla di pronto: lo prepara il pacchetto di installazione.

## Che cosa c'è

| Provider | Elenco letto | Prezzi |
|---|---|---|
| Kalshi | serie della categoria Sports e loro eventi aperti, con i mercati | quelli pubblicati con l'elenco |
| SX Bet, SX Bet Toronto | sport, campionati con eventi aperti, mercati attivi | `null`, con `NEED_A_READ_KEY`: servono una chiave e un'altra lettura |
| Polymarket | niente: `LIST_NOT_SUPPORTED` | – |

- Codici, nomi e stati sono quelli del provider. Lo stesso campionato ha codici diversi in provider diversi e nessuno li abbina. Una serie Kalshi è
  di solito un campionato **con un tipo di mercato**.
- Un dato non pubblicato è `null`, mai zero. L'inizio di un evento Kalshi manca se il provider ne pubblica due diversi, il tipo
  se ne pubblica due diversi.
- **I prezzi sono vecchi per natura**: `last_ms` dice di quando. Servono a guardare; il motore PAPER decide solo sui propri book dal vivo.
  Il catalogo non tiene uno storico dei prezzi e non contiene i book.

## Completa, parziale, sparita

- Ogni pagina è scritta per intero o per niente. Se la lettura si ferma, ciò che è stato letto vale e `status` dice perché (`code`), con l'ora
  dell'ultima lettura completa.
- **Completa** vuol dire arrivata all'ultima pagina, non fotografia di un istante. Se un mercato compare in due pagine l'elenco si è mosso durante la lettura:
  `LIST_CHANGED_WHILE_READ`, non è considerata completa. Lo stesso se compare due volte nella stessa pagina.
- Solo una lettura completa può dire che qualcosa non c'è più: diventa `NOT_OBSERVED`, che **non significa chiuso**. I mercati spariti vengono
  allora chiesti per codice, fino a 300 per lettura; se il provider risponde, `state` riporta la sua parola e `over` è vero solo se c'è un esito finale. Se nella stessa risposta
  ne parla in due modi diversi, il mercato resta com'era.
- Ogni elenco (`scope`) vale per sé: ciò che manca in uno ma c'è in un altro resta osservato.
- `new_since_ms` trova ciò che è comparso dopo la prima lettura completa del suo elenco. La prima volta tutto è nuovo, quindi niente lo è.
- `OBSERVED` vuol dire «nell'ultima lettura completa»: di quando sia lo dice `complete_ms` in `status`. Se un provider non si legge più, per esempio
  perché tolto da `--providers`, le sue voci restano così, con la loro data.
- Un elenco di eventi o mercati del tutto vuoto, con i campionati presenti, è trattato come un guasto (`LIST_EMPTY`): non fa sparire nulla.
- Ciò che non è più in nessun elenco si dimentica dopo `--keep-days`; se torna, risulta nuovo.

## Guasti

- Rete o risposta non valida: nuovo tentativo dopo 15 minuti, gli altri provider proseguono. Limite di frequenza: si aspetta quanto chiede il provider, al massimo un giorno, anche dopo un riavvio (`again_ms` in `status`).
  Accesso rifiutato (401, 403, 451) o certificato non valido: non si richiede più fino al prossimo avvio.
- Un riavvio non rilegge prima del tempo. Una lettura interrotta è segnata `INTERRUPTED`.
- `PAGES_REPEATED`: il provider ha ridato una pagina già letta. L'elenco non è completo: di ciò che non si è visto non si conclude nulla.
- **Dimensione massima.** Raggiunto `--max-mib` si dimenticano le voci più vecchie, prima dei `--keep-days`: prima quelle che non sono più in nessun elenco,
  poi quelle dello stesso provider che la lettura in corso non ha ancora incontrato. Se sono ancora in elenco la stessa lettura le riscrive, ma risultano
  nuove; se si interrompe, mancano fino alla prossima. **Mancare non vuol dire chiuso.** Quante voci in elenco all'ultima lettura completa sono
  state tolte così lo dice `forgotten`, nell'ultima lettura di `status` e in `readings`: se la lettura si è interrotta, il catalogo è incompleto. Può restare un
  mercato senza la sua partita (`event_name` vuoto). Conta lo spazio usato: il file non si accorcia, ma lo spazio liberato si riusa.
  `CATALOG_FULL` vuol dire che ciò che è in elenco non ci sta: resta solo la parte letta e serve un limite più alto. Contano
  anche le voci di un provider che non si legge più: restano fino a `--keep-days`, e intanto l'altro può non starci. Tenere un margine di almeno un terzo
  sopra l'elenco: lo spazio non si riempie mai del tutto. Accanto al file, mentre dei client leggono, può crescere un file `-wal`: anche questo si ferma
  al limite, e allora la lettura risponde `CATALOG_FULL`. Succede solo se i client interrogano senza alcuna pausa: basta che ne facciano una.
- `MEMORY_…`, `DISK_…`: la lettura si ferma e riprova dopo 15 minuti; ciò che c'è resta consultabile. `DISK_FULL`: il disco non ha più posto; `DISK_ERROR`: il
  disco ha rifiutato una lettura o una scrittura; `FILE_BUSY`: un altro programma tiene il file occupato; `FILE_NOT_OPENED`: non si riesce ad aprirlo o a crearlo
  (permessi, o troppi file sul disco). Il file **non va spostato**: si libera spazio e il programma riprende da solo. A disco pieno fino all'ultimo
  byte anche la consultazione risponde `DISK_FULL`, finché non si libera qualcosa. Se uno di questi codici resta, controllare disco e permessi: il servizio systemd
  intanto continua a riavviarsi.
- Una risposta di Kalshi troppo grande (oltre 16 MiB): al tentativo successivo si chiedono pagine più piccole, fino a un evento per volta. Vale finché
  il programma resta acceso: `once` ricomincia sempre da 100. Oltre 5.000 pagine la lettura si ferma con `PAGE_BUDGET` e non è completa.
- `LOCK_UNREADABLE`: a programma spento si può togliere `provider-catalog.lock.db`. `FILE_NOT_REGULAR`: al posto di un file del catalogo c'è un collegamento.
- Il file è derivato: se è illeggibile (`CATALOG_UNREADABLE`) si può spostare altrove e il programma lo ricrea, senza lo storico delle prime comparse.

## Client

`sm_catalog_status`, `sm_catalog_readings` (le ultime 200 letture di un provider) e `sm_catalog_search`, in sola lettura. Filtri di `search`: `kind` (`SPORT`, `LEAGUE`, `EVENT`, `MARKET`), `provider`, `sport`, `league`,
`event`, `text`, `state`, `from_ms`, `to_ms`, `new_since_ms`, `observed`; pagine fino a 200 voci con `next`.

- «Tutti i campionati di calcio»: `kind` LEAGUE, `sport` con il nome usato dal provider.
- «Le partite di domani»: `kind` EVENT con `from_ms` e `to_ms`; «le quote»: `kind` MARKET con le stesse ore.
- «Campionati nuovi»: `kind` LEAGUE con `new_since_ms`.

Applicare una strategia ai campionati scelti resta un'azione del [programma PAPER](Q4_PAPER_SERVICE.md#campionati-per-nome), decisa e avviata da chi lo usa.
Una voce nuova del catalogo non entra in nessun gruppo da sola.
