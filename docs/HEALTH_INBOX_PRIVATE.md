# PRODUCT-OPS · C18: registro privato degli incidenti di salute del servizio

Tranche locale, senza connessione a servizi o invio di notifiche.
Le funzioni Python di `simmer_master.ops.health_inbox` operano esclusivamente
su una directory POSIX dedicata esistente, assoluta, di proprietà dell'utente
e con permessi 0700, senza symlink nei componenti del percorso.

- `initialize(directory)` crea esplicitamente lo stato vuoto; non ripara
  corruzioni e non sovrascrive stati esistenti.
- `record(directory, kind)` ammette solo quattro codici fissi di salute:
  `RESOURCE_BELOW_THRESHOLD`, `OBSERVATION_GAP`, `DIAGNOSTIC_UNAVAILABLE`,
  `SERVICE_UNAVAILABLE`. Non accetta descrizioni o dati liberi.
- `report(directory)` restituisce tutti i record conservati.
- `acknowledge(directory, incident_id)` e `resolve(directory, incident_id)`
  marcano esplicitamente l'episodio e sono idempotenti. Nessuna azione sul
  servizio. Gli episodi nuovi dello stesso tipo dopo la risoluzione hanno
  un ID distinto; la deduplicazione riguarda solo l'episodio aperto.
- Stato JSON 0600, schema chiuso, massimo 512 episodi senza cancellazione
  automatica; raggiunta la capacità si rifiutano nuovi episodi ma resta
  possibile consultare e marcare quelli esistenti. Il limite è una protezione
  tecnica locale, non un criterio di recapito.
- Lock cooperativo sulla directory; sostituzione atomica con fsync del file e
  directory. Una interruzione prima della sostituzione lascia lo stato
  precedente; lo staging privato riservato è scartato alla successiva
  scrittura. Dopo la sostituzione l'esito di un chiamante interrotto può
  essere incerto; la ripetizione del record attivo o del mark esatto è
  idempotente. Non si presume resistenza a modifiche ostili da parte dello
  stesso UID né equivalenza su filesystem remoti/non POSIX.

Il report non certifica l'origine o la veridicità di un incidente: il
chiamante fornisce un codice locale. Non contiene timestamp, nomi di host,
identità, dati di account o segreti. La sequenza ID ordina gli episodi.
Non è una coda di recapito e non asserisce consegna, rilevamento automatico,
report dopo un incontro con un utente, autenticazione, H24 o Windows.
Integrazione con i produttori di diagnostica, recapito esterno e
certificazione congiunta restano esplicitamente NOT_RUN / da completare.
