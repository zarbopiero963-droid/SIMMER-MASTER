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
  idempotente. La ripetizione di initialize, record attivo o mark già impostato
  verifica nuovamente file e directory e completa entrambi gli fsync sotto
  lock, anche se una sostituzione precedente era visibile ma il suo esito
  incerto. Il report è sola lettura, non conferma durabilità. Non si presume
  resistenza a modifiche ostili da parte dello stesso UID né equivalenza su
  filesystem remoti/non POSIX.

Il report non certifica l'origine o la veridicità di un incidente: il
chiamante fornisce un codice locale. Non contiene timestamp, nomi di host,
identità, dati di account o segreti. La sequenza ID ordina gli episodi.
Non è una coda di recapito e non asserisce consegna, rilevamento automatico,
report automatico al rientro dell'operatore, autenticazione, H24 o Windows.
L'integrazione con il produttore locale di diagnostica risorse è prevista
nella sezione seguente; altri produttori, recapito esterno e certificazione
congiunta restano esplicitamente NOT_RUN / da completare.

## Consultazione locale tramite PRODUCT-OPS

Usare una directory dedicata esistente con i permessi sopra indicati.
L'inizializzazione esplicita non modifica servizi o configurazioni.

```text
simmer-master-product-ops health-inbox-init --health-inbox-dir PRIVATE_INBOX
simmer-master-product-ops health-inbox-report --health-inbox-dir PRIVATE_INBOX
simmer-master-product-ops health-inbox-ack --health-inbox-dir PRIVATE_INBOX --incident-id 1
simmer-master-product-ops health-inbox-resolve --health-inbox-dir PRIVATE_INBOX --incident-id 1
```

L'opzione facoltativa `--health-inbox-dir PRIVATE_INBOX` del solo comando
`observe-resources` collega l'osservazione locale delle risorse al registro.
Usare il percorso assoluto e una directory già inizializzata. Senza l'opzione
l'osservatore conserva esattamente il precedente comportamento senza
scritture. Nessun altro comando di supervisione è collegato al registro.

I motivi terminali dell'osservatore sono tradotti esclusivamente così:

| Motivo dell'osservazione | Tipo incidente locale |
| --- | --- |
| RESOURCE_BELOW_THRESHOLD | RESOURCE_BELOW_THRESHOLD |
| OBSERVATION_GAP | OBSERVATION_GAP |
| COUNTER_UNAVAILABLE | DIAGNOSTIC_UNAVAILABLE |
| CLOCK_INVALID | DIAGNOSTIC_UNAVAILABLE |

Il codice è registrato prima di emettere il relativo campione terminale.
Il report di quel campione e il riepilogo indicano
`DURABLE_RECORD_CONFIRMED` con l'episodio locale; un'osservazione senza
incidente indica `NO_INCIDENT_REQUIRED` nel riepilogo, senza risolvere
incidenti precedenti. Il risultato originale di osservazione e il suo exit
code restano invariati. In caso di errore del registro il comando termina
bloccato (exit 2) senza una dichiarazione di registrazione riuscita:
una scrittura fallita può avere esito locale incerto, verificare con report.
Non si registra un incidente per il solo fatto che un argomento è invalido.

Questa integrazione non osserva la disponibilità effettiva di un servizio,
non avvia né arresta servizi, non legge configurazioni o credenziali,
non consegna notifiche esterne e non certifica H24. Non automatizza il
recupero o la risoluzione. Il report è consultabile localmente dall'operatore.
