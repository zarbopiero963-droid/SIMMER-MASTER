# R103-RECOVERY — checkpoint e ripristino del collector

Unità 11, #103 e #113 M09. Il collector di unità 10 rimane usabile
in memoria; il compositore MCP locale accetta un collector persistente
attraverso la stessa interfaccia di lettura. Non si aggiungono endpoint,
connessioni provider, scritture finanziarie, installazioni o fallback.

- Il proprietario inizializza una volta una directory privata e stabile
  tramite `open_collector(..., initialize=True)`; nelle riaperture
  `initialize` resta falso. Non spostare o sostituire i file mentre
  il servizio è attivo. Solo filesystem locale Linux che rispetta flock,
  SQLite e fsync; niente NFS/replica/HA. Il lock resta su disco e viene
  rilasciato dal kernel anche dopo terminazione forzata; non cancellarlo.
- SQLite con commit sincrono conserva solo l'identità esatta del flusso,
  epoca, sequenza massima osservata e orario locale massimo. Nessuna
  quota o chiave del book è recuperata dal disco. Prima di pubblicare un
  risultato si completa il commit. Commit fallito blocca l'istanza.
  File/lock assente nella riapertura, DB corrotto o writer concorrente:
  stop; nessuna inizializzazione o cambio provider automatico.
- Dopo riavvio o risottoscrizione non si pubblica un book finché
  l'adattatore fidato non consegna uno snapshot autorevole nuovo,
  con sequenza superiore al checkpoint precedente e data di fonte
  non anteriore alla soglia locale registrata. È una scelta conservativa
  per il recupero; il normale flusso non richiede che la data di fonte
  coincida con l'orologio locale. Scadenza per campo e gap di unità 10
  rimangono in vigore. Un delta non ricostruisce la vista oggi.
- Una disconnessione invalida il token di consegna precedente;
  `subscribe` riattacca il nuovo token in memoria. L'epoca del cursore
  persistente non cambia automaticamente. Solo l'adattatore fidato,
  dopo evidenza di un reset dell'epoca upstream, può chiedere
  `rotate` con il token vigente e orario coerente. La nuova epoca
  richiede uno snapshot con timestamp non precedente al reset; il
  contatore può allora ripartire, senza contaminazione da callback vecchie.
- Il checkpoint è metadato di continuità, non un archivio di replay
  storico o una prova di completezza: i frame respinti non si recuperano
  inventandoli. È limitato a 4096 scope persistiti di default, senza
  eliminazioni implicite. Non ripristinare copie obsolete come stato
  operativo, né interpretare SQLite integro come conferma del provider.

Prove offline/fixture: checkpoint, processo concorrente, SIGKILL e
ripristino, duplicate concorrenti, gap, clock, corruzione, errore di commit
e isolamento. Reconnect di rete, disponibilità e confronto con fonte
autentica, recapito alert e soak H24 appartengono ai gate di provider.

Il writer appartiene al PID che apre il collector. Dopo `fork` il
figlio chiude solo i propri duplicati del lease senza sbloccare quello
del padre, non usa la connessione o il lock Python ereditato e deve
aprire una nuova istanza dopo il rilascio del writer precedente.
SQLite registra anche `continuity`: `no_gap_observed` è solo
un'osservazione locale, `unknown` indica che la continuità non è provata,
`gap_observed` rimane visibile anche dopo riavvio, ripristino del book e
reset di epoca. Un dato può quindi essere `fresh` con storia incompleta:
il collector non certifica un replay. Il campo MCP è diagnostico e non
contiene dati di mercato scaduti. Recapito e deduplica degli alert fuori
dal processo, e i relativi gate operativi, non sono provati.
