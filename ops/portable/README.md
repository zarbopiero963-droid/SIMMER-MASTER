# R26 · Installazione portabile in modalità offline

**Perimetro:** replay sintetico, non gateway remoto né installazione di
produzione. Nessuna credenziale, rete del container disabilitata, nessuna
porta esposta, LIVE OFF. Il rilascio, l'hosting e la certificazione reale
restano separati. Linux e Windows usano la stessa CLI Python (la suite
offline completa gira con 3.12 e 3.11; il pacchetto Linux da CI descritto sotto usa 3.11).
Non modificare la baseline V3.1.

## Preparare la wheelhouse di collaudo

Usare un checkout pulito di un commit approvato. Creare una wheelhouse
separata per il sistema operativo e la versione Python. Questa fase scarica
dipendenze pubbliche; l'installazione successiva non le scarica. Salvare SHA
del checkout, inventario dei wheel e hash del manifest. Questa è
riproducibilità **dell'installazione da input fissati**, non identità binaria
di nuove risoluzioni delle dipendenze o attestazione della filiera.

```text
python -m pip wheel . --wheel-dir BUNDLE/wheels
python ops/portable/seal.py BUNDLE
python ops/portable/install.py BUNDLE SHA256_MANIFEST_ATTESO
python ops/portable/install.py BUNDLE SHA256_MANIFEST_ATTESO NUOVA_DIRECTORY_RELEASE
```

Ottenere lo SHA atteso da evidenze CI indipendenti dal pacchetto consegnato.
Non usare un hash calcolato a posteriori dallo stesso pacchetto non fidato
come prova di provenienza. Il verificatore rifiuta file extra, mancanti,
alterati e link; Python installa tutti i wheel in un venv senza indici né
risoluzione delle dipendenze. Non attiva un servizio e non cambia la
release precedente. Su POSIX il parent immediato deve appartenere all'utente
che installa e non concedere permessi a gruppo/altri; non sono ammessi link o
antenati modificabili da utenti non fidati (è ammesso un parent privato sotto
una directory sticky fidata come `/tmp`). Questi controlli assumono root e
l'UID corrente fidati. Su Windows sono rifiutati i reparse point, ma occorre
impostare e verificare separatamente ACL private per l'utente di esecuzione.
Una directory nata da
installazione fallita non è pronta e non viene riutilizzata.

## Inventario opzionale di integrità della release (Linux, nessuna rimozione)

Per una **nuova release** su Linux, il proprietario può optare per un inventario
locale degli artefatti d'installazione, senza modificare il formato della ricevuta
tradizionale:

```text
python ops/portable/install.py BUNDLE SHA256_MANIFEST_ATTESO NUOVA_DIRECTORY_RELEASE --record-inventory
python ops/portable/install.py --verify-inventory DIRECTORY_RELEASE SHA256_INVENTARIO_ATTESO
```

Conservare il digest stampato dall'installazione riuscita **separatamente** dalla
release, in un registro privato attendibile. Non ricavare il pin a posteriori dal
file locale da verificare. L'inventario è creato solo al termine della nuova
installazione, prima della ricevuta, e rimane privato. Verifica proprietario,
identità, mount, struttura, metadati e hash dei soli artefatti registrati;
link ispezionati senza seguire la destinazione. File sconosciuti o alterati,
metadati non coerenti, pin mancanti/errati, hardlink e mount ambigui bloccano la
verifica. I limiti di dimensione, profondità e numero di voci sono protezioni
obbligatorie. I controlli presuppongono root e UID corrente fidati e un albero
non modificato da un concorrente con gli stessi privilegi. L'inventario è
legato alla release locale, non un'identità portabile su altri host; la
verifica può legittimamente fallire dopo modifiche o aggiornamenti.

Il solo esito `INTEGRITY_MATCH_ONLY` **non** prova che la release sia inattiva,
non autorizza rimozione e non costituisce disinstallazione. Non rimuove file,
non seleziona release, non ferma servizi e non legge dati esterni. Stato,
configurazioni e backup devono rimanere fuori dalla release. Windows continua
ad usare l'installazione preesistente: l'inventario opzionale richiede i
controlli descriptor/mount Linux, ACL e reparse nativi restano non qualificati.
La rimozione sicura, l'inattività effettiva e reinstallazione con conservazione
dati sono gate C13 distinti, da verificare prima di dichiarare C13 soddisfatto.

## Pacchetto da CI per i controlli locali

Il workflow `private-setup-bundle.yml` parte **solo a mano** e solo da `main`.
Costruisce la wheelhouse Linux x86-64 per **Python 3.11**, prova l'installazione
senza rete e un controllo offline, poi carica il pacchetto per 7 giorni. Non
usa segreti, non pubblica un rilascio e non avvia servizi.

- **Non è privato:** il repository è pubblico e altri possono scaricare il
  pacchetto. Contiene solo codice e dipendenze già pubblici.
- **Sistema richiesto:** glibc 2.34 o successiva, per la versione attuale di
  `cryptography`. Controllare con `ldd --version` prima di installare.
- **Python richiesto:** 3.11, con `venv` ed `ensurepip` disponibili per
  creare un ambiente con pip. Verificare entrambi con
  `python3.11 -c 'import venv, ensurepip'` prima dell'installazione.
  Con un'altra versione o senza questi prerequisiti il pacchetto non è
  pronto per l'installazione; una cartella creata da un tentativo fallito
  non va riutilizzata.

1. Leggere `commit` e `manifest_sha256` dal riepilogo della run, **non** dal
   pacchetto scaricato. Il commit deve essere quello approvato di `main`.
2. Scaricare l'artefatto `private-setup-bundle-COMMIT` in una cartella privata.
3. Installare con `python3.11` e `install.py` dello stesso commit, poi usare
   `simmer-master-setup` con lo stesso digest
   ([guida](../../docs/PRODUCT_SETUP_TORONTO_READONLY.md#letture-private-del-proprietario)).

Il digest prova che il pacchetto è quello di quella run. Non attesta la
provenienza delle dipendenze pubbliche scaricate, che non sono bloccate per hash.

## Linux / Windows: avvio, stop, readiness e backup

Usare il Python del venv: `release/venv/bin/python` su Linux, oppure
`release\venv\Scripts\python.exe` su Windows. Tenere stato e backup
fuori dalla release. Creare directory private separate per stato e
backup. Per l'ordine esatto dei comandi verificati, vedere
[`prove.py`](prove.py) (ambiente temporaneo, nessuna rete provider).

1. Inizializzare con `-m simmer_master.ops.cli --state-dir STATE init`.
2. Fare `resume` con `--manifest ops/replay.example.json` e
   `--artifact-sha256 SHA256_MANIFEST_ATTESO`. Avviare separatamente con
   `run` e gli stessi parametri; per smoke test passare `--once`.
3. `status` legge il checkpoint; `health.py STATE` emette JSON con
   readiness/heartbeat e spazio libero. CPU e RAM si leggono dai contatori
   del supervisore locale (Gestione attività su Windows o monitor Linux);
   non esiste un agente remoto automatico in R26.
4. Mettere in `pause` e arrestare con SIGINT o Ctrl+C prima del backup.
   `snapshot --destination BACKUP` restituisce nome e SHA-256. Per
   `restore`, servono lo snapshot corrispondente al checkpoint corrente
   intatto, l'hash, una nuova directory vuota e lo SHA della release
   destinazione. Il ripristino resta in pausa. Nessun ripristino su stato
   originale, nessuna perdita di ricevute, nessun failover finanziario.
5. Rollback del codice: mantenere la precedente cartella immutata. Avviare
   la release precedente soltanto sulla copia privata compatibile,
   preservando quella corrente per audit. Una directory può essere rimossa
   solo dopo aver verificato che non sia selezionata né contenga stato.

## Docker Compose isolato

Copiare solo `BUNDLE` come `bundle/`, `ops/replay.example.json` e
`ops/portable/{install.py,health.py,Dockerfile}` nelle stesse posizioni
in uno staging dedicato, senza repository/dati/credenziali. Usare
`docker build --network none` con `BASE_IMAGE` fissata a un digest
approvato e già disponibile localmente, `MANIFEST_SHA` all'hash atteso,
`-t simmer-master-r26-local:offline -f ops/portable/Dockerfile`.
Il file [Compose](compose.yml) non scarica immagini e non avvia il
replay implicitamente: il comando predefinito è `status`. La CI esegue
esplicitamente `init → resume → run --once → readiness → pause` su un
volume isolato. Non usare `down -v` su un volume da conservare.

## Gate separati

La prova locale e la CI verificano solo fixture isolate. Anche il
[collaudo sintetico su Agent37 con Python 3.11.2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/181#issuecomment-8044083306)
verifica l'installazione offline, non il rilascio o l'operatività reale.
Restano aperti: installazione di produzione su VPS, lunga autonomia e migrazione inter-host di produzione,
accessi provider, HRM-05 e 24 HARD_REAL_MCP. Nessuna spesa, nessun deploy
e nessuna chiamata Simmer sono autorizzati da questa procedura.

## Unità 08 · prova A→B→A tra host effimeri

Il workflow `u98-host-recovery.yml` ha due runner Linux con boot ID
distinti. A è la base della #122 già verificata, con la governance
#123; B è la candidata 08. Il collaudo installa entrambi i bundle
R26 e controlla che il modulo installato B esponga la nuova guardia
di attivazione offline che A non espone. Non è una promessa di
compatibilità per versioni diverse da questa coppia.
La sorgente esercita un writer sintetico sotto systemd; l'host viene
osservato attivo, poi in pausa e con il servizio fermo e mascherato
persistentemente. Un tentativo di riavvio deve essere rifiutato.
Le impronte del trasferimento e dell'osservazione viaggiano fuori
dall'archivio. B resta in pausa se la prova manca, è incompatibile
o indica che il writer può ripartire. Dopo l'attivazione esplicita,
B conserva ricevute, deduplica il replay e modifica le riserve; A
rilegge saldo, riserve e ricevute dallo stato avanzato al rollback.
Un backup stantio non è accettato. È un collaudo offline del cutover
manuale, non una migrazione di produzione o un lock distribuito.

Per una migrazione reale non basta copiare due database: si deve prima
fermare, disabilitare e verificare ogni supervisore/writer sull'host
sorgente, compresi job pianificati e processi non gestiti, e isolarlo da
risorse e autorizzazioni condivise. Se non si può dimostrare l'esclusione
del vecchio writer, lasciare il ripristino in pausa. Non riattivare la
sorgente usando un backup precedente all'ultimo checkpoint del
destinatario. Nessuna credenziale, richiesta provider o certificazione
finanziaria viene trasferita o dimostrata da questo collaudo.
