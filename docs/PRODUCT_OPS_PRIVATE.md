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
credenziali o autenticazione. La RAM totale e disponibile proviene da
un'unica lettura Linux-visibile di `/proc/meminfo`, delimitata a 64 KiB
(stesso parser conservativo dell'osservatore). Contatori mancanti, duplicati,
non coerenti, unità diverse da kB, file troppo grande o errore di lettura
rendono entrambi i valori non verificabili; non si ricade su fonti alternative.
Il contatore disco è marcato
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
Il profilo alternativo `TORONTO_UNIFIED_READ` richiede rebind esplicito del
file di lettura e pin del proxy del proprietario, senza trasferire il pin,
credenziali o grant. Il restore non modifica i profili legacy.

## Opzione esplicita per filesystem senza rename atomico

Il protocollo predefinito resta `atomic-v1`, con pubblicazione atomica
dell'intera directory mediante `RENAME_NOREPLACE`. Non esiste fallback
automatico. Su un filesystem che rifiuta questa operazione si può scegliere
esplicitamente `marked-directory-v2`, che ha una proprietà diversa:
pubblicazione **logica**, non visibilità atomica dell'intera directory.

```text
simmer-master-product-ops backup --config-dir CONFIG --destination PRIVATE_PARENT/BACKUP_NEW --publication-mode marked-directory-v2
simmer-master-product-ops restore --backup-dir BACKUP_NEW --expected-sha256 SHA256_ATTESO --destination PRIVATE_PARENT/RESTORE_NEW --backup-publication-mode marked-directory-v2 --destination-publication-mode marked-directory-v2
```

Entrambe le destinazioni devono essere nuove e sotto un parent del
proprietario privato 0700, esclusivamente controllato durante l'operazione.
V2 crea con `mkdir` esclusivo la destinazione 0700 e il payload 0600
`setup-backup.v2.json` (o `setup.draft.v2.json` per il restore) con
`O_EXCL` e `O_NOFOLLOW`. Dopo sincronizzazione e controllo di contenuto,
identità e layout, crea **per ultimo** una directory vuota privata
`COMPLETE-<sha256>`; poi sincronizza e verifica nuovamente file, marker,
directory e parent. Il digest è quello del payload v1 già validato, non
un'attestazione di provenienza. Il reader V2 esplicito richiede layout
esatto, marker vuoto e privato, digest atteso indipendentemente fornito,
identità stabile e schema originale chiuso. I nomi distinti impediscono
al reader V1 di accettare V2 anche se il marker manca.

Non riprendere, cancellare automaticamente, sovrascrivere o utilizzare
destinazioni incomplete o incerte. La creazione del marker non equivale
alla sincronizzazione finale: se una fase successiva fallisce, non viene
emessa una ricevuta di successo, anche quando il layout sia già visibile.
V2 non promette atomicità contro crash o perdita di alimentazione né
isolamento da processi ostili dello stesso UID. Il supporto effettivo del
filesystem va qualificato con fixture private. Gli artefatti non includono
segreti, database o token; la bozza rimane inattiva, priva di pin e percorso
credenziali. La scelta del protocollo in ingresso e in uscita di restore
è indipendente: il lettore predefinito resta V1 e l'output predefinito è
ancora una bozza V1. Nessuna nuova autorizzazione, operazione o esposizione.

## Residui PRODUCT-OPS

La prima tranche non qualifica i database, il ripristino PostgreSQL/issuer,
la migrazione dei dati operativi o il carico congiunto
Keycloak/PostgreSQL/HTTPS/MCP/collector/motore. Non implementa aggiornamenti
automatici, rotazione dei log, notifiche, arresto sicuro di workload o
monitoraggio continuativo. Gli altri ambienti e il collaudo H24 richiedono
ancora i moduli e i gate del DAG; non si deducono dai fixture locali o
dalla fotografia risorse. PRODUCT-OPS rimane residua. Il supporto Windows
per questo helper specifico non è verificato; U98 rimane distinto.

## Tranche successiva: osservazione locale delle risorse

Il comando in foreground `observe-resources` osserva i contatori Linux
visibili al processo e lo spazio disponibile del filesystem della directory
privata selezionata (0700, directory FD aperto senza symlink). Non legge
il contenuto della directory o credenziali, non avvia né arresta servizi,
non controlla o modifica altri progetti, non usa rete o provider.

Esempio per una **futura** prova esplicitamente autorizzata, con le soglie
del titolare (1,5 GiB RAM disponibile, 1 GiB disco; intervallo 60 s,
gap massimo 90 s):

```text
simmer-master-product-ops observe-resources --filesystem-dir PRIVATE_DIR --duration-seconds 86400 --interval-seconds 60 --max-gap-seconds 90 --min-ram-mib 1536 --min-disk-mib 1024
```

Le soglie, la durata e la cadenza sono parametri obbligatori; non sono
ricavate dalle credenziali né imposte al motore. L'output è JSON Lines
(singoli campioni, poi riepilogo). Si può redirigerlo in un file privato su
un filesystem monitorato adeguatamente; il comando non gestisce i file dei
log. Nessun percorso, hostname, subject, token o dato finanziario compare
nei campioni. Controllo dell'intervallo in nanosecondi con Linux
`CLOCK_BOOTTIME`, che include una sospensione; il timestamp UNIX è
informativo, non decide la durata. RAM e disco sono letti in sequenza:
la finestra `acquisition_window_ns` racchiude entrambi. Il limite
conservativo del gap (`gap_upper_bound_ns`) è fine acquisizione corrente
meno inizio acquisizione precedente (primo campione: inizio osservatore).
La durata garantita (`guaranteed_span_ns`) è inizio acquisizione corrente
meno fine prima acquisizione; il primo campione vale zero. Non si
presuppone che i due contatori vengano letti nello stesso istante.
Campioni mancanti/contatori non verificabili o incoerenti (MemAvailable
oltre MemTotal, o blocchi liberi impossibili), gap sopra soglia, clock
incoerente o risorse sotto soglia restituiscono `STOP_REQUIRED` (exit 2).
Il titolare o un supervisore separatamente autorizzato deve monitorare
il flusso con timeout indipendente entro la soglia del gap: una syscall
o una pipe bloccata può impedire all'osservatore di comunicare il ritardo
o di uscire. In assenza di campioni/riepilogo non attribuire successo;
il supervisore deve fermare soltanto il proprio carico di prova, non
i servizi esistenti. Il comando non invia segnali e non ha capacità di
arresto, né fornisce da solo quel supervisore.
`OBSERVATION_COMPLETE` (exit 0) significa soltanto durata e campioni
osservati entro i limiti impostati. Non certifica che un singolo servizio
sia attivo o che il carico richiesto sia stato effettivamente esercitato.

`MemAvailable` è ciò che il kernel Linux visibile espone, non una misura
di RSS/PSS dell'autenticazione, un limite cgroup o una garanzia di
memoria fisica riservata. Lo spazio è quello del filesystem del FD aperto,
non di tutti i mount o dell'eventuale database. CPU, cgroup, crescita
dei database/log, carico congiunto, continuità dei servizi e latenza
dovranno essere verificati separatamente. Una sessione completata non
equivale a H24 certificato; nessun PASS H24 è emesso. Questa tranche è
autonoma, non sostituisce le prove congiunte su Agent37 Basic e non
autorizza alcuna pubblicazione.


## Tranche: avviso offline di differenze tra manifest di aggiornamento

Il titolare può confrontare le **dichiarazioni** dei manifest U98 corrente
e candidato, senza scaricare, leggere o installare i wheel:

```text
simmer-master-product-ops compare-update-manifests --current-dir BUNDLE_CORRENTE --current-sha256 PIN_CORRENTE --candidate-dir BUNDLE_CANDIDATO --candidate-sha256 PIN_CANDIDATO
```

Entrambe sono directory assolute private (0700) e i due pin SHA-256
devono provenire da evidenze esterne fidate, indipendenti dai file da
confrontare. Il comando legge solo `manifest.json`, con limiti e schema
di dichiarazione coerenti con il verificatore U98 (1 MiB, schema 1,
massimo 512 nomi wheel univoci anche senza distinzione di maiuscole,
digest SHA-256 e un solo wheel dell'applicazione). Rifiuta symlink,
hardlink, file non regolari, pin errato, campi sconosciuti o duplicati.
La lettura controlla il digest dei byte effettivamente acquisiti.
Non legge i wheel, la ricevuta installata, configurazioni, log, token,
credenziali o dati DB. Non effettua chiamate di rete né scrive file.

Il report distingue manifest identici, byte diversi con dichiarazioni
identiche, o dichiarazioni diverse. Segnala se il nome o l'hash dichiarato
del wheel applicativo è cambiato; mostra solo conteggi aggregati di nomi
aggiunti, rimossi, invariati e hash dichiarati cambiati, anche per le
dipendenze. Non espone nomi, pin, percorsi o contenuti privati. Il codice
d'uscita 0 indica esclusivamente il confronto riuscito dei manifest
pinnati, non una release installabile né un aggiornamento autorizzato;
input malformati o non verificabili restituiscono 2.

**Nessun ordinamento di versioni o raccomandazione di upgrade/downgrade.**
Anche un confronto identico non prova l'integrità dei wheel, la provenienza
del sorgente o la corrispondenza a una release installata. Occorre la
verifica completa U98 su un bundle effettivamente disponibile, la revisione
delle evidenze, la compatibilità e l'autorizzazione del titolare prima di
un'installazione separata; restano distinti restore single-writer, check
della release, migrazione e rollback. Il comando non seleziona release,
non avvia processi o servizi e non abilita attività finanziarie; `LIVE OFF`.
Nessuna notifica automatica, sorveglianza di versioni pubbliche, verifica
di compatibilità reale o H24 è dimostrata: PRODUCT-OPS resta residua.

## Verifica offline del registro risorse

Dopo un'osservazione terminata, conservare il JSONL integrale (stdout) in
`resource-observation.jsonl`, file 0600 in una directory privata 0700,
senza altri contenuti nel file. Acquisire separatamente il digest SHA-256
dei byte effettivamente raccolti e la politica di prova autorizzata.
Il nuovo comando privato, senza connessioni o segnali, è:

```text
simmer-master-product-ops verify-resource-transcript --transcript-dir PRIVATE_DIR --expected-sha256 PIN --duration-seconds 86400 --interval-seconds 60 --max-gap-seconds 90 --min-ram-mib 1536 --min-disk-mib 1024
```

Verifica il pin, lo schema esatto, gli indici progressivi, limiti
temporali, finestre di acquisizione non sovrapposte, span conservativo,
soglie e minimi, riepilogo unico terminale e corrispondenza con la politica
esplicita. Il timestamp UNIX resta informativo. Rifiuta osservazioni
interrotte, lacunose, sotto soglia, mancanti del riepilogo, o con righe
successive al completamento. Limiti di lettura: 8 MiB, 10.000 campioni,
4096 byte per riga; una registrazione più grande richiede una procedura
separata, non va troncata. Nessun dato del registro è riprodotto salvo
contatori aggregati e durata. Nessuna riscrittura del file.

Il risultato `PIN_MATCHED_INTERNAL_CONSISTENCY` è verifica aritmetica
del registro pinnato, **non** attestazione di provenienza, host, workload,
attività delle singole componenti, supervisione in tempo reale o H24.
Chi produce dati e pin falsi può produrre un registro internamente coerente.
Un supervisore indipendente è ancora necessario per rilevare in tempo reale
una perdita del processo o dei campioni e fermare il solo carico autorizzato.
Non utilizzare questo controllo per promuovere il monitoraggio passivo a
collaudo H24. Nessuna installazione, autorizzazione, spesa o esecuzione LIVE.

## Supervisione indipendente del solo osservatore locale

Il comando seguente avvia il solo osservatore read-only già descritto,
come processo figlio esplicito, non i servizi del carico congiunto:

```text
simmer-master-product-ops supervise-resource-observer --filesystem-dir PRIVATE_DIR --destination PRIVATE_PARENT/CAPTURE_NEW --duration-seconds 86400 --interval-seconds 60 --max-gap-seconds 90 --min-ram-mib 1536 --min-disk-mib 1024
```

Usare la release fidata verificata U98. Il parent e la directory osservata
devono essere privati (0700) e la destinazione inesistente. Il processo
figlio ha argomenti fissi per l'osservatore, non un comando scelto
dall'utente, ambiente vuoto e stdout su pipe. Il supervisore legge la pipe
senza bloccarsi su una riga incompleta, controlla il tempo indipendente
`CLOCK_BOOTTIME`, massimo gap tra ricezioni intere e termine complessivo,
rifiuta stop, dati incoerenti, summary mancante, extra, uscita non zero o
ritardata. Ogni frame campione deve superare la convalida incrementale
integrale del registro prima di rinnovare il termine. Lo span dichiarato
non può superare il tempo indipendente trascorso nel padre dalla partenza
alla ricezione del frame; il riepilogo prematuro è rifiutato, non attende
artificialmente la durata mancante. Solo il proprio figlio diretto viene arrestato e atteso in caso
di errore; nessun PID esterno, gruppo processi o servizio è controllato.
Il risultato di successo richiede uscita zero ed esame integrale del
registro con i controlli del capitolo precedente.

I byte raccolti (al massimo 8 MiB) restano in memoria durante
l'osservazione; dopo la verifica vengono pubblicati con no-overwrite
atomico come `resource-observation.jsonl` (0600) nel contenitore privato
nuovo. Il risultato include il digest per una successiva verifica offline.
In caso di errore o interruzione non si pubblica un registro completo;
il comando non è un raccoglitore di log forense in streaming. Un crash del
supervisore, impossibilità di avvio o processo figlio bloccato nel kernel
richiedono verifica separata, non attestazione automatica di arresto.
Nessun servizio HTTPS, OAuth, motore o collector viene avviato o arrestato.
La misura riguarda esclusivamente l'osservatore e i contatori del kernel
visibile; non certifica l'identità dell'host, il carico richiesto, stop
sicuro dei servizi reali o H24. Nessuna pubblicazione remota o operazione
finanziaria.

## Tranche: supervisione delimitata di un MCP Toronto locale in sola lettura

Il comando opt-in `supervise-readonly-workload` si limita a un processo
figlio `TORONTO_UNIFIED_READ` e all'osservatore risorse di cui sopra.
Richiede una release U98 verificata, configurazione privata già predisposta
con pin del conto, directory risorse e nuova destinazione privata, politica
esplicita. Le directory config, release, osservazione e parent destinazione
devono essere sullo stesso filesystem al preflight; altrimenti questa
procedura rifiuta il collaudo. Il padre ricontrolla device/inode prima
dell’avvio del figlio e prima della pubblicazione del registro; ogni
cambiamento rilevato blocca la prova. Il titolare deve mantenere mount e
directory private stabili ed esclusivamente controllati per l’intera prova:
questi controlli puntuali non attestano una continuità in presenza di
mutazioni concorrenti dello stesso UID o amministratore, né misurano altri mount o dati. Il figlio confronta
anche una impronta della configurazione non segreta già verificata dal padre.

```text
simmer-master-product-ops supervise-readonly-workload --config-dir PRIVATE_CONFIG --release-dir VERIFIED_RELEASE --filesystem-dir PRIVATE_DIR --destination PRIVATE_PARENT/CAPTURE_NEW --duration-seconds 86400 --interval-seconds 60 --max-gap-seconds 90 --min-ram-mib 1536 --min-disk-mib 1024
```
Il figlio verifica di nuovo profilo, receipt e disponibilità del
bind prima di avviare l'app con la stessa configurazione loopback del setup.
Non accetta programmi, PID o argomenti arbitrari; non pubblica servizi.
Il vecchio codice di esclusione `SERVICE_CONTROL` resta nel piano per
compatibilità: `service_control_scope` esplicita che è escluso il
controllo esterno o persistente, non il solo figlio read-only della prova.

Il supervisore richiede almeno 1536 MiB RAM e 1024 MiB disco come soglie
minime della prova, avvia il proprio figlio solo dopo un primo campione
validato e lo sorveglia durante l'acquisizione. Una perdita di campioni,
ritardo, dato non verificabile, violazione delle soglie o uscita del
processo interrompono la prova. Interviene soltanto sui figli diretti
non ancora reaped, con termine ed escalation delimitata; una chiusura
incerta è un errore, non un successo. Il figlio imposta Linux
`PR_SET_PDEATHSIG` e verifica il PID del padre prima di proseguire.
Nessun riavvio automatico; nessun controllo di processi preesistenti.

Il transcript persistito contiene esclusivamente i campioni e il riepilogo
dell'osservatore risorse validati; non contiene la prova della vita del
figlio MCP. Il JSON restituito separatamente dal supervisore documenta
l'osservazione del figlio e la chiusura osservata. Nessuno dei due attesta
da solo la disponibilità del listener, la salute del servizio, la
provenienza host o il carico richiesto. `service_readiness=NOT_VERIFIED`,
`provider_authentic=NOT_RUN`, `h24=NOT_RUN` rimangono espliciti.
`service_started=null` non attesta il bind; un errore non attesta la
chiusura riuscita. Il supervisore non effettua richieste ma non conta eventuali letture
provenienti da client loopback: `provider_calls=null`, rete workload
non verificata, esposizione non verificata. L'osservazione del figlio può essere più breve del periodo osservato
perché inizia dopo il primo campione. Non sostituisce la prova congiunta
Authelia/HTTPS/MCP/collector e carico di prova, misure CPU e disco,
continuità degli accessi protetti, restart controllato e anti-flapping.
Nessuna esposizione, operazione finanziaria o spesa. LIVE OFF.


## Diagnostica CPU aggregata locale e indipendente

```text
simmer-master-product-ops observe-cpu --interval-seconds 2 --max-gap-seconds 5
```

Comando esplicito, Linux soltanto, nessun servizio, file di configurazione,
rete, credenziale o scrittura. Legge due volte il solo `/proc/stat` (max
1 MiB per lettura), attende l'intervallo richiesto e usa CLOCK_BOOTTIME
per delimitare l'intervallo intercorso. Richiede 1 <= intervallo < gap <= 90
secondi; un intervallo troppo breve, gap eccessivo, dati incoerenti,
contatori decrescenti (incluso iowait), cambio schema o nessun avanzamento
bloccano la misura con errore. Non effettua correzioni o fallback.
Il parser accetta ASCII stampabile, tab orizzontale e righe LF. I byte
di controllo inattesi o non ASCII (anche fuori dalla riga aggregata)
rendono la misura non verificabile: non si normalizzano delimitatori
nascosti e non si restituiscono contatori ricostruiti.

Lo schema separato `PRIVATE_CPU_INTERVAL_V1` non cambia i registri pregressi:
usa la sola riga aggregata cpu, somma gli otto contatori di base in
USER_HZ, escludendo guest e guest_nice dal totale perché già inclusi.
`nonidle_including_steal_bps` = (totale - idle - iowait) / totale;
`steal_bps` è parte del non-idle, non un addendo separato. Tutti i rapporti
sono in punti base interi arrotondati per difetto; iowait è riportato
separatamente e non è una misura affidabile del lavoro CPU. Fonte:
[Linux kernel, /proc/stat](https://docs.kernel.org/6.1/filesystems/proc.html#miscellaneous-kernel-statistics-in-proc-stat)
e [CPU load](https://docs.kernel.org/5.17/admin-guide/cpu-load.html).

Il risultato riguarda soltanto l'aggregato visibile nel kernel. CPU quota,
cpuset e attribuzione cgroup rimangono NOT_VERIFIABLE; non rappresenta
il consumo esclusivo di SIMMER-MASTER o l'effettiva capacità della VPS.
Nessuna deduzione di headroom, soglia CPU superata o H24: restituisce
resource_headroom=NOT_VERIFIED e h24=NOT_RUN. Non controlla il supervisore
né influenza le soglie RAM/disco, non avvia o arresta processi.

## Diagnostica portabile dei contatori locali cgroup v2

```text
simmer-master-product-ops observe-cgroup
```

Solo lettura esplicita, senza parametri di percorso o PID. Legge la
membership del processo corrente e i mount visibili (max 256 KiB a
file), accetta soltanto un mount cgroup2 univoco nella posizione standard
`/sys/fs/cgroup`, con root visibile "/" e membership compatibile.
Gerarchie v1/ibride, mount alternativi, percorsi ambigui e componenti
non supportati restano NOT_VERIFIABLE: nessun fallback, elevazione o mount.
La grammatica dei record mountinfo viene verificata su tutte le righe
(ID, parent ID, major:minor, percorsi assoluti ed escape kernel, opzioni,
campi opzionali, campi a destra); i tag futuri ben formati sono ignorati.
Si accettano record ASCII delimitati da LF, senza normalizzare caratteri
di controllo anomali. Fonte: [proc_pid_mountinfo(5)](https://man7.org/linux/man-pages/man5/proc_pid_mountinfo.5.html).
I descrittori delle directory sono aperti senza seguire link; i file
ammessi sono fissati a inode e mount con O_PATH prima della lettura
(max 16 KiB ciascuno). Controllati membership e identità root/gruppo
anche alla fine: un cambio rilevato scarta tutti i valori. Come per
l'osservatore, si assume un kernel/procfs e una gerarchia di mount
controllati dal titolare; non rileva ogni cambiamento transitorio fra
le verifiche né manipolazioni di un amministratore ostile.

Lo schema distinto `PRIVATE_CGROUP_LOCAL_V1` restituisce le
dichiarazioni locali cpu.max e memory.max (un "max" locale non significa
assenza di vincoli superiori), contatori selezionati cpu.stat,
cardinalità di cpuset.cpus.effective e memory.current, se leggibili.
Ogni valore mancante, malformato o non verificabile è esplicitamente
NOT_VERIFIABLE. Anche una gerarchia identificata può avere rilevazioni
parziali. L'exit code 2 segnala limite o indisponibilità; non è un
comando di arresto. Valori sequenziali, non snapshot atomico; nessun
percorso, ID di mount, PID o nome cgroup riportato.

Fonte: [Linux kernel, Control Group v2](https://docs.kernel.org/6.6/admin-guide/cgroup-v2.html).
Ambito esclusivamente gruppo locale visibile, non necessariamente il
solo workload SIMMER-MASTER. I vincoli dei parent, incluse gerarchie
nascoste, competizione e affinità dei singoli processi, non sono inferiti.
Anche un valore memory.current superiore a memory.max non è normalizzato
a zero o convertito in headroom. ancestor_limits/effective_capacity
NOT_VERIFIABLE, resource_headroom NOT_VERIFIED, h24 NOT_RUN.
Non altera il monitor delle soglie, non avvia o arresta componenti.

Probe autentico del 23/12/2026 su Agent37 Basic, in sola lettura:
nessun mount cgroup2 visibile, nessuna membership v2 osservata, i cinque
file attesi non risultavano disponibili nella posizione standard.
Per quell'ambiente i limiti cgroup non sono verificabili con questa
procedura; non si deduce capacità illimitata né indisponibilità del
servizio. Nessuna certificazione operativa del carico congiunto.

## Valutazione offline della finestra di recupero read-only (anti-flapping)

```text
simmer-master-product-ops assess-readonly-recovery --evidence-dir PRIVATE_DIR --expected-sha256 DIGEST
```

Legge esclusivamente `readonly-recovery-evidence.json` in directory
privata 0700, file 0600, max 1 MiB, digest esatto fornito dall'esterno.
Le evidenze in ingresso sono dichiarazioni, non prove di un processo
in esecuzione. Schema versione 1: i campi obbligatori sono
`schema`, `policy`, `samples`, `stop_confirmed_ns`, `now_ns`,
`same_clock_generation`, `attempts_used`. Chiavi ignote o duplicate
sono rifiutate. I tempi interi sono nanosecondi di un'unica generazione
di CLOCK_BOOTTIME dichiarata; non sono timestamp UTC. Il chiamante
dichiara istante di chiusura propria verificata e tentativi già usati
(o null se non noti), ma il digest non attesta la loro origine.

Politica esplicita, senza valori impliciti:

- `min_ram_mib` almeno 1536 e `min_disk_mib` almeno 1024;
  `recovery_ram_mib` e `recovery_disk_mib` strettamente maggiori delle
  rispettive minime (non alterano le soglie operative esistenti).
- `stable_seconds` e `cooldown_seconds` ciascuno 60–86400;
  `max_gap_seconds` 1–90, `minimum_samples` 3–4096,
  `max_attempts` 1–5. Sono limiti tecnici della valutazione, non
  parametri di una configurazione H24 già autorizzata/certificata.
- Ogni campione (max 4096) ha `start_ns`, `end_ns`,
  `ram_available_bytes`, `disk_free_bytes`. Null significa
  indisponibile; valori, tipi, duplicati/ordine temporale invalidi,
  campioni precedenti allo stop o futuri bloccano la valutazione.

La finestra utile è il solo suffisso consecutivo di misure sopra le
soglie di recupero. Un buco, campione troppo lungo, basso o non
disponibile azzera la finestra; il gap massimo è limitato dall'inizio
del precedente alla fine del corrente, la durata garantita dalla fine
del primo all'inizio dell'ultimo. La freschezza è misurata dall'inizio
dell'ultimo campione, non da quando è stato prodotto il rapporto.
Separatamente si verifica il cooldown dallo stop e il limite tentativi:
il solo trascorrere del tempo non vale come evidenza di recupero.
Dati di stop/clock/storia mancanti lasciano il blocco, senza inventare
uno stato dopo un crash.

Esito `RECOVERY_WINDOW_SATISFIED` (exit 0) descrive solo i dati forniti;
altrimenti exit 2 con motivo. Restano sempre
`automatic_restart=false`, `launch_authorized=false`,
`source_provenance=NOT_ATTESTED`, `readiness=NOT_VERIFIED`, `h24=NOT_RUN`.
Il comando non è un controller, non avvia o arresta il MCP, non apre
porte, non accede ad account o provider, non legge credenziali e non
consuma un tentativo. La supervisione indipendente con stato persistente,
identità del carico, riconciliazione post-crash, prova 24h con carico
congiunto, soglie operative e successiva integrazione nel solo stack
read-only restano requisiti distinti da verificare. Nessuna autorizzazione
di ripristino o certificazione può essere dedotta da un file auto-prodotto.

## Ricevuta di arresto protettivo dei soli figli read-only

L'opzione esplicita `--capture-verified-resource-stop` del comando
`supervise-readonly-workload` mantiene identiche le protezioni, gli
argomenti fissi e la cattura di successo già descritti. Senza l'opzione
il contratto precedente resta invariato. Un frame terminale segnalante
`RESOURCE_BELOW_THRESHOLD` deve essere validato integralmente: schema
esatto, indice, cadenza, contatori numerici, soglia effettivamente
violata, gap, finestre e limite indipendente di tempo nel padre.
Un semplice motivo generico, dato non verificabile o uscita del
processo non vale come evidenza di soglia bassa.

Soltanto se il figlio MCP read-only era stato lanciato e osservato
ancora in vita, il padre ha verificato la cessazione e il reaping di
**entrambi** i suoi figli diretti tramite cleanup delimitato, ha
confermato il tempo monotono dello stop e ricontrollato
identità filesystem, configurazione non segreta e receipt, può
restituire `PRIVATE_READONLY_WORKLOAD_PROTECTIVE_STOP` con
`protective_stop=VERIFIED_OWN_CHILDREN_STOPPED` (exit 2).
Il risultato include il digest del frame terminale osservato e il tempo
di stop CLOCK_BOOTTIME del controller; non è una firma o un'attestazione
host né prova che il segnale sia stato la causa esclusiva dell'uscita.
Un primo campione basso prima dell'avvio, un frame non valido,
un cleanup incerto, un processo già terminato o un cambio di identità
lasciano il risultato bloccato senza ricevuta verificata.

Non viene pubblicato il transcript incompleto nella destinazione di
successo. La ricevuta distingue l'avvio osservato dal bind/health
non verificati; non prova che nessun altro servizio esista, non
rappresenta certificazione H24 e non autorizza alcun riavvio
(`automatic_restart=false`, `launch_authorized=false`).
È un prerequisito per un futuro recupero nello stesso controller
con osservazioni fresche indipendenti e storia dei tentativi verificata,
non un'istruzione per riavviare da JSON o da errore generico.

## Diagnostica locale della dimensione dei log (soli metadati)

```text
simmer-master-product-ops inspect-log-footprint --log-dir PRIVATE_LOG_DIR --max-bytes LIMITE_BYTE
```

Esplicita, Linux, per una directory dedicata ai log e controllata
esclusivamente dal proprietario, 0700. Nessuna ricerca automatica dei log;
non scegliere directory di configurazione o credenziali. Accetta solo
file regolari direttamente contenuti nella directory, 0600, dello stesso
UID e filesystem, con un solo link; rifiuta sottodirectory, link,
tipi speciali, permessi incompatibili, più di 4096 voci o contatori
non rappresentabili. Il confronto del dispositivo non attesta l’identità
del mount: un bind mount sullo stesso dispositivo può non essere distinto.
Il limite delle voci non è un timeout delle syscall. Nessun file viene
aperto per leggerne il contenuto.
Due passaggi confrontano identità e metadati delle directory e delle
voci; una differenza rilevata blocca la misura. Il report contiene solo
conteggio e somme dei byte logici e dei byte allocati Linux (st_blocks
× 512); non riporta percorsi, nomi, identificativi o contenuti.

`WITHIN_LIMIT` (exit 0) richiede che entrambe le somme siano <= limite
esplicito (1–2^63−1); `LIMIT_EXCEEDED` e rilevazioni non verificabili
restituiscono exit 2. Il confronto non è uno snapshot atomico: mutazioni
transitorie tra passaggi possono sfuggire, filesystem condivisi,
sparse file e compressione possono influenzare le due somme. Non è
una misura della capacità residua del disco, non attesta che i file
siano log né autorizza una rotazione. Nessuna cancellazione, scrittura,
riavvio, controllo servizi, rete, credenziale, o certificazione H24.

## Osservazione opzionale del listener locale del figlio proprio

Al comando esistente `supervise-readonly-workload` si può aggiungere
`--observe-local-listener`. Solo al termine di una raccolta regolare,
prima del cleanup del figlio diretto, due osservazioni Linux di procfs
cercano lo stesso inode di socket posseduto dal figlio, nello stato TCP
LISTEN, per 127.0.0.1 e la porta della configurazione già validata.
Si controllano PID non reaped, starttime, parent PID, namespace di rete
e descrittori del figlio; si analizza la tabella TCP del suo namespace
solo per selezionare l'inode posseduto. Max 4096 descrittori per passaggio,
8192 righe e 1 MiB per lettura della tabella, 8192 byte per stat;
i limiti non sono timeout delle syscall; una lettura procfs bloccata
può ritardare il cleanup conclusivo. Si presuppongono kernel e procfs
affidabili nel namespace visibile. Nessun PID, porta, inode,
percorso o altro dato del namespace viene restituito.

Un controllo incerto (permessi, procfs non disponibile, socket non
osservabile, cambiamenti rilevati, figlio terminato) blocca la ricevuta
di successo e lascia in vigore il cleanup dei soli figli propri.
Una ricevuta di stop protettivo non include questa osservazione e le
protezioni dello stop non dipendono da essa. Il comportamento predefinito
rimane invariato.

La tabella TCP deve contenere record ASCII, tab orizzontale e LF,
con inode decimali canonici non firmati. Delimitatori nascosti,
segni, zeri iniziali o separatori numerici ambigui rendono
l'osservazione non verificabile anche se il valore numerico coincide.

Il campo `local_listener_observation=OWN_CHILD_LOOPBACK_LISTENER_OBSERVED`
è solo una misura puntuale, non atomica, basata sui metadati del kernel
visibile e sul figlio proprio. Non prova esclusività del socket, altri
listener assenti, raggiungibilità, salute HTTP/MCP, continuità durante la
finestra, host autentico, esposizione pubblica, o abilità di recupero.
`service_readiness` resta NOT_VERIFIED, `h24` resta NOT_RUN.
Non apre connessioni, non effettua richieste o letture dei provider,
non autorizza riavvii o servizi, non legge credenziali aggiuntive.
