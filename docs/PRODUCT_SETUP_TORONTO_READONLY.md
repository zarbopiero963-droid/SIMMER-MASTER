# Prima configurazione portabile · Toronto in sola lettura

Questa guida prepara **le due risorse HTTPS legacy o, in alternativa esplicita, la risorsa unificata del nostro SIMMER-MASTER**;
non pubblica né avvia un servizio, non configura account di trading,
non crea credenziali, non sostituisce la connettività del provider o
la verifica di ChatGPT e Claude. È il primo percorso del prodotto,
indipendente dal fornitore VPS. L'installazione di componenti esecutivi
finanziari e qualsiasi attivazione LIVE non sono incluse.

## 1. Release verificata su un host Linux compatibile

Riutilizzare [install.py](../ops/portable/install.py), [seal.py](../ops/portable/seal.py)
e il percorso documentato [R26/U98](../ops/portable/README.md): una wheelhouse
prodotta dal commit approvato su un host/runner compatibile, con tutti
i wheel necessari e SHA-256 del manifest ottenuto da una **fonte fidata
indipendente**. Nessuna risoluzione di dipendenze in fase di installazione
locale. L'installer crea la release affiancata in una nuova directory
privata, non modifica una release in uso, non scarica pacchetti e non
avvia processi. Conservare SHA del sorgente, manifest, CI e ricevuta
`offline-install.json` nel registro locale, senza chiavi.

La nuova CLI installata è `simmer-master-setup`; è equivalente a
`RELEASE/venv/bin/python -m simmer_master.ops.product_setup`.
Il comando `--plan` (anche senza argomenti) elenca i passi e lo stato
dei profili, senza leggere segreti né contattare servizi; il check
locale specifico per Toronto richiede Linux/Python ≥3.11. Non è
necessario systemd per il solo avvio esplicito in foreground.
Windows, Docker e altri scenari per l'installazione R26 rimangono
distinti dal nuovo bootstrap protetto Linux.

## 2. Directory private distinte per catalogo e account

Usare directory create dal proprietario, accessibili soltanto all'utente
locale di servizio (0700). Ognuna contiene due file regolari **0600**:

- `setup.json`: configurazione non segreta, ma privata perché contiene
  issuer, subject e identificativi OAuth.
- `introspection-secret`: solo il segreto del relativo client server
  di introspezione, con eventuale singola newline finale.

Generare il modello senza scrivere automaticamente sul sistema:

```text
simmer-master-setup --template TORONTO_CATALOG_READ
simmer-master-setup --template TORONTO_ACCOUNT_READ
```

Il modello contiene URL e valori segnaposto che devono essere sostituiti.
Il profilo iniziale self-hosted richiede HTTPS, issuer e introspezione
sullo stesso origin/namespazio (es. realm Keycloak), resource **esatta**
`https://<host>/mcp` o `https://<host>/mcp/account`; verificare
separatamente eventuale alternativa documentata con altro origin
di introspezione, non accettata automaticamente in questa variante.
Nessun provider OAuth commerciale obbligatorio. Usare lo stesso issuer
e subject verificato del proprietario, client/secret di introspezione
distinti per le due risorse, due porte loopback non occupate, manifest
atteso della release. Nessun fallback in caso di dati mancanti.
Modello di catalogo con `discovery=true` opt-in D1: 16 tool catalogo
e 20 con ulteriore scope market e chiave dedicata; `false` conserva
i 12/16 originali. Modello account: 8/12 GET con scope ordini additivo,
non espone discovery catalogo.

La chiave Toronto rimane nel file locale già previsto `read.env`,
directory 0700 / file 0600. Il catalogo pubblico può non indicarlo
(`read_env_path=null`), mentre market-data necessita di una chiave
read-only appropriata. Per account è obbligatorio il file read-only
e il pin `SX_TORONTO_EXPECTED_PROXY_ADDRESS` **confermato dal titolare**:
mai autoimpostarlo dal solo risultato della chiave. Nessuna chiave
d'ordine o mainnet, firma, prelievo o trasferimento. Non incollare
credenziali in chat. La configurazione dell'identità OAuth, l'HTTPS
effettivo e l'eventuale pubblicazione sono decisioni e verifiche
separate. Il gestore Agent37 non è richiesto dal codice; nessun piano
VPS, dominio o servizio nuovo è creato da questa CLI.

## 3. Check in sola lettura, prima di ogni avvio

Eseguire con il Python della nuova release, sostituendo i percorsi
assoluti con quelli locali:

```text
simmer-master-setup --check --config-dir CATALOG_CONFIG --release-dir RELEASE
simmer-master-setup --check --config-dir ACCOUNT_CONFIG --release-dir RELEASE
simmer-master-setup --check-pair --config-dir CATALOG_CONFIG --account-config-dir ACCOUNT_CONFIG --release-dir RELEASE
```

Il check costruisce gli oggetti dei resource server senza contattare
issuer/provider, leggere saldi, aprire un listener o scrivere file.
Verifica schema, directory/path senza symlink, proprietario, permessi,
formato segreto, pin richiesto, identità HTTPS, receipt e Python della
release; rifiuta flag di configurazione finanziaria LIVE anche se
impostati a false. Esegue solo una prova di bind e rilascio su loopback
(porta non riservata), senza listen. Il report JSON non mostra secret,
subject, credenziali, indirizzi, directory, URL o parametri personali.
Il check coppia confronta issuer/subject, client e secret distinti,
porte e resource distinti, pin artifact identico per la stessa release; informa se l'origin pubblico
coincide. Non avvia processi.

- `MATCHED_LOCAL_INSTALL_RECEIPT`: il receipt dell'installer corrisponde
  al pin atteso, allo stesso interprete venv, alla versione installata
  e al modulo caricato dalla release (non da checkout su PYTHONPATH).
  Non è un'attestazione crittografica del sorgente: separatamente
  verificare commit, manifest prodotto dalla CI e provenienza della
  wheelhouse. Receipt mancante/mismatch o Python sbagliato => non avviare.
- `LOOPBACK_BIND_AVAILABLE_AT_CHECK`: fotografia locale, non proprietà
  permanente della porta. In caso di conflitto, nessun bind alternativo
  implicito e nessuna interruzione di altri servizi.
  Dopo l'arresto del nostro server le connessioni residue non bloccano il
  riavvio; un servizio **in ascolto** sulla porta sì. Due casi limite: un
  altro programma che ha riservato la porta con `SO_REUSEADDR` ma non è
  ancora in ascolto può non essere rilevato, e le connessioni residue di un
  programma che non usa quell'opzione possono bloccare per breve tempo.
- `ARGUMENTS_INVALID`: opzione o valore non riconosciuti, valore mancante o
  opzioni incompatibili; le forme ammesse sono in `--help`. Il messaggio non
  ripete ciò che è stato digitato; i segreti non si passano mai come argomenti,
  perché restano nella cronologia della shell e nell'elenco dei processi.
- `RECEIPT_UNAVAILABLE` su una release integra: controllare i permessi di
  `offline-install.json`. L'installer lo crea ora 0600; con le versioni
  precedenti e umask 002 risultava 0664 ed era rifiutato. In quel caso, dopo
  aver verificato release e manifest: `chmod 600 RELEASE/offline-install.json`.
- Il contatore disco indica esplicitamente il filesystem della release
  quando il receipt corrisponde; altrimenti il filesystem della directory
  corrente. Non è una misura H24.
- `local_launch_ready=true`: forma della configurazione, receipt
  e disponibilità locale verificati. Non significa autenticità
  del provider, HTTPS/OAuth esterno, H24 o pubblicazione autorizzata.
- Status NOT_RUN resta tale senza evidenze autentiche.

## 4. Avvio, arresto, qualifiche

Solo quando l'operatore sceglie esplicitamente di iniziare una prova
locale e ha verificato la release, la CLI offre:

```text
simmer-master-setup --serve --config-dir CATALOG_CONFIG --release-dir RELEASE
simmer-master-setup --serve --config-dir ACCOUNT_CONFIG --release-dir RELEASE
```

Ogni processo rimane foreground su **127.0.0.1** e porta esplicita;
proxy headers, access log e WebSocket entranti disabilitati. Nessuna
pubblicazione, tunnel, service file, background job, DNS, provisioning
o modifica delle installazioni esistenti. Arrestare con SIGINT/Ctrl+C.
Nessun avvio se il receipt non corrisponde o il bind non è disponibile.
Per l'HTTPS esterno, seguire il dossier HRM-05: configurazione approvata
separatamente, proxy protetto e issuer, scope distinti, niente porte
pubbliche prima del consenso. La CLI non sostituisce la qualifica.
La verifica effettiva di ogni client (web/mobile separati), dati
autentici, revoca/refresh, H24 e backup operativo resta da eseguire.

Migrare conservando i file in privato e ricontrollando il pin artifact,
issuer/resource e hostname dopo trasloco. Grant vecchi non si
trasferiscono automaticamente; nessuno stato operativo/writer viene
attivato da questo helper. U98-HOST-RECOVERY e PRODUCT-OPS mantengono
le verifiche già concordate. Il nuovo helper non modifica
`ops/mcp-vps/gateway.py` (U122 health-only) né le sue porte.

## 5. Cosa resta non incluso

Il piano elenca anche SIMMER SIM, Kalshi Demo, Polymarket PAPER e
produzione. I componenti esistenti dei tre provider non sono ancora
assemblati da questa procedura: non dichiarare tutti i profili
configurabili/operativi. Le estensioni future, installazione autentica
su VPS, setup issuer, migrazione e supervisore H24 restano separate,
non si deducono dai test del wizard. Non espone creazione, invio o
esecuzione automatica di ordini/scommesse o firme. LIVE OFF, mainnet
trading OFF, costo reale €0, senza servizi o dipendenze a pagamento
obbligatori.

## 6. Inventario degli otto profili e preflight di produzione in lettura

`--plan` ora include `profile_plans`; `--profile-plan <ID>` mostra un
singolo percorso senza interrogare provider, leggere file di credenziali,
installare o avviare servizi. I profili sono distinti; non si sceglie un
ambiente alternativo in caso di errore.

| ID | Configurazione attualmente coperta |
|---|---|
| `SX_TORONTO` | Due percorsi privati legacy catalogo/account oppure risorsa unica opt-in (sezione 7) |
| `SX_MAINNET_PUBLIC` | 12 descrittori P2, GET pubblici |
| `SIMMER_SIM` | Componenti esistenti, wizard non assemblato |
| `SIMMER_PRODUCTION_PUBLIC` | 1 descrittore health P2; non verifica venue |
| `KALSHI_DEMO` | Componenti esistenti, wizard non assemblato |
| `KALSHI_PRODUCTION_PUBLIC` | 8 descrittori P2, GET pubblici |
| `POLYMARKET_PAPER` | Componenti esistenti, wizard non assemblato |
| `POLYMARKET_DIRECT_PUBLIC` | 6 descrittori P2, GET pubblici |

Dalla release privata già installata e verificata secondo U98:

```text
simmer-master-setup --profile-plan SX_MAINNET_PUBLIC
simmer-master-setup --check-public-profile SX_MAINNET_PUBLIC --release-dir RELEASE --artifact-sha256 TRUSTED_MANIFEST_SHA256
```

Sostituire `RELEASE` con il percorso assoluto della release e
`TRUSTED_MANIFEST_SHA256` con il digest già verificato indipendentemente.
Il secondo comando verifica ricevuta, Python e modulo della release,
quindi richiama il vero handler SDK `tools/list` P2 con trasporto iniettato
che rifiuta qualsiasi I/O. Confronta esattamente i nomi del registro P2,
annotazioni di sola lettura, schema JSON e assenza di continuazione;
se trova elementi non ammessi, restituisce un errore. Restituisce numero,
nomi e digest del set di descrittori, non parametri personali. Non
richiede `read.env`, non legge chiavi o account e non esegue `tools/call`.
La stessa procedura vale per ciascuno dei quattro ID pubblici. Non si
configurano URL, wallet, credenziali o account di produzione: il profilo
è esplicito, non c'è fallback, LIVE esecutivo resta spento.

`OFFLINE_DESCRIPTOR_CHECK` / `descriptor_check=PASS` significano solo
preflight locale: non attestano autenticità provider, handshake via
STDIO/client, copertura integrale o qualifica H24. Come per il check
Toronto, il receipt non attesta la provenienza del sorgente. Nessun
lancio automatico o pubblicazione; `local_launch_ready=false` in questa
tranche. Per i tre ambienti virtuali non assemblati il piano segnala la
lacuna senza inventare procedure operative o leggere segreti.

### Letture private del proprietario

`--plan` elenca anche cinque letture private in `private_reads`, separate dagli
otto profili. Ognuna ha la propria guida, con file, permessi e limiti.

| ID | Guida |
|---|---|
| `SIMMER_OWNER_ACCOUNTING` | [Simmer](P2_SIMMER_OWNER_ACCOUNTING_READ.md) |
| `POLYMARKET_OWNER_POSITIONS` | [Polymarket](P2_POLYMARKET_OWNER_POSITIONS_READ.md) |
| `SX_MAINNET_OWNER_BALANCE` | [SX Bet Mainnet, solo saldo dal proxy](P2_SX_MAINNET_OWNER_BALANCE_READ.md) |
| `SX_MAINNET_OWNER_ACCOUNT` | [SX Bet Mainnet, consultazione del conto dal Safe](P2_SX_MAINNET_OWNER_ACCOUNT_READ.md) |
| `KALSHI_OWNER_BALANCE` | [Kalshi Production](P2_KALSHI_OWNER_BALANCE_READ.md) |

Dopo aver preparato il file privato, e prima di ogni lettura autentica:

```text
simmer-master-setup --check-private-read SX_MAINNET_OWNER_BALANCE --private-file /PERCORSO/PRIVATO/mainnet-read.env --release-dir RELEASE --artifact-sha256 TRUSTED_MANIFEST_SHA256
```

Il comando verifica la release, poi permessi e formato del file con lo stesso
codice usato dalla lettura vera, infine nomi e sola lettura degli strumenti. Non
contatta il provider, non firma, non esegue `tools/call` e non mostra valori,
nomi di file o percorsi. Per Kalshi controlla anche il file `.key` accanto.

| Codice | Che cosa controllare |
|---|---|
| `PRIVATE_FILE_PATH_OR_NAME` | percorso assoluto e nome del file indicato nella guida |
| `PRIVATE_FILE_MISSING_OR_UNSAFE` | file presente, 0600, cartella 0700, stesso utente, nessun link; per Simmer anche oltre 4096 byte |
| `PRIVATE_FILE_FORMAT` | nomi delle righe e valori come nella guida; al massimo 256 byte per Polymarket, 8192 per SX Bet e per i due file Kalshi; per Kalshi anche il contenuto di `.key` |
| `PRIVATE_FILE_DENIED` | altro rifiuto: nessun dettaglio mostrato |
| `LOCAL_CHECK_FAILED` | errore imprevisto del programma, non del file: segnalare il codice, senza allegare il file |

`VALID_FORMAT_AND_PERMISSIONS` riguarda solo il file: **non prova** che la chiave
funzioni, che il conto sia del proprietario, l'ambiente o i permessi della chiave.
Quelli restano `NOT_VERIFIED` e la lettura autentica `NOT_RUN`.

## 7. Un solo connettore Toronto (opt-in)

L'opzione `TORONTO_UNIFIED_READ` usa il dispatcher protetto di [#173](TORONTO_UNIFIED_READ_RESOURCE.md) sull'esatto resource HTTPS `/mcp`, senza un nuovo endpoint account. È alternativa al catalogo legacy sulla stessa risorsa pubblica, non una seconda istanza in parallelo e non una migrazione automatica. Conservare URL e identità del client esistenti quando compatibili; nessun nuovo grant automatico. I due profili legacy e `--check-pair` restano invariati.

```text
simmer-master-setup --template TORONTO_UNIFIED_READ
simmer-master-setup --check --config-dir UNIFIED_CONFIG --release-dir RELEASE
```

Usare una sola nuova directory privata (0700), due file 0600 come sopra, issuer/subject/audience esatti, introspezione HTTPS nello stesso origin/namespazio dell'issuer. Il modello richiede il file Toronto `read.env` locale e il proxy pin già confermato dal proprietario, anche se il client inizialmente possiede soltanto lo scope catalogo. Non copiare segreti, non cambiare password, MFA o registrazione OAuth. Nessun fallback verso account o ambiente reale.

Il risultato check mostra gli otto **insiemi di scope attesi** e il numero di strumenti corrispondenti: catalogo 12/16 con discovery D1, mercato +4, conto 8, ordini +4. Accesso massimo 28/32 strumenti solo con tutti e quattro gli scope concessi; nessun grant è emesso o verificato dal check. Un token catalogo non ottiene accesso al conto aggiornando gli strumenti. La configurazione dell'issuer, un eventuale nuovo consenso dell'utente per dati privati, la negoziazione e il refresh dei client reali rimangono separati e NOT_RUN.

Solo per collaudo locale esplicitamente autorizzato e dopo verifica di receipt e release:
```text
simmer-master-setup --serve --config-dir UNIFIED_CONFIG --release-dir RELEASE
```
Stessi vincoli del punto 4: solo loopback foreground, nessuna porta pubblica, niente operazioni esecutive. Il backup della configurazione non trasferisce il pin artifact, il percorso locale di lettura né credenziali; il ripristino produce solo una bozza inattiva che richiede rebind. Il backup persistente delle credenziali/MFA è un procedimento separato, non sostituito da questo helper. Nessuna attestazione di configurazione OAuth reale, refresh degli strumenti, disponibilità H24, connessione Claude o lettura account da ChatGPT.
