# PRODUCT-OPS · C18: registro privato degli incidenti di salute del servizio

Tranche locale, senza connessione a servizi o invio di notifiche.
Le funzioni Python di `simmer_master.ops.health_inbox` operano esclusivamente
su una directory POSIX dedicata esistente, assoluta, di proprietà dell'utente
e con permessi 0700, senza symlink nei componenti del percorso.
Su Windows il registro rifiuta l’accesso prima di aprire la directory
(`HEALTH_INBOX_UNSUPPORTED_PLATFORM`): non significa storico vuoto.
Non esiste ancora un backend Windows equivalente per ACL, lock e durabilità.

- `initialize(directory)` crea esplicitamente lo stato vuoto; non ripara
  corruzioni e non sovrascrive stati esistenti.
- `record(directory, kind)` ammette solo quattro codici fissi di salute:
  `RESOURCE_BELOW_THRESHOLD`, `OBSERVATION_GAP`, `DIAGNOSTIC_UNAVAILABLE`,
  `SERVICE_UNAVAILABLE`. Non accetta descrizioni o dati liberi.
- `report(directory)` restituisce tutti i record conservati.
- `summary(directory)` aggrega una singola snapshot validata in conteggi per tipo,
  stato e capacità senza modificare lo storico. Aperto/risolto e
  confermato/non confermato sono due partizioni separate; `open_unacknowledged`
  indica l’intersezione. I tipi assenti hanno conteggio zero. La capacità
  indica gli slot residui, non spazio disco. Schema1 non contiene timestamp;
  non è un report automatico al rientro, recapito o prova di monitoraggio.
- `query(directory, *, incident_id=None, kind=None, resolved=None, acknowledged=None)`
  filtra una singola snapshot validata; i filtri esatti si combinano in AND,
  restituiscono gli episodi nell'ordine originario e il numero corrispondente.
  Non cambia il report completo, non cerca testo libero o date (assenti nello
  schema1), non modifica lo storico. Un ID valido ma assente dà zero risultati.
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
simmer-master-product-ops health-inbox-summary --health-inbox-dir PRIVATE_INBOX
simmer-master-product-ops health-inbox-query --health-inbox-dir PRIVATE_INBOX --kind SERVICE_UNAVAILABLE --state open --ack unacknowledged
simmer-master-product-ops health-inbox-query --health-inbox-dir PRIVATE_INBOX --incident-id 1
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

## Backup e ripristino locale dello schema1

Il backup dello storico neutrale è distinto dal backup della configurazione
del programma e non contiene account, credenziali o dati finanziari. Su
Linux, utilizzare una directory sorgente privata e una nuova destinazione
assoluta disgiunta, sotto un genitore esistente privato 0700, con controllo
esclusivo durante la pubblicazione. Conservare separatamente il digest
SHA256 restituito dal backup riuscito.

```text
simmer-master-product-ops health-inbox-backup --health-inbox-dir /PRIVATE/inbox --destination /PRIVATE/backup
simmer-master-product-ops health-inbox-verify-backup --backup-dir /PRIVATE/backup --expected-sha256 DIGEST_ATTESO
simmer-master-product-ops health-inbox-restore --backup-dir /PRIVATE/backup --expected-sha256 DIGEST_ATTESO --destination /PRIVATE/restored
```

Il backup conserva i byte esatti dello schema1 sotto il nome distinto
`health-inbox-backup.json`, senza modificare il contenuto sorgente. Il
ripristino richiede un digest atteso, convalida i record, pubblica il file
`health-inbox.json` in una directory nuova e non sovrascrive alcuna
destinazione. Non sostituisce il registro attivo e non avvia servizi.
Un errore dopo la pubblicazione può lasciare evidenza privata: non eliminare
automaticamente o sovrascrivere la destinazione incerta. Riconciliare la
copia con il digest indipendente prima di usarla. La pubblicazione atomica
richiede il supporto Linux RENAME_NOREPLACE; documentazione e test non
certificano filesystem remoti, processo ostile con stesso UID, Windows o MCP.
Il registro ripristinato va consultato come snapshot completo: gli ID
possono ripetersi rispetto a una storia precedente. Non introduce date
retroattive, migrazioni schema2, cursori incrementali o canali di notifica
esterni.


La verifica separata `health-inbox-verify-backup` non crea destinazioni e non
ripristina lo storico. Richiede il digest atteso completo e già fidato,
directory privata con il solo file di backup, schema e digest esatti; restituisce
schema, conteggio record e digest verificato. È un controllo di integrità della
snapshot letta, non conferma di durabilità tramite fsync, origine autentica o
prova di ripristino. Non avvia servizi.
