# PRODUCT-OPS · diagnostica privata e backup della configurazione Toronto

Prima tranche DAG71, offline su Linux. Non avvia servizi, non apre porte,
non contatta issuer o provider, non legge credenziali, non cambia LIVE.
Non trasferisce database, ordini, posizioni, strategie, token o grant. Non
sostituisce la configurazione reale di OAuth, la qualifica HRM-05, il
collaudo H24 o il percorso [U98](../ops/portable/README.md) per snapshot
replay, fencing, migrazione e rollback. €0, LIVE OFF.

## Diagnostica privata

Usare il Python della release verificata da U98. Il nuovo entrypoint è
`simmer-master-product-ops` (equivalente a
`python -m simmer_master.ops.product_ops`):

```text
simmer-master-product-ops plan
simmer-master-product-ops diagnose --config-dir CONFIG --release-dir RELEASE
simmer-master-product-ops diagnose --config-dir CONFIG --release-dir RELEASE --min-ram-mib 1536 --min-disk-mib 2048
```

Sostituire CONFIG/RELEASE con directory assolute private. Le soglie sono
facoltative e devono essere scelte dal titolare per il collaudo; 1536 e 2048
sono solo esempi, non una certificazione né una soglia di produzione.
Il check legge `setup.json` con le stesse verifiche del bootstrap #163,
la ricevuta privata della release (quando indicata) e i contatori locali.
Non legge `introspection-secret` o `read.env` (nemmeno per validarne
l'esistenza), non costruisce un resource server, non verifica bind, rete,
credenziali o autenticazione. Il contatore disco è marcato
`RELEASE_FILESYSTEM` quando la ricevuta corrisponde, altrimenti
`CWD_FILESYSTEM`. Il report non contiene percorsi, URL, account o subject.
Una soglia superata non implica readiness, né H24; se una soglia esplicita
non è raggiunta o non verificabile, il codice d'uscita è 2. Senza soglie,
le valutazioni restano `NOT_CONFIGURED`. Nessun processo viene arrestato.

## Backup (per ciascun profilo Toronto separatamente)

Creare prima un parent privato, posseduto dall'utente locale (0700).
Il percorso di destinazione deve indicare una directory **nuova e
inesistente** sotto quel parent, non una directory già creata e riusabile.

```text
simmer-master-product-ops backup --config-dir CONFIG --destination PRIVATE_PARENT/BACKUP_NEW
```

Fermare prima eventuali modifiche concorrenti al file di configurazione. Il tool legge soltanto lo schema del file `setup.json` esistente. Crea
`setup-backup.json` (0600) in un nuovo contenitore privato 0700, senza
archivi arbitrari, senza overwrite, senza seguire symlink o file non
regolari. Prepara una directory sorella privata con nome casuale, tenendo
aperto il descrittore del payload; controlla inode, permessi, link count,
contenuto e layout prima e dopo `renameat2(RENAME_NOREPLACE)` atomico.
Non crea/riprende la destinazione per scrivere e non collega un nome
file temporaneo al nome finale. Se il kernel/filesystem non supporta
la pubblicazione atomica, rifiuta senza fallback. Usare un parent sotto
controllo esclusivo del proprietario, senza processi concorrenti dello
stesso UID: un altro processo con quell'identità può comunque modificare
o scambiare i file posseduti, anche dopo l'ultima verifica. Se una gara,
interruzione o errore rende incerta la pubblicazione, il tool non restituisce
un successo o un digest; una directory privata di staging o una destinazione
incerta potrebbe restare per ispezione, non riutilizzarla né attivarla.
Non si tenta di cancellare automaticamente una directory forse sostituita. Il file contiene
campi strutturati di configurazione non segreti (profilo, porta, discovery,
resource, issuer, URL introspection, client ID e subject). Questi campi
sono metadati **privati** e non devono essere pubblicati, sincronizzati
in spazi condivisi o impiegati per passare credenziali. Il tool non cerca
segreti inseriti impropriamente nei campi di identità: è il formato
`setup.json` a separare il segreto dai campi non segreti. Non conserva il
percorso `read.env` né il pin della release precedente, ma un flag indica
se il file read-only deve essere ricollegato. Nessun file segreto viene
aperto/coperto; non trasferire credenziali o token attraverso il tool.
Il report JSON mostra il digest SHA-256 del backup, profilo e limiti, non
il contenuto. Conservare il digest separatamente, in modo affidabile;
un hash generato da un backup non fidato non attesta la sua provenienza.

## Ripristino: una bozza inattiva, mai una configurazione operativa

```text
simmer-master-product-ops restore --backup-dir BACKUP_NEW --expected-sha256 SHA256_ATTESO --destination PRIVATE_PARENT/RESTORE_NEW
```

Il restore legge un unico file privato, controlla il digest atteso,
formato canonico, schema chiuso, pin/path nulli e identità HTTPS. Rifiuta
chiavi sconosciute/duplicate, file extra, symlink, hardlink, FIFO,
contenuti troppo grandi o digest errato. Non sovrascrive alcunché.
Produce **soltanto** `setup.draft.json` (0600) in una nuova directory
0700, non `setup.json`: neppure un avvio esplicito del bootstrap può
riutilizzarla direttamente. La bozza non ha percorso read-only o pin
release e non contiene grant, segreti né autorizzazioni operative.

Il proprietario deve rivedere le identità e le porte rispetto all'host
nuovo (nessun dominio VPS necessario), predisporre una nuova configurazione
`setup.json` e credenziali locali secondo [#163](PRODUCT_SETUP_TORONTO_READONLY.md),
ripetere il pin del manifest e del proxy del conto, autorizzare OAuth e
effettuare le verifiche di sicurezza applicabili. La scelta di trasformare
la bozza in configurazione effettiva non è automatizzata; le credenziali
restano dove collocate dal proprietario, senza trasferimento via questo
helper. L'originale e il backup non vengono modificati. Nessun
trasferimento automatico di autorizzazioni, token, grant, istanze o
writer, nessuna riattivazione. I profili catalogo/account mantengono le
identità isolate e `--check-pair` di #163 verifica la coppia dopo il rebind.

## Residui PRODUCT-OPS

Questa tranche non qualifica i database, il ripristino PostgreSQL/issuer,
la migrazione dei dati operativi o il carico congiunto
Keycloak/PostgreSQL/HTTPS/MCP/collector/motore. Non implementa aggiornamenti
automatici, rotazione dei log, notifiche, arresto sicuro di workload o
monitoraggio continuativo. Gli altri ambienti e il collaudo H24 richiedono
ancora i moduli e i gate del DAG; non si deducono dai fixture locali o
dalla fotografia risorse. PRODUCT-OPS rimane residua. Il supporto Windows
per questo helper specifico non è verificato; U98 rimane distinto.
